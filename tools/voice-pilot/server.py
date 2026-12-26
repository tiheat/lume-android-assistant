#!/usr/bin/env python3
"""HTTP interno de recebimento e exclusão do piloto de voz "oi, lume" (ADR 0035 §7).

Escuta apenas na rede interna, atrás do NPM (TLS termina lá). Sem CORS, sem
endpoint de leitura, sem debug/stack trace, sem logs de corpo/áudio/segredos.
Somente biblioteca padrão.
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import hashlib
import hmac
import json
import logging
import os
import re
import sys
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))

import storage  # noqa: E402
import validate  # noqa: E402

ROUTE_CONTRIBUTIONS = "/v1/voice-contributions"
ROUTE_HEALTH = "/healthz"
_UUID4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
_DIGITS = re.compile(r"^[0-9]+$")
_MAX_HEADER_TOKEN = 512

logger = logging.getLogger("lume_voice_pilot")


@dataclass(frozen=True)
class ServerConfig:
    data_dir: Path
    invite: str | None = None
    global_cap: int = 200
    install_day_limit: int = 10
    ip_hour_limit: int = 20
    ip_day_limit: int = 100


def _env_int(name: str, default: int, lo: int, hi: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} inválido") from exc
    if not (lo <= value <= hi):
        raise ValueError(f"{name} fora do intervalo")
    return value


def config_from_env(data_dir: str | os.PathLike[str] | None = None) -> ServerConfig:
    invite = os.environ.get("LUME_VOICE_INVITE") or None
    if invite is not None and len(invite) > _MAX_HEADER_TOKEN:
        raise ValueError("LUME_VOICE_INVITE longo demais")
    return ServerConfig(
        data_dir=storage.resolve_data_dir(data_dir),
        invite=invite,
        global_cap=_env_int("LUME_VOICE_GLOBAL_CAP", 200, 1, 1_000_000),
        install_day_limit=_env_int("LUME_VOICE_INSTALL_DAY_LIMIT", 10, 1, 10_000),
        ip_hour_limit=_env_int("LUME_VOICE_IP_HOUR_LIMIT", 20, 1, 10_000),
        ip_day_limit=_env_int("LUME_VOICE_IP_DAY_LIMIT", 100, 1, 100_000),
    )


class RateLimiter:
    """Janelas deslizantes em memória; nenhum IP/install_id vai para disco."""

    def __init__(
        self,
        *,
        install_day_limit: int,
        ip_hour_limit: int,
        ip_day_limit: int,
        clock: Callable[[], float] | None = None,
    ):
        self.install_day_limit = install_day_limit
        self.ip_hour_limit = ip_hour_limit
        self.ip_day_limit = ip_day_limit
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._install: dict[str, collections.deque[float]] = {}
        self._ip: dict[str, collections.deque[float]] = {}

    @staticmethod
    def _prune(queue: collections.deque[float], cutoff: float) -> None:
        while queue and queue[0] <= cutoff:
            queue.popleft()

    def _ip_blocked(self, ip: str, now: float) -> bool:
        q = self._ip.get(ip)
        if not q:
            return False
        self._prune(q, now - 86_400.0)
        if not q:
            self._ip.pop(ip, None)
            return False
        hour = 0
        for ts in q:
            if ts > now - 3600.0:
                hour += 1
        return hour >= self.ip_hour_limit or len(q) >= self.ip_day_limit

    def ip_allowed(self, ip: str) -> bool:
        with self._lock:
            return not self._ip_blocked(ip, self._clock())

    def reserve(self, install_id: str, ip: str) -> bool:
        """Reserva uma contribuição (chamar só depois de validar o manifesto)."""
        with self._lock:
            now = self._clock()
            install_q = self._install.setdefault(install_id, collections.deque())
            self._prune(install_q, now - 86_400.0)
            if len(install_q) >= self.install_day_limit or self._ip_blocked(ip, now):
                if not install_q:
                    self._install.pop(install_id, None)
                return False
            install_q.append(now)
            self._ip.setdefault(ip, collections.deque()).append(now)
            # Limpeza conservadora para memória de processo de longa duração.
            if len(self._ip) > 4096:
                cutoff_day = now - 86_400.0
                for key in list(self._ip.keys()):
                    q = self._ip[key]
                    self._prune(q, cutoff_day)
                    if not q:
                        self._ip.pop(key, None)
                for key in list(self._install.keys()):
                    q = self._install[key]
                    self._prune(q, cutoff_day)
                    if not q:
                        self._install.pop(key, None)
            return True


class VoicePilotHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], config: ServerConfig):
        self.config = config
        storage.ensure_layout(config.data_dir)
        self.limiter = RateLimiter(
            install_day_limit=config.install_day_limit,
            ip_hour_limit=config.ip_hour_limit,
            ip_day_limit=config.ip_day_limit,
        )
        super().__init__(server_address, VoicePilotHandler)

    def access_log(self, method: str, route: str, status: int) -> None:
        # Só rota template/status: sem IP, batch_id, headers, corpo, áudio ou token.
        logger.info("%s %s %d", method, route, status)

    def handle_error(self, request: Any, client_address: Any) -> None:  # noqa: ARG002
        # Evita o traceback padrão do socketserver nos logs.
        logger.warning("request_error")


class VoicePilotHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = ""
    sys_version = ""
    timeout = 30

    # Todos os helpers abaixo usam send_response_only para não emitir cabeçalho Server.
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: ARG002
        return

    def version_string(self) -> str:
        return ""

    def _finish_headers(self, status: int, headers: list[tuple[str, str]]) -> None:
        self._status_sent = status
        self.send_response_only(status)
        self.send_header("Date", self.date_time_string())
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()

    def _send_json(self, status: int, payload: dict[str, Any]) -> int:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        self._finish_headers(
            status,
            [
                ("Content-Type", "application/json; charset=utf-8"),
                ("Content-Length", str(len(body))),
            ],
        )
        self.wfile.write(body)
        return status

    def _send_empty(self, status: int) -> int:
        self._finish_headers(status, [("Content-Length", "0")])
        return status

    def _error(self, status: int, code: str) -> int:
        return self._send_json(status, {"error": code})

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:  # noqa: ARG002
        # Erros de parsing do http.server também saem em JSON curto, sem HTML/stack.
        mapping = {
            400: "BAD_REQUEST",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            408: "REQUEST_TIMEOUT",
            411: "LENGTH_REQUIRED",
            413: "TOO_LARGE",
            414: "URI_TOO_LONG",
            431: "HEADERS_TOO_LARGE",
            501: "METHOD_NOT_ALLOWED",
            505: "HTTP_VERSION",
        }
        status = 405 if code == 501 else code
        error = mapping.get(code, "BAD_REQUEST")
        body = json.dumps({"error": error}, separators=(",", ":")).encode("ascii")
        self._status_sent = status
        self.close_connection = True
        try:
            if getattr(self, "request_version", "HTTP/1.1") != "HTTP/0.9":
                self.send_response_only(status)
                self.send_header("Date", self.date_time_string())
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Connection", "close")
                self.end_headers()
            if getattr(self, "command", None) != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _read_body(self, length: int) -> bytes:
        chunks: list[bytes] = []
        remaining = length
        while remaining > 0:
            chunk = self.rfile.read(min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _invite_ok(self) -> bool:
        expected = self.server.config.invite  # type: ignore[attr-defined]
        if expected is None:
            return True
        provided = self.headers.get("X-Pilot-Invite")
        if not isinstance(provided, str) or len(provided) > _MAX_HEADER_TOKEN:
            return False
        return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))

    def _validation_error(self, exc: validate.ValidationError) -> int:
        if exc.code == "TOO_LARGE":
            return self._error(413, "TOO_LARGE")
        if exc.code == "DUPLICATE":
            return self._error(409, "DUPLICATE")
        if exc.code in ("BAD_ZIP", "BAD_MANIFEST", "BAD_AUDIO", "CONSENT_VERSION"):
            return self._error(400, exc.code)
        return self._error(400, "BAD_REQUEST")

    def _handle_post(self) -> int:
        if self.path != ROUTE_CONTRIBUTIONS:
            return self._error(404, "NOT_FOUND")
        if not self._invite_ok():
            return self._error(403, "INVITE_REQUIRED")
        if self.headers.get("Transfer-Encoding") is not None:
            return self._error(400, "BAD_REQUEST")
        content_type = self.headers.get("Content-Type") or ""
        if content_type.split(";", 1)[0].strip().lower() != "application/zip":
            return self._error(415, "UNSUPPORTED_MEDIA_TYPE")
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1:
            return self._error(411, "LENGTH_REQUIRED") if not lengths else self._error(400, "BAD_REQUEST")
        raw_length = lengths[0].strip()
        if _DIGITS.fullmatch(raw_length) is None:
            return self._error(400, "BAD_REQUEST")
        content_length = int(raw_length)
        if content_length > storage.MAX_ZIP_BYTES:
            return self._error(413, "TOO_LARGE")

        ip = self.client_address[0]
        limiter: RateLimiter = self.server.limiter  # type: ignore[attr-defined]
        if not limiter.ip_allowed(ip):
            return self._error(429, "RATE_LIMITED")

        data = self._read_body(content_length)
        if len(data) != content_length:
            return self._error(400, "BAD_REQUEST")
        try:
            manifest = validate.read_manifest_from_zip(data)
        except validate.ValidationError as exc:
            return self._validation_error(exc)
        zip_sha = hashlib.sha256(data).hexdigest()

        config: ServerConfig = self.server.config  # type: ignore[attr-defined]
        conn = storage.connect(config.data_dir)
        try:
            duplicate = storage.find_duplicate(conn, manifest["batch_id"], zip_sha, manifest)
        finally:
            conn.close()
        if duplicate is not None:
            return self._error(409, "DUPLICATE")

        if not limiter.reserve(manifest["install_id"], ip):
            return self._error(429, "RATE_LIMITED")

        token = storage.new_delete_token()
        try:
            storage.receive_batch(
                config.data_dir,
                manifest,
                zip_sha,
                data,
                storage.token_hash(token),
                global_cap=config.global_cap,
            )
        except storage.StorageError as exc:
            return self._error(exc.http_status, exc.code)
        return self._send_json(
            201,
            {"batch_id": manifest["batch_id"], "delete_token": token},
        )

    def _handle_delete(self) -> int:
        prefix = ROUTE_CONTRIBUTIONS + "/"
        rest = self.path[len(prefix) :] if self.path.startswith(prefix) else ""
        if not rest or "/" in rest or "?" in rest or "#" in rest or _UUID4.fullmatch(rest) is None:
            return self._error(404, "NOT_FOUND")
        auth = self.headers.get("Authorization")
        if not isinstance(auth, str) or len(auth) > _MAX_HEADER_TOKEN:
            return self._error(403, "FORBIDDEN")
        parts = auth.split(" ")
        if len(parts) != 2 or parts[0] != "Bearer" or not parts[1] or len(parts[1]) > 256:
            return self._error(403, "FORBIDDEN")
        token = parts[1]
        lengths = self.headers.get_all("Content-Length") or []
        if self.headers.get("Transfer-Encoding") is not None:
            return self._error(400, "BAD_REQUEST")
        if lengths and (len(lengths) != 1 or lengths[0].strip() not in ("", "0")):
            return self._error(400, "BAD_REQUEST")
        config: ServerConfig = self.server.config  # type: ignore[attr-defined]
        result = storage.delete_batch(config.data_dir, rest, token)
        if result == "ok":
            return self._send_empty(204)
        if result == "not_found":
            return self._error(404, "NOT_FOUND")
        if result == "forbidden":
            return self._error(403, "FORBIDDEN")
        if result == "snapshotted":
            return self._error(409, "SNAPSHOTTED")
        return self._error(503, "UNAVAILABLE")

    def _handle_get(self) -> int:
        if self.path != ROUTE_HEALTH:
            return self._error(404, "NOT_FOUND")
        return self._send_json(200, {"status": "ok"})

    def _dispatch(self, method: str, route: str, fn: Callable[[], int]) -> None:
        self._status_sent: int | None = None
        try:
            fn()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            # Sem stack trace/resposta detalhada; apenas código curto.
            self.close_connection = True
            if self._status_sent is None:
                with contextlib.suppress(Exception):
                    self._error(503, "UNAVAILABLE")
        finally:
            self.server.access_log(method, route, self._status_sent or 0)  # type: ignore[attr-defined]

    def do_POST(self) -> None:
        self._dispatch("POST", ROUTE_CONTRIBUTIONS, self._handle_post)

    def do_DELETE(self) -> None:
        route = self.path if self.path.startswith(ROUTE_CONTRIBUTIONS + "/") else ROUTE_CONTRIBUTIONS
        if route.startswith(ROUTE_CONTRIBUTIONS + "/"):
            route = ROUTE_CONTRIBUTIONS + "/{batch_id}"
        self._dispatch("DELETE", route, self._handle_delete)

    def do_GET(self) -> None:
        route = ROUTE_HEALTH if self.path == ROUTE_HEALTH else "/"
        self._dispatch("GET", route, self._handle_get)

    def _method_not_allowed(self) -> None:
        self._status_sent = None
        body = b'{"error":"METHOD_NOT_ALLOWED"}'
        try:
            self._finish_headers(
                405,
                [
                    ("Allow", "GET, POST, DELETE"),
                    ("Content-Type", "application/json; charset=utf-8"),
                    ("Content-Length", str(len(body))),
                ],
            )
            if self.command != "HEAD":
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.server.access_log(self.command, "/", self._status_sent or 0)  # type: ignore[attr-defined]

    def do_HEAD(self) -> None:
        self._method_not_allowed()

    def do_OPTIONS(self) -> None:
        self._method_not_allowed()

    def do_PUT(self) -> None:
        self._method_not_allowed()

    def do_PATCH(self) -> None:
        self._method_not_allowed()


def create_server(
    config: ServerConfig, host: str = "127.0.0.1", port: int = 8080
) -> VoicePilotHTTPServer:
    return VoicePilotHTTPServer((host, port), config)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Servidor interno do piloto de voz 'oi, lume'")
    parser.add_argument("--host", default=os.environ.get("LUME_VOICE_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("LUME_VOICE_PORT", "8080")))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        config = config_from_env()
        server = create_server(config, args.host, args.port)
    except (ValueError, OSError) as exc:
        print(f"configuracao invalida: {exc}", file=sys.stderr)
        return 2
    host, port = server.server_address[:2]
    logger.info("listening %s:%s", host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
