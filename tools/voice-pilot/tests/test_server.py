import contextlib
import hashlib
import http.client
import ipaddress
import json
import logging
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import helpers  # noqa: E402
import ingest  # noqa: E402
import server  # noqa: E402
import snapshot  # noqa: E402
import storage  # noqa: E402


@contextlib.contextmanager
def serve(data_dir, **kwargs):
    cfg = server.ServerConfig(data_dir=data_dir, **kwargs)
    srv = server.create_server(cfg, "127.0.0.1", 0)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(3)


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, resp.headers, raw
    finally:
        conn.close()


def post_zip(port, data, *, invite=None, content_type="application/zip", extra_headers=None):
    headers = {"Content-Type": content_type}
    if invite is not None:
        headers["X-Pilot-Invite"] = invite
    if extra_headers:
        headers.update(extra_headers)
    return request(port, "POST", "/v1/voice-contributions", data, headers)


class ServerTests(unittest.TestCase):
    def test_health_headers_and_no_cors_server(self):
        root = helpers.temp_data_dir(self)
        with serve(root) as port:
            status, headers, raw = request(port, "GET", "/healthz")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(raw), {"status": "ok"})
            self.assertEqual(headers.get("Cache-Control"), "no-store")
            self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
            self.assertIsNone(headers.get("Server"))
            self.assertIsNone(headers.get("Access-Control-Allow-Origin"))

            status, headers, raw = request(port, "GET", "/nada")
            self.assertEqual(status, 404)
            self.assertEqual(json.loads(raw), {"error": "NOT_FOUND"})
            self.assertIsNone(headers.get("Server"))

            status, headers, _ = request(port, "OPTIONS", "/v1/voice-contributions")
            self.assertEqual(status, 405)
            self.assertIsNone(headers.get("Access-Control-Allow-Origin"))
            self.assertIsNone(headers.get("Server"))
            self.assertIn("GET", headers.get("Allow", ""))

    def test_post_valid_201_atomic_storage_metadata_without_ip_or_plain_token(self):
        root = helpers.temp_data_dir(self)
        # Fixture no formato exato do app (IDs/condições canônicos, VAD 20 ms,
        # métricas arredondadas e SHA-256 do PCM): POST sem convite (desligado por padrão).
        data = helpers.make_valid_batch(key="srv-ok")
        with serve(root) as port:
            status, headers, raw = post_zip(port, data)
            self.assertEqual(status, 201, raw)
            payload = json.loads(raw)
            self.assertEqual(set(payload.keys()), {"batch_id", "delete_token"})
            self.assertEqual(payload["batch_id"], helpers.det_uuid("batch:srv-ok"))
            self.assertGreaterEqual(len(payload["delete_token"]), 32)
            self.assertEqual(headers.get("Cache-Control"), "no-store")
            self.assertIsNone(headers.get("Server"))
            self.assertIsNone(headers.get("Access-Control-Allow-Origin"))

            # incoming drenado, arquivo em quarentena, nome próprio do servidor
            self.assertEqual(list((root / "incoming").iterdir()), [])
            quarantine = list((root / "quarantine").glob("*.zip"))
            self.assertEqual(len(quarantine), 1)
            self.assertNotIn(payload["batch_id"], quarantine[0].name)
            self.assertEqual(quarantine[0].read_bytes(), data)

        conn = storage.connect(root)
        try:
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(batches)")]
            self.assertFalse(any("ip" == c.lower() or "address" in c.lower() for c in cols))
            row = conn.execute("SELECT * FROM batches").fetchone()
            self.assertEqual(row["state"], "quarantine")
            self.assertEqual(row["validated"], 0)
            self.assertEqual(row["batch_id"], payload["batch_id"])
            self.assertEqual(row["zip_sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(row["delete_token_hash"], storage.token_hash(payload["delete_token"]))
            self.assertNotEqual(row["delete_token_hash"], payload["delete_token"])
            self.assertEqual(row["install_id"], helpers.det_uuid("install:srv-ok"))
        finally:
            conn.close()

    def test_invite_optional_configured_and_logs_without_secrets(self):
        root = helpers.temp_data_dir(self)
        records = []
        handler = logging.Handler()
        handler.emit = lambda record: records.append(record.getMessage())
        log = logging.getLogger("lume_voice_pilot")
        old_level = log.level
        log.setLevel(logging.INFO)
        log.addHandler(handler)
        self.addCleanup(lambda: (log.removeHandler(handler), log.setLevel(old_level)))
        invite = "convite-piloto-nao-logar"
        with serve(root, invite=invite) as port:
            data = helpers.make_valid_batch(key="invite")
            status, _, raw = post_zip(port, data)
            self.assertEqual(status, 403)
            self.assertEqual(json.loads(raw), {"error": "INVITE_REQUIRED"})
            status, _, raw = post_zip(port, data, invite="errado")
            self.assertEqual(status, 403)
            status, _, raw = post_zip(port, data, invite=invite)
            self.assertEqual(status, 201, raw)
            token = json.loads(raw)["delete_token"]
            self.assertEqual(len(list((root / "quarantine").glob("*.zip"))), 1)
        joined = "\n".join(records)
        self.assertIn("POST /v1/voice-contributions 201", joined)
        self.assertNotIn(invite, joined)
        self.assertNotIn(token, joined)
        self.assertNotIn("127.0.0.1", joined)

    def test_invite_default_off_and_build_config_header(self):
        # Sem LUME_VOICE_INVITE o header do app (build config VOICE_CONTRIBUTION_INVITE) é opcional/ignorado.
        root = helpers.temp_data_dir(self)
        data = helpers.make_valid_batch(key="invite-off")
        with serve(root) as port:
            status, _, raw = post_zip(port, data)
            self.assertEqual(status, 201, raw)
        root2 = helpers.temp_data_dir(self)
        data2 = helpers.make_valid_batch(key="invite-ignored")
        with serve(root2) as port:
            status, _, raw = post_zip(port, data2, invite="header-forjado-quando-desligado")
            self.assertEqual(status, 201, raw)
        root3 = helpers.temp_data_dir(self)
        data3 = helpers.make_valid_batch(key="invite-required")
        with serve(root3, invite="convite-certo") as port:
            status, _, raw = post_zip(port, data3)
            self.assertEqual(status, 403)
            self.assertEqual(json.loads(raw), {"error": "INVITE_REQUIRED"})
            status, _, raw = post_zip(port, data3, invite="convite-errado")
            self.assertEqual(status, 403)
            status, _, raw = post_zip(port, data3, invite="convite-certo")
            self.assertEqual(status, 201, raw)
            self.assertEqual(len(list((root3 / "quarantine").glob("*.zip"))), 1)

    def test_trusted_proxy_xff_and_spoof_ignored(self):
        # Sem proxy confiável: X-Forwarded-For forjado é ignorado e vale o IP do socket.
        root = helpers.temp_data_dir(self)
        with serve(root, ip_hour_limit=1, install_day_limit=50, global_cap=50) as port:
            status, _, raw = post_zip(
                port,
                helpers.make_valid_batch(key="xff-untrusted-a"),
                extra_headers={"X-Forwarded-For": "198.51.100.10"},
            )
            self.assertEqual(status, 201, raw)
            status, _, raw = post_zip(
                port,
                helpers.make_valid_batch(key="xff-untrusted-b"),
                extra_headers={"X-Forwarded-For": "198.51.100.11"},
            )
            self.assertEqual(status, 429)
            self.assertEqual(json.loads(raw), {"error": "RATE_LIMITED"})

        # Com o socket vindo de proxy confiável, o cliente real é o primeiro IP
        # não confiável da direita (entradas forjadas à esquerda são ignoradas).
        root2 = helpers.temp_data_dir(self)
        trusted = (ipaddress.ip_network("127.0.0.1/32"),)
        with serve(
            root2,
            ip_hour_limit=1,
            install_day_limit=50,
            global_cap=50,
            trusted_proxies=trusted,
        ) as port:
            for key, xff, expected in (
                ("xff-a", "198.51.100.10", 201),
                ("xff-b", "198.51.100.11", 201),
                ("xff-c", "198.51.100.10", 429),  # mesmo cliente estourou 1/h
                ("xff-d", "203.0.113.50, 198.51.100.12", 201),
                ("xff-e", "203.0.113.51, 198.51.100.12", 429),  # cliente real é o último
                ("xff-f", "203.0.113.52, 198.51.100.13", 201),
            ):
                status, _, raw = post_zip(
                    port,
                    helpers.make_valid_batch(key=key),
                    extra_headers={"X-Forwarded-For": xff},
                )
                self.assertEqual(status, expected, f"{key} xff={xff}: {raw}")

        # LUME_VOICE_TRUST_PROXY=1 confia no socket como proxy, mas o cliente é o
        # último IP anexado pelo proxy (forjados à esquerda continuam ignorados).
        root4 = helpers.temp_data_dir(self)
        with serve(root4, ip_hour_limit=1, install_day_limit=50, global_cap=50, trust_all_proxies=True) as port:
            status, _, raw = post_zip(
                port,
                helpers.make_valid_batch(key="xff-all-a"),
                extra_headers={"X-Forwarded-For": "203.0.113.1, 198.51.100.50"},
            )
            self.assertEqual(status, 201, raw)
            status, _, raw = post_zip(
                port,
                helpers.make_valid_batch(key="xff-all-b"),
                extra_headers={"X-Forwarded-For": "203.0.113.2, 198.51.100.50"},
            )
            self.assertEqual(status, 429)
            status, _, raw = post_zip(
                port,
                helpers.make_valid_batch(key="xff-all-c"),
                extra_headers={"X-Forwarded-For": "203.0.113.3, 198.51.100.51"},
            )
            self.assertEqual(status, 201, raw)

        root3 = helpers.temp_data_dir(self)
        with mock.patch.dict(
            os.environ,
            {
                "LUME_VOICE_DATA": str(root3),
                "LUME_VOICE_TRUSTED_PROXIES": "127.0.0.1/32, 10.0.0.0/8",
            },
            clear=False,
        ):
            os.environ.pop("LUME_VOICE_TRUST_PROXY", None)
            cfg = server.config_from_env()
            self.assertEqual(len(cfg.trusted_proxies), 2)
            self.assertFalse(cfg.trust_all_proxies)
        with mock.patch.dict(os.environ, {"LUME_VOICE_DATA": str(root3), "LUME_VOICE_TRUST_PROXY": "1"}, clear=False):
            os.environ.pop("LUME_VOICE_TRUSTED_PROXIES", None)
            self.assertTrue(server.config_from_env().trust_all_proxies)
        with mock.patch.dict(os.environ, {"LUME_VOICE_DATA": str(root3), "LUME_VOICE_TRUSTED_PROXIES": "nao-e-ip"}, clear=False):
            with self.assertRaises(ValueError):
                server.config_from_env()

    def test_x_delete_token_header_and_idempotent_retry(self):
        app_token = ("app_retry_" + "A" * 40)[:48]
        # Limites apertados (1/dia IP, 1/dia install): a retentativa idempotente
        # não pode consumir rate limit e deve devolver 200 sem novo arquivo.
        root = helpers.temp_data_dir(self)
        data = helpers.make_valid_batch(key="idem-retry")
        with serve(root, install_day_limit=1, ip_hour_limit=1, ip_day_limit=1, global_cap=50) as port:
            status, _, raw = post_zip(port, data, extra_headers={"X-Delete-Token": app_token})
            self.assertEqual(status, 201, raw)
            payload = json.loads(raw)
            self.assertEqual(payload, {"batch_id": helpers.det_uuid("batch:idem-retry"), "delete_token": app_token})
            status, _, raw = post_zip(port, data, extra_headers={"X-Delete-Token": app_token})
            self.assertEqual(status, 200, raw)
            self.assertEqual(json.loads(raw), payload)
            self.assertEqual(len(list((root / "quarantine").glob("*.zip"))), 1)
            # Depois do ingest (clips indexados), a retentativa idempotente continua 200.
            ingest.run_ingest(root)
            status, _, raw = post_zip(port, data, extra_headers={"X-Delete-Token": app_token})
            self.assertEqual(status, 200, raw)
            self.assertEqual(json.loads(raw), payload)
            self.assertEqual(len(list((root / "quarantine").glob("*.zip"))), 1)
            status, _, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{payload['batch_id']}",
                headers={"Authorization": f"Bearer {app_token}"},
            )
            self.assertEqual(status, 204, raw)
            # Retry de lote já deleted não devolve recibo 200: 409 DUPLICATE.
            status, _, raw = post_zip(port, data, extra_headers={"X-Delete-Token": app_token})
            self.assertEqual(status, 409, raw)
            self.assertEqual(json.loads(raw), {"error": "DUPLICATE"})
            self.assertEqual(list((root / "quarantine").glob("*.zip")), [])

        conn = storage.connect(root)
        try:
            row = conn.execute(
                "SELECT delete_token_hash, state, install_id, session_id, device_model, android_api FROM batches"
            ).fetchone()
            self.assertEqual(row["delete_token_hash"], storage.token_hash(app_token))
            self.assertEqual(row["state"], "deleted")
            self.assertEqual(row["install_id"], "")
            self.assertEqual(row["session_id"], "")
            self.assertIsNone(row["device_model"])
            self.assertIsNone(row["android_api"])
        finally:
            conn.close()

        # Token divergente ou ausente em duplicata: 409 DUPLICATE.
        root2 = helpers.temp_data_dir(self)
        data2 = helpers.make_valid_batch(key="idem-diff")
        other_token = ("app_other_" + "B" * 40)[:48]
        with serve(root2) as port:
            status, _, raw = post_zip(port, data2, extra_headers={"X-Delete-Token": app_token})
            self.assertEqual(status, 201, raw)
            for extra in ({"X-Delete-Token": other_token}, {}):
                status, _, raw = post_zip(port, data2, extra_headers=extra)
                self.assertEqual(status, 409)
                self.assertEqual(json.loads(raw), {"error": "DUPLICATE"})
            status, _, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{helpers.det_uuid('batch:idem-diff')}",
                headers={"Authorization": f"Bearer {other_token}"},
            )
            self.assertEqual(status, 403)
            status, _, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{helpers.det_uuid('batch:idem-diff')}",
                headers={"Authorization": f"Bearer {app_token}"},
            )
            self.assertEqual(status, 204)

        # Sem X-Delete-Token continua gerando token aleatório (compatível com curl).
        root3 = helpers.temp_data_dir(self)
        data3 = helpers.make_valid_batch(key="idem-gen")
        with serve(root3) as port:
            status, _, raw = post_zip(port, data3)
            self.assertEqual(status, 201, raw)
            generated = json.loads(raw)["delete_token"]
            self.assertRegex(generated, r"^[A-Za-z0-9_-]{32,128}$")
            status, _, raw = post_zip(port, data3)
            self.assertEqual(status, 409)
            # Header inválido é recusado antes de gravar/consumir rate limit.
            for bad in ("x" * 31, "x" * 129, "x" * 47 + "!"):
                status, _, raw = post_zip(
                    port,
                    helpers.make_valid_batch(key=f"idem-bad-{len(bad)}-{bad[-1]}"),
                    extra_headers={"X-Delete-Token": bad},
                )
                self.assertEqual(status, 400, bad)
                self.assertEqual(json.loads(raw), {"error": "BAD_REQUEST"})
            status, _, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{helpers.det_uuid('batch:idem-gen')}",
                headers={"Authorization": f"Bearer {generated}"},
            )
            self.assertEqual(status, 204)

        # Retry de lote rejeitado NÃO devolve 200: 409 DUPLICATE.
        root4 = helpers.temp_data_dir(self)
        data4 = helpers.make_valid_batch(key="idem-rejected")
        with serve(root4) as port:
            status, _, raw = post_zip(port, data4, extra_headers={"X-Delete-Token": app_token})
            self.assertEqual(status, 201, raw)
            ingest.run_ingest(root4)
            ingest.moderate(
                root4, helpers.det_uuid("batch:idem-rejected"), "rejected", reason="moderation_test"
            )
            status, _, raw = post_zip(port, data4, extra_headers={"X-Delete-Token": app_token})
            self.assertEqual(status, 409, raw)
            self.assertEqual(json.loads(raw), {"error": "DUPLICATE"})

    def test_post_rejects_bad_requests_limits_and_duplicates(self):
        root = helpers.temp_data_dir(self)
        good = helpers.make_valid_batch(key="req-ok")
        with serve(root) as port:
            status, _, raw = post_zip(port, good, content_type="text/plain")
            self.assertEqual(status, 415)
            self.assertEqual(json.loads(raw), {"error": "UNSUPPORTED_MEDIA_TYPE"})

            status, _, raw = post_zip(port, b"nao e zip")
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(raw), {"error": "BAD_ZIP"})

            # Content-Length ausente
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.putrequest("POST", "/v1/voice-contributions")
            conn.putheader("Content-Type", "application/zip")
            conn.endheaders()
            resp = conn.getresponse()
            self.assertEqual(resp.status, 411)
            self.assertEqual(json.loads(resp.read()), {"error": "LENGTH_REQUIRED"})
            conn.close()

            # Content-Length acima de 8 MiB é recusado sem ler o corpo
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.putrequest("POST", "/v1/voice-contributions")
            conn.putheader("Content-Type", "application/zip")
            conn.putheader("Content-Length", str(8 * 1024 * 1024 + 1))
            conn.endheaders()
            resp = conn.getresponse()
            self.assertEqual(resp.status, 413)
            self.assertEqual(json.loads(resp.read()), {"error": "TOO_LARGE"})
            conn.close()

            bad_consent_manifest, files = helpers.make_batch_parts(key="req-consent")
            bad_consent_manifest["consent"]["version"] = "antiga"
            bad_consent = helpers.build_zip(bad_consent_manifest, files)
            status, _, raw = post_zip(port, bad_consent)
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(raw), {"error": "CONSENT_VERSION"})

            extra = helpers.build_zip(*helpers.make_batch_parts(key="req-extra"), extra_entries={"x.txt": b"x"})
            status, _, raw = post_zip(port, extra)
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(raw), {"error": "BAD_ZIP"})

            status, _, raw = post_zip(port, good)
            self.assertEqual(status, 201)
            status, _, raw = post_zip(port, good)
            self.assertEqual(status, 409)
            self.assertEqual(json.loads(raw), {"error": "DUPLICATE"})
            self.assertEqual(len(list((root / "quarantine").glob("*.zip"))), 1)

    def test_rate_limits_install_ip_global_cap(self):
        root = helpers.temp_data_dir(self)
        with serve(root, install_day_limit=1, ip_hour_limit=50, ip_day_limit=50, global_cap=50) as port:
            self.assertEqual(post_zip(port, helpers.make_valid_batch(key="rl-i1-a"))[0], 201)
            s2, _, raw = post_zip(
                port,
                helpers.make_valid_batch(key="rl-i1-b", install_id=helpers.det_uuid("install:rl-i1-a")),
            )
            self.assertEqual(s2, 429)
            self.assertEqual(json.loads(raw), {"error": "RATE_LIMITED"})
            self.assertEqual(post_zip(port, helpers.make_valid_batch(key="rl-i2"))[0], 201)

        root2 = helpers.temp_data_dir(self)
        with serve(root2, ip_hour_limit=1, install_day_limit=50, global_cap=50) as port:
            self.assertEqual(post_zip(port, helpers.make_valid_batch(key="rl-ip-a"))[0], 201)
            status, _, raw = post_zip(port, helpers.make_valid_batch(key="rl-ip-b"))
            self.assertEqual(status, 429)
            self.assertEqual(json.loads(raw), {"error": "RATE_LIMITED"})

        root3 = helpers.temp_data_dir(self)
        with serve(root3, global_cap=1) as port:
            self.assertEqual(post_zip(port, helpers.make_valid_batch(key="cap-a"))[0], 201)
            status, _, raw = post_zip(port, helpers.make_valid_batch(key="cap-b"))
            self.assertEqual(status, 503)
            self.assertEqual(json.loads(raw), {"error": "UNAVAILABLE"})

    def test_global_cap_counts_only_quarantine_and_approved(self):
        root = helpers.temp_data_dir(self)
        with serve(
            root,
            global_cap=1,
            install_day_limit=50,
            ip_hour_limit=50,
            ip_day_limit=50,
        ) as port:
            first = helpers.make_valid_batch(key="cap-rej-a", seed=1)
            status, _, raw = post_zip(port, first)
            self.assertEqual(status, 201, raw)
            first_id = json.loads(raw)["batch_id"]
            ingest.run_ingest(root)
            ingest.moderate(root, first_id, "rejected", reason="moderation_test")
            # Rejeitado não conta no teto global: novo lote é aceito.
            status, _, raw = post_zip(port, helpers.make_valid_batch(key="cap-rej-b", seed=2))
            self.assertEqual(status, 201, raw)
            # Agora há 1 lote quarentena/approved ativo => teto bloqueia.
            status, _, raw = post_zip(port, helpers.make_valid_batch(key="cap-rej-c", seed=3))
            self.assertEqual(status, 503, raw)
            self.assertEqual(json.loads(raw), {"error": "UNAVAILABLE"})

    def test_rate_limit_precheck_without_token_and_release_on_failure(self):
        root = helpers.temp_data_dir(self)
        # Preenche o teto global via outra instância (limiter desta instância começa vazio).
        with serve(root) as pre_port:
            status, _, raw = post_zip(pre_port, helpers.make_valid_batch(key="prefill-cap", seed=1))
            self.assertEqual(status, 201, raw)
            prefill_id = json.loads(raw)["batch_id"]
        data_b = helpers.make_valid_batch(key="cap-attempt", seed=2)
        with serve(
            root,
            global_cap=1,
            install_day_limit=1,
            ip_hour_limit=1,
            ip_day_limit=1,
        ) as port:
            # reserve_ex acontece e receive_batch falha pelo cap: a reserva é liberada.
            status, _, raw = post_zip(port, data_b)
            self.assertEqual(status, 503, raw)
            self.assertEqual(json.loads(raw), {"error": "UNAVAILABLE"})
            ingest.run_ingest(root)
            ingest.moderate(root, prefill_id, "rejected", reason="moderation_test")
            # Se a reserva falha não tivesse sido liberada, este POST daria 429.
            status, _, raw = post_zip(port, data_b)
            self.assertEqual(status, 201, raw)
            # Requisição nova sem X-Delete-Token: pré-checagem de IP antes de ler o corpo.
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.putrequest("POST", "/v1/voice-contributions")
            conn.putheader("Content-Type", "application/zip")
            conn.putheader("Content-Length", "100")  # corpo NÃO é enviado de propósito
            conn.endheaders()
            resp = conn.getresponse()
            self.assertEqual(resp.status, 429)
            self.assertEqual(json.loads(resp.read()), {"error": "RATE_LIMITED"})
            conn.close()

    def test_rate_limiter_release_reservation_unit(self):
        now = [1000.0]
        limiter = server.RateLimiter(
            install_day_limit=1,
            ip_hour_limit=1,
            ip_day_limit=1,
            clock=lambda: now[0],
        )
        stamp = limiter.reserve_ex("install-x", "203.0.113.9")
        self.assertIsNotNone(stamp)
        self.assertFalse(limiter.reserve("install-x", "203.0.113.9"))
        self.assertTrue(limiter.release("install-x", "203.0.113.9", stamp))
        self.assertEqual(limiter._install, {})
        self.assertEqual(limiter._ip, {})
        self.assertTrue(limiter.reserve("install-x", "203.0.113.9"))

    def test_rate_limiter_windows_in_memory(self):
        now = [1000.0]
        limiter = server.RateLimiter(
            install_day_limit=2,
            ip_hour_limit=1,
            ip_day_limit=2,
            clock=lambda: now[0],
        )
        self.assertTrue(limiter.reserve("i1", "1.2.3.4"))
        self.assertFalse(limiter.reserve("i2", "1.2.3.4"))
        now[0] += 3601.0
        self.assertTrue(limiter.ip_allowed("1.2.3.4"))
        self.assertTrue(limiter.reserve("i2", "1.2.3.4"))
        self.assertFalse(limiter.reserve("i3", "1.2.3.4"))  # 2/dia por IP
        now[0] += 86_401.0
        self.assertTrue(limiter.reserve("i2", "1.2.3.4"))
        self.assertTrue(limiter.reserve("i2", "1.2.3.9"))
        self.assertFalse(limiter.reserve("i2", "1.2.3.10"))  # 2/dia por install_id

    def test_rate_limiter_expires_and_sweeps_memory_entries(self):
        now = [1000.0]
        limiter = server.RateLimiter(
            install_day_limit=100,
            ip_hour_limit=100,
            ip_day_limit=100,
            clock=lambda: now[0],
            sweep_interval=300.0,
        )
        for i in range(20):
            self.assertTrue(limiter.reserve(f"inst-{i}", f"203.0.113.{i}"))
        self.assertEqual(len(limiter._install), 20)
        self.assertEqual(len(limiter._ip), 20)
        # Antes de 24 h o sweep explícito não remove entradas ativas.
        self.assertEqual(limiter.sweep(now[0] + 3600.0), 0)
        self.assertEqual(len(limiter._install), 20)
        now[0] += 86_401.0
        self.assertEqual(limiter.sweep(), 40)  # 20 install_ids + 20 IPs expirados
        self.assertEqual(limiter._install, {})
        self.assertEqual(limiter._ip, {})

        # O próximo reserve depois de 24 h também varre automaticamente as chaves velhas.
        for i in range(5):
            self.assertTrue(limiter.reserve(f"old-{i}", f"198.51.100.{i}"))
        now[0] += 86_401.0
        self.assertTrue(limiter.reserve("fresh-install", "198.51.100.200"))
        self.assertEqual(set(limiter._install.keys()), {"fresh-install"})
        self.assertEqual(set(limiter._ip.keys()), {"198.51.100.200"})

    def test_delete_token_tombstone_and_snapshot_conflict(self):
        root = helpers.temp_data_dir(self)
        with serve(root) as port:
            data = helpers.make_valid_batch(key="del-ok")
            status, _, raw = post_zip(port, data)
            self.assertEqual(status, 201)
            payload = json.loads(raw)
            batch_id = payload["batch_id"]
            token = payload["delete_token"]
            status, _, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{batch_id}",
                headers={"Authorization": "Bearer errado"},
            )
            self.assertEqual(status, 403)
            self.assertEqual(json.loads(raw), {"error": "FORBIDDEN"})
            status, _, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{helpers.det_uuid('nao-existe')}",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(status, 404)
            self.assertEqual(json.loads(raw), {"error": "NOT_FOUND"})

            status, headers, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{batch_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(status, 204)
            self.assertEqual(raw, b"")
            self.assertIsNone(headers.get("Server"))
            self.assertEqual(list((root / "quarantine").glob("*.zip")), [])
            tomb = json.loads((root / "deleted" / f"{batch_id}.json").read_text())
            self.assertEqual(tomb["batch_id"], batch_id)
            self.assertEqual(tomb["zip_sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(len(tomb["clip_sha256"]), 10)
            self.assertNotIn(token, json.dumps(tomb))

            # idempotente com o mesmo token
            status, _, _ = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{batch_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(status, 204)

        conn = storage.connect(root)
        try:
            row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
            self.assertEqual(row["state"], "deleted")
            self.assertEqual(row["reason"], "deleted_by_owner")
            self.assertIsNone(row["snapshot_id"])
            # Anonimização/limpeza dos dados pessoais/identificadores da linha
            self.assertEqual(row["install_id"], "")
            self.assertEqual(row["session_id"], "")
            self.assertIsNone(row["device_model"])
            self.assertIsNone(row["android_api"])
            # Metadados técnicos/hashes/token/timestamps permanecem para tombstone/dedupe
            self.assertEqual(row["batch_id"], batch_id)
            self.assertEqual(row["zip_sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(row["zip_size"], len(data))
            self.assertEqual(row["delete_token_hash"], storage.token_hash(token))
            self.assertIsNotNone(row["received_at"])
            self.assertIsNotNone(row["deleted_at"])
            self.assertEqual(row["updated_at"], row["deleted_at"])
        finally:
            conn.close()

        # Fluxo completo com 3 contribuidores -> snapshot -> DELETE 409
        root2 = helpers.temp_data_dir(self)
        batches = []
        with serve(root2) as port:
            for idx in range(3):
                key = f"snap-{idx}"
                status, _, raw = post_zip(port, helpers.make_valid_batch(key=key, seed=idx + 1))
                self.assertEqual(status, 201)
                payload = json.loads(raw)
                batches.append((payload["batch_id"], payload["delete_token"], key))
            results = ingest.run_ingest(root2)
            self.assertTrue(all(r["state"] == "quarantine" for r in results), results)
            for batch_id, _, _ in batches:
                ingest.moderate(root2, batch_id, "approved")
            summary = snapshot.create_snapshot(
                root2, version="snapshot-v1-20261226", now="2026-12-26T19:00:00Z"
            )
            self.assertEqual(summary["counts"]["batches"], 3)
            self.assertGreaterEqual(summary["heldout_contributors"], 2)
            batch_id, token, key = batches[0]
            status, _, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{batch_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(status, 409)
            self.assertEqual(json.loads(raw), {"error": "SNAPSHOTTED"})
            conn = storage.connect(root2)
            try:
                row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
                self.assertEqual(row["state"], "approved")
                self.assertEqual(row["snapshot_id"], "snapshot-v1-20261226")
            finally:
                conn.close()
            self.assertTrue(any((root2 / "approved").glob("*.zip")))


if __name__ == "__main__":
    unittest.main()
