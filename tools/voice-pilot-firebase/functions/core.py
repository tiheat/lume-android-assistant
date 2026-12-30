#!/usr/bin/env python3
"""Regras de negócio do backend Firebase do piloto de voz "oi, lume" (#75, ADR 0035).

Somente biblioteca padrão: sem SDK Firebase, sem rede, sem disco. Toda a
infraestrutura (Firestore, Cloud Storage, Auth Admin, Secret Manager) entra por
adaptadores injetados (DocStore/Tx, BlobStore, AuthAdmin, SecretsAdmin), o que
permite testar prepare/complete/delete/retenção/snapshot/withdraw offline.

Privacidade: nada aqui grava áudio ou PII em log; UUIDs crus de install/session
nunca são persistidos no Firestore (só HMACs); token de exclusão só vira SHA-256;
manifesto salvo já é sanitizado; logs recebem só IDs técnicos/códigos/contagens.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Protocol

import validate

# ---------------------------------------------------------------------------
# Constantes de contrato/negócio
# ---------------------------------------------------------------------------
CONSENT_VERSION = validate.CONSENT_VERSION  # piloto-2026-12-28-v3
CONSENT_LICENSE = "CC0-1.0"
RAW_AUDIO = "private"
MAX_ZIP_BYTES = validate.MAX_ZIP_BYTES

URL_TTL_SECONDS = 600
INCOMING_MAX_AGE = timedelta(hours=24)
REJECTED_RETENTION = timedelta(days=7)
QUARANTINE_RETENTION = timedelta(days=30)
POST_PILOT_AUDIO_RETENTION = timedelta(days=90)
PILOT_MAX_DURATION = timedelta(days=90)  # auto-fim se pilot_ended_at ausente
POST_PILOT_METADATA_YEARS = 2
ORPHAN_MIN_AGE = timedelta(hours=1)  # reconciliação não apaga objeto recém-criado (copy→tx)

UID_DAILY_LIMIT = 10
UID_PENDING_LIMIT = 3
IP_HOURLY_LIMIT = 20
IP_DAILY_LIMIT = 100
COMPLETE_HOURLY_LIMIT = 60
DELETE_HOURLY_LIMIT = 30
GLOBAL_CAP_DEFAULT = 200
RATE_LIMIT_TTL = timedelta(hours=48)

ACTIVE_STATES = frozenset({"pending_upload", "quarantine", "approved"})
PREFIXES = ("incoming", "quarantine", "approved", "rejected")

_UUID4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_DELETE_TOKEN = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
_SLUG = re.compile(r"^[a-z0-9_]{1,64}$")
_VERSION_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_UTC_Z = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_PREPARE_KEYS = frozenset(
    {
        "batch_id",
        "session_id",
        "install_id",
        "consent_version",
        "zip_size",
        "zip_sha256",
        "delete_token",
        "invite",
    }
)
_PREPARE_REQUIRED = _PREPARE_KEYS - {"invite"}
_COMPLETE_KEYS = frozenset({"batch_id", "delete_token"})
_DELETE_KEYS = frozenset({"batch_id", "delete_token"})


# ---------------------------------------------------------------------------
# Erros e utilidades
# ---------------------------------------------------------------------------
class CoreError(Exception):
    """Erro de contrato mapeável para HttpsError no adaptador Firebase."""

    def __init__(self, https_code: str, error: str, reason: str | None = None, http_status: int | None = None):
        super().__init__(f"{https_code}:{error}:{reason or ''}")
        self.https_code = https_code  # invalid-argument, failed-precondition, ...
        self.error = error  # details.error (contrato com o app)
        self.reason = reason or error.lower()
        self.http_status = http_status


class PreconditionFailed(Exception):
    """GCS/Fake: generation/destino não confere (HTTP 412)."""


def error_from_validation(exc: validate.ValidationError) -> CoreError:
    code = exc.code
    if code == "TOO_LARGE":
        return CoreError("invalid-argument", "TOO_LARGE", exc.reason, 413)
    if code == "DUPLICATE":
        return CoreError("already-exists", "DUPLICATE", exc.reason, 409)
    if code in ("BAD_ZIP", "BAD_MANIFEST", "BAD_AUDIO", "CONSENT_VERSION"):
        return CoreError("invalid-argument", code, exc.reason, 400)
    return CoreError("invalid-argument", "BAD_REQUEST", exc.reason, 400)


def _is_unsafe_zip_error(exc: validate.ValidationError) -> bool:
    if exc.code != "BAD_ZIP":
        return exc.code == "TOO_LARGE"
    return exc.reason in {
        "unsafe_name",
        "unsafe_path",
        "symlink_or_special_file",
        "encrypted",
        "zip_bomb",
        "too_many_entries",
        "bad_sizes",
        "size_mismatch",
        "corrupt_entry",
        "invalid_zip",
        "empty",
        "empty_zip",
        "duplicate_entry",
        "unsupported_compression",
    }


def now_utc(now: datetime | str | None = None) -> datetime:
    if now is None:
        dt = datetime.now(timezone.utc)
    elif isinstance(now, datetime):
        dt = now
    else:
        dt = parse_datetime(now)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_datetime(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise ValueError("data vazia")
        if _DATE_ONLY.fullmatch(raw):
            dt = datetime.strptime(raw, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        else:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
    else:
        raise ValueError("data invalida")
    return dt.astimezone(timezone.utc).replace(microsecond=0)


def parse_optional_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return parse_datetime(value)
    if not isinstance(value, str):
        return None
    try:
        return parse_datetime(value)
    except ValueError:
        return None


def _add_years(dt: datetime, years: int) -> datetime:
    try:
        return dt.replace(year=dt.year + years)
    except ValueError:
        return dt.replace(year=dt.year + years, day=28)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def token_hash(token: str) -> str:
    return sha256_hex(token.encode("utf-8"))


def hmac_hex(secret: str | bytes, domain: str, value: str) -> str:
    key = secret.encode("utf-8") if isinstance(secret, str) else secret
    return hmac.new(key, f"{domain}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()


def _hmac_equal(left: str, right: str) -> bool:
    return bool(left and right) and hmac.compare_digest(left, right)


class HmacKeys:
    """Segredos separados por domínio: uid (destruído em fim+90d) e resto."""

    def __init__(self, uid_secret: str | bytes, main_secret: str | bytes):
        if not uid_secret or not main_secret:
            raise ValueError("segredos HMAC ausentes")
        self.uid_secret = uid_secret
        self.main_secret = main_secret

    def uid(self, uid: str) -> str:
        return hmac_hex(self.uid_secret, "uid", uid)

    def session(self, session_id: str) -> str:
        return hmac_hex(self.main_secret, "session", session_id)

    def install(self, install_id: str) -> str:
        return hmac_hex(self.main_secret, "install", install_id)

    def ip(self, ip: str) -> str:
        return hmac_hex(self.main_secret, "ip", ip)


def _parse_utc_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or _UTC_Z.fullmatch(value) is None:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _validate_uuid4(value: Any, field: str) -> str:
    if not isinstance(value, str) or _UUID4.fullmatch(value) is None:
        raise CoreError("invalid-argument", "BAD_REQUEST", field, 400)
    return value


def _validate_delete_token(value: Any) -> str:
    if not isinstance(value, str) or _DELETE_TOKEN.fullmatch(value) is None:
        raise CoreError("invalid-argument", "BAD_REQUEST", "delete_token", 400)
    return value


def sanitize_manifest(manifest: dict[str, Any], install_key: str, session_key: str) -> dict[str, Any]:
    """Manifesto técnico persistido: nunca contém IDs crus, device ou accepted_at.

    Mantém schema/batch/consent(version,license)/app/wake_model/capture/clips/ambient
    e substitui session_id/install_id pelos HMACs (session_key/install_key).
    """
    out: dict[str, Any] = {}
    for key in ("schema_version", "batch_id"):
        if key in manifest:
            out[key] = manifest[key]
    out["session_key"] = session_key
    out["install_key"] = install_key
    consent = manifest.get("consent")
    if isinstance(consent, dict):
        out["consent"] = {
            "version": consent.get("version"),
            "license": consent.get("license"),
        }
    for key in ("app", "wake_model", "capture", "clips", "ambient"):
        if key in manifest:
            out[key] = manifest[key]
    return out


def _strip_manifest_keys(manifest: dict[str, Any]) -> dict[str, Any]:
    """Remove HMACs de install/session do manifesto sanitizado na purga pós-fim."""
    out = copy.deepcopy(manifest)
    out.pop("session_key", None)
    out.pop("install_key", None)
    return out


def _clip_hashes_from_manifest(manifest: dict[str, Any] | None) -> list[str]:
    if not isinstance(manifest, dict):
        return []
    hashes: list[str] = []
    for clip in manifest.get("clips") or []:
        if isinstance(clip, dict) and isinstance(clip.get("sha256"), str):
            hashes.append(clip["sha256"])
    ambient = manifest.get("ambient")
    if isinstance(ambient, dict) and isinstance(ambient.get("sha256"), str):
        hashes.append(ambient["sha256"])
    return hashes


def _batch_clip_hashes(batch: dict[str, Any]) -> list[str]:
    hashes = batch.get("clip_hashes")
    if isinstance(hashes, list) and all(isinstance(h, str) for h in hashes):
        return list(hashes)
    return _clip_hashes_from_manifest(batch.get("manifest_sanitized"))


def _log(log: Callable[[str], None] | None, event: str, **fields: Any) -> None:
    if log is None:
        return
    safe = {"event": event}
    for key in ("batch_id", "state", "error", "reason", "count", "action"):
        if key in fields and fields[key] is not None:
            safe[key] = fields[key]
    log(json.dumps(safe, separators=(",", ":"), sort_keys=True, ensure_ascii=True))


def _persist_pilot_config(store: DocStore, **updates: Any) -> dict[str, Any]:
    """Lê o config atual, aplica updates e grava (sempre com enabled explícito)."""
    conf = get_pilot_config(store)
    conf.update(updates)
    stored = {
        k: v
        for k, v in conf.items()
        if k not in DEFAULT_PILOT_CONFIG or v != DEFAULT_PILOT_CONFIG[k] or k == "enabled"
    }
    stored["enabled"] = bool(conf.get("enabled", False))
    store.set("config", "pilot", stored)
    return stored


# ---------------------------------------------------------------------------
# Adaptadores (protocolos)
# ---------------------------------------------------------------------------
class Tx(Protocol):
    def get(self, path: str, doc_id: str) -> dict[str, Any] | None: ...
    def set(self, path: str, doc_id: str, data: dict[str, Any]) -> None: ...
    def delete(self, path: str, doc_id: str) -> None: ...


class DocStore(Protocol):
    def get(self, path: str, doc_id: str) -> dict[str, Any] | None: ...
    def set(self, path: str, doc_id: str, data: dict[str, Any]) -> None: ...
    def delete(self, path: str, doc_id: str) -> None: ...
    def list(self, path: str) -> dict[str, dict[str, Any]]: ...
    def tx(self, fn: Callable[[Tx], Any]) -> Any: ...


class BlobStore(Protocol):
    def sign_put(self, batch_id: str, zip_size: int, expires_in: int) -> dict[str, Any]: ...
    def head(self, prefix: str, batch_id: str) -> dict[str, Any] | None: ...
    def download(self, prefix: str, batch_id: str, generation: str | None = None) -> bytes: ...
    def copy(
        self,
        src_prefix: str,
        dst_prefix: str,
        batch_id: str,
        source_generation: str | None,
        dest_generation_match: int | None = 0,
    ) -> dict[str, Any]: ...
    def delete(self, prefix: str, batch_id: str, generation: str | None = None) -> bool: ...
    def list(self, prefix: str) -> list[dict[str, Any]]: ...


class AuthAdmin(Protocol):
    def delete_all_users(self) -> int: ...


class SecretsAdmin(Protocol):
    def destroy_uid_secret(self) -> int: ...


# ---------------------------------------------------------------------------
# Config / limites / contadores
# ---------------------------------------------------------------------------
DEFAULT_PILOT_CONFIG: dict[str, Any] = {
    "enabled": False,
    "global_cap": GLOBAL_CAP_DEFAULT,
    "invite_required": False,
    "accepted_consent_versions": [CONSENT_VERSION],
    "pilot_started_at": None,
    "pilot_planned_end_at": None,
    "pilot_ended_at": None,
}


def get_pilot_config(store: DocStore, tx: Tx | None = None) -> dict[str, Any]:
    conf = (tx.get("config", "pilot") if tx is not None else store.get("config", "pilot")) or {}
    merged = dict(DEFAULT_PILOT_CONFIG)
    merged.update(conf)
    return merged


def _bump_counter(tx: Tx, delta_active: int = 0, delta_pending_uid: str | None = None, delta_pending: int = 0) -> None:
    counters = tx.get("config", "counters") or {}
    if delta_active:
        counters["active_count"] = max(0, int(counters.get("active_count", 0)) + delta_active)
    tx.set("config", "counters", counters)


def _update_uid_limits(
    tx: Tx,
    uid_limits_id: str,
    now: datetime,
    *,
    reserve: bool = False,
    delta_pending: int = 0,
    accepted_limit: int | None = None,
    pending_limit: int | None = None,
) -> dict[str, Any]:
    doc = tx.get("uid_limits", uid_limits_id) or {}
    try:
        accepted = [float(t) for t in doc.get("accepted", [])]
    except (TypeError, ValueError):
        accepted = []
    now_ts = now.timestamp()
    accepted = [t for t in accepted if t > now_ts - 86400.0]
    pending = max(0, int(doc.get("pending_count", 0)) + delta_pending)
    if reserve:
        if accepted_limit is not None and len(accepted) >= accepted_limit:
            raise CoreError("resource-exhausted", "RATE_LIMITED", "uid_daily", 429)
        if pending_limit is not None and pending >= pending_limit:
            raise CoreError("resource-exhausted", "RATE_LIMITED", "uid_pending", 429)
        accepted.append(now_ts)
        pending += 1
    result = {
        "accepted": accepted,
        "pending_count": pending,
        "updated_at": iso(now),
        "expire_at": now + RATE_LIMIT_TTL,
    }
    tx.set("uid_limits", uid_limits_id, result)
    return result


def _check_ip_limits(tx: Tx, keys: HmacKeys, ip: str | None, now: datetime, *, reserve: bool) -> None:
    if not ip:
        return
    doc_id = "ip_" + keys.ip(ip)
    doc = tx.get("rate_limits", doc_id) or {}
    now_ts = now.timestamp()
    try:
        stamps = [float(t) for t in doc.get("timestamps", [])]
    except (TypeError, ValueError):
        stamps = []
    stamps = [t for t in stamps if t > now_ts - 86400.0]
    hour_count = sum(1 for t in stamps if t > now_ts - 3600.0)
    if reserve and (hour_count >= IP_HOURLY_LIMIT or len(stamps) >= IP_DAILY_LIMIT):
        raise CoreError("resource-exhausted", "RATE_LIMITED", "ip_limit", 429)
    if reserve:
        stamps.append(now_ts)
    tx.set(
        "rate_limits",
        doc_id,
        {
            "timestamps": stamps,
            "updated_at": iso(now),
            "expire_at": now + RATE_LIMIT_TTL,
        },
    )


def _check_action_limit(tx: Tx, keys: HmacKeys, contributor_id: str, action: str, limit: int, now: datetime) -> None:
    doc_id = f"action_{action}_{contributor_id[:32]}"
    doc = tx.get("rate_limits", doc_id) or {}
    now_ts = now.timestamp()
    try:
        stamps = [float(t) for t in doc.get("timestamps", [])]
    except (TypeError, ValueError):
        stamps = []
    stamps = [t for t in stamps if t > now_ts - 3600.0]
    if len(stamps) >= limit:
        raise CoreError("resource-exhausted", "RATE_LIMITED", f"{action}_limit", 429)
    stamps.append(now_ts)
    tx.set(
        "rate_limits",
        doc_id,
        {
            "timestamps": stamps,
            "updated_at": iso(now),
            "expire_at": now + RATE_LIMIT_TTL,
        },
    )


def _require_auth(uid: Any) -> str:
    if not isinstance(uid, str) or not uid:
        raise CoreError("unauthenticated", "UNAUTHENTICATED", "auth", 401)
    return uid


# ---------------------------------------------------------------------------
# prepareContribution
# ---------------------------------------------------------------------------
def _validate_prepare_payload(data: Any, accepted_versions: Iterable[str]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise CoreError("invalid-argument", "BAD_REQUEST", "payload", 400)
    keys = set(data.keys())
    if not _PREPARE_REQUIRED.issubset(keys) or not keys.issubset(_PREPARE_KEYS):
        missing = _PREPARE_REQUIRED - keys
        if missing:
            raise CoreError("invalid-argument", "BAD_REQUEST", "missing_fields", 400)
        raise CoreError("invalid-argument", "BAD_REQUEST", "extra_fields", 400)
    batch_id = _validate_uuid4(data["batch_id"], "batch_id")
    session_id = _validate_uuid4(data["session_id"], "session_id")
    install_id = _validate_uuid4(data["install_id"], "install_id")
    consent_version = data["consent_version"]
    if not isinstance(consent_version, str) or consent_version not in set(accepted_versions):
        raise CoreError("invalid-argument", "CONSENT_VERSION", "consent_version", 400)
    zip_size = data["zip_size"]
    if type(zip_size) is not int or zip_size <= 0:
        raise CoreError("invalid-argument", "BAD_REQUEST", "zip_size", 400)
    if zip_size > MAX_ZIP_BYTES:
        raise CoreError("invalid-argument", "TOO_LARGE", "zip_size", 400)
    zip_sha = data["zip_sha256"]
    if not isinstance(zip_sha, str) or _HEX64.fullmatch(zip_sha) is None:
        raise CoreError("invalid-argument", "BAD_REQUEST", "zip_sha256", 400)
    delete_token = _validate_delete_token(data["delete_token"])
    invite = data.get("invite")
    if invite is not None and (not isinstance(invite, str) or len(invite) > 512):
        raise CoreError("permission-denied", "INVITE_REQUIRED", "invite_format", 403)
    return {
        "batch_id": batch_id,
        "session_id": session_id,
        "install_id": install_id,
        "consent_version": consent_version,
        "zip_size": zip_size,
        "zip_sha256": zip_sha,
        "delete_token": delete_token,
        "invite": invite,
    }


def _check_invite(config: dict[str, Any], invite: str | None, invite_sha256: str | None) -> None:
    if not config.get("invite_required"):
        return
    if not invite_sha256 or not isinstance(invite, str) or not invite:
        raise CoreError("permission-denied", "INVITE_REQUIRED", "invite_missing", 403)
    provided = sha256_hex(invite.encode("utf-8"))
    if not hmac.compare_digest(provided, invite_sha256.lower()):
        raise CoreError("permission-denied", "INVITE_REQUIRED", "invite_invalid", 403)


def _signed_upload(blobs: BlobStore, batch_id: str, zip_size: int) -> dict[str, Any]:
    return blobs.sign_put(batch_id, zip_size, URL_TTL_SECONDS)


def prepare_contribution(
    store: DocStore,
    blobs: BlobStore,
    keys: HmacKeys,
    uid: Any,
    data: Any,
    *,
    now: datetime | str | None = None,
    ip: str | None = None,
    invite_sha256: str | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Valida, reserva quota/rate limit e devolve URL V4 assinada (ou recibo idempotente)."""
    uid_s = _require_auth(uid)
    current = now_utc(now)
    contributor_id = keys.uid(uid_s)
    config = get_pilot_config(store)
    accepted_versions = config.get("accepted_consent_versions") or [CONSENT_VERSION]
    req = _validate_prepare_payload(data, accepted_versions)
    _check_invite(config, req.get("invite"), invite_sha256)
    install_key = keys.install(req["install_id"])
    session_key = keys.session(req["session_id"])
    token_hmac = token_hash(req["delete_token"])
    batch_id = req["batch_id"]
    zip_sha = req["zip_sha256"]
    zip_size = req["zip_size"]
    now_s = iso(current)

    def txn(tx: Tx) -> tuple[str, dict[str, Any] | None]:
        conf = get_pilot_config(store, tx)
        if not conf.get("enabled"):
            raise CoreError("unavailable", "UNAVAILABLE", "pilot_disabled", 503)
        end, _planned, _auto = effective_pilot_end(conf)
        if end is not None and current >= end:
            raise CoreError("unavailable", "UNAVAILABLE", "pilot_ended", 503)
        existing = tx.get("batches", batch_id)
        if existing is not None:
            if (
                existing.get("delete_token_hash") != token_hmac
                or existing.get("zip_sha256") != zip_sha
                or existing.get("zip_size") != zip_size
            ):
                raise CoreError("already-exists", "DUPLICATE", "duplicate_batch", 409)
            if existing.get("contributor_id") != contributor_id:
                raise CoreError("already-exists", "DUPLICATE", "duplicate_owner", 409)
            state = existing.get("state")
            if state == "pending_upload":
                _check_action_limit(tx, keys, contributor_id, "prepare_retry", 120, current)
                return ("pending", existing)
            if state in ("quarantine", "approved"):
                return ("receipt", existing)
            raise CoreError("already-exists", "DUPLICATE", "duplicate_state", 409)

        zip_index = tx.get("zip_hashes", zip_sha)
        if zip_index is not None and zip_index.get("batch_id") != batch_id:
            raise CoreError("already-exists", "DUPLICATE", "duplicate_zip", 409)

        counters = tx.get("config", "counters") or {}
        cap = int(conf.get("global_cap") or GLOBAL_CAP_DEFAULT)
        if int(counters.get("active_count", 0)) >= cap:
            raise CoreError("unavailable", "UNAVAILABLE", "global_cap", 503)

        _update_uid_limits(
            tx,
            contributor_id,
            current,
            reserve=True,
            accepted_limit=UID_DAILY_LIMIT,
            pending_limit=UID_PENDING_LIMIT,
        )
        _check_ip_limits(tx, keys, ip, current, reserve=True)
        _check_action_limit(tx, keys, contributor_id, "prepare", 60, current)

        batch = {
            "batch_id": batch_id,
            "state": "pending_upload",
            "reason": "awaiting_upload",
            "validated": False,
            "owner_hmac": contributor_id,
            "contributor_id": contributor_id,
            "install_key": install_key,
            "session_key": session_key,
            "consent_version": req["consent_version"],
            "consent_license": CONSENT_LICENSE,
            "raw_audio": RAW_AUDIO,
            "zip_sha256": zip_sha,
            "zip_size": zip_size,
            "delete_token_hash": token_hmac,
            "created_at": now_s,
            "updated_at": now_s,
            "upload_expires_at": iso(current + timedelta(seconds=URL_TTL_SECONDS)),
            "received_at": None,
            "rejected_at": None,
            "deleted_at": None,
            "withdrawn_at": None,
            "quarantine_expires_at": None,
            "snapshot_id": None,
            "audio_purged_at": None,
            "clip_hashes": [],
        }
        tx.set("batches", batch_id, batch)
        tx.set(
            "zip_hashes",
            zip_sha,
            {
                "batch_id": batch_id,
                "state": "pending_upload",
                "created_at": now_s,
                "updated_at": now_s,
            },
        )
        _bump_counter(tx, delta_active=1)
        return ("new", batch)

    kind, batch = store.tx(txn)
    if kind in ("pending", "new"):
        upload = _signed_upload(blobs, batch_id, zip_size)
        _log(log, "prepare_upload", batch_id=batch_id, state="pending_upload", action="new" if kind == "new" else "idempotent")
        return {
            "batch_id": batch_id,
            "state": "pending_upload",
            "upload": upload,
            "idempotent": kind == "pending",
        }
    assert batch is not None
    _log(log, "prepare_receipt", batch_id=batch_id, state=batch.get("state"), action="idempotent")
    return {
        "batch_id": batch_id,
        "delete_token": req["delete_token"],
        "state": batch.get("state"),
        "reason": batch.get("reason"),
        "received_at": batch.get("received_at"),
        "idempotent": True,
    }


# ---------------------------------------------------------------------------
# completeContribution
# ---------------------------------------------------------------------------
def _receipt(batch: dict[str, Any], token: str, *, idempotent: bool) -> dict[str, Any]:
    return {
        "batch_id": batch["batch_id"],
        "delete_token": token,
        "state": batch.get("state"),
        "reason": batch.get("reason"),
        "received_at": batch.get("received_at"),
        "idempotent": idempotent,
    }


def _validate_receipt_payload(data: Any, keys_allowed: frozenset[str]) -> tuple[str, str]:
    if not isinstance(data, dict) or set(data.keys()) != keys_allowed:
        raise CoreError("invalid-argument", "BAD_REQUEST", "payload", 400)
    batch_id = _validate_uuid4(data["batch_id"], "batch_id")
    token = _validate_delete_token(data["delete_token"])
    return batch_id, token


def _mark_rejected(
    tx: Tx,
    batch: dict[str, Any],
    reason: str,
    now: datetime,
    *,
    index_zip: bool = True,
    audio_purged: bool = True,
) -> dict[str, Any]:
    current_state = batch.get("state")
    updated = copy.deepcopy(batch)
    updated["state"] = "rejected"
    updated["reason"] = reason[:64]
    updated["validated"] = False
    updated["rejected_at"] = iso(now)
    updated["updated_at"] = iso(now)
    updated["audio_purged_at"] = iso(now) if audio_purged else None
    updated.pop("manifest_sanitized", None)
    updated.pop("clips", None)
    updated["clip_hashes"] = _batch_clip_hashes(batch)
    updated["owner_hmac"] = None
    updated["contributor_id"] = None
    updated["install_key"] = None
    updated["session_key"] = None
    updated["device_model"] = None
    updated["android_api"] = None
    tx.set("batches", batch["batch_id"], updated)
    if index_zip:
        zip_idx = tx.get("zip_hashes", batch["zip_sha256"]) or {
            "batch_id": batch["batch_id"],
            "created_at": iso(now),
        }
        zip_idx["state"] = "rejected"
        zip_idx["updated_at"] = iso(now)
        tx.set("zip_hashes", batch["zip_sha256"], zip_idx)
    if current_state in ACTIVE_STATES:
        _bump_counter(tx, delta_active=-1)
    if current_state == "pending_upload":
        _update_uid_limits(tx, batch["contributor_id"], now, delta_pending=-1)
    return updated


def _mark_quarantine(tx: Tx, batch: dict[str, Any], now: datetime, sanitized_manifest: dict[str, Any]) -> dict[str, Any]:
    updated = copy.deepcopy(batch)
    updated.update(
        {
            "state": "quarantine",
            "reason": "awaiting_moderation",
            "validated": True,
            "received_at": iso(now),
            "updated_at": iso(now),
            "quarantine_expires_at": iso(now + QUARANTINE_RETENTION),
            "manifest_sanitized": sanitized_manifest,
            "consent_version": sanitized_manifest["consent"]["version"],
            "consent_license": sanitized_manifest["consent"]["license"],
            "device_model": batch.get("device_model"),
            "android_api": batch.get("android_api"),
            "clip_hashes": _clip_hashes_from_manifest(sanitized_manifest),
        }
    )
    tx.set("batches", batch["batch_id"], updated)
    zip_idx = tx.get("zip_hashes", batch["zip_sha256"]) or {
        "batch_id": batch["batch_id"],
        "created_at": iso(now),
    }
    zip_idx["state"] = "quarantine"
    zip_idx["updated_at"] = iso(now)
    tx.set("zip_hashes", batch["zip_sha256"], zip_idx)
    for digest in updated["clip_hashes"]:
        tx.set(
            "clip_hashes",
            digest,
            {
                "batch_id": batch["batch_id"],
                "state": "quarantine",
                "created_at": iso(now),
                "updated_at": iso(now),
            },
        )
    if batch.get("state") == "pending_upload":
        _update_uid_limits(tx, batch["contributor_id"], now, delta_pending=-1)
    return updated


def _delete_batch_objects(blobs: BlobStore, batch_id: str) -> None:
    for prefix in PREFIXES:
        try:
            blobs.delete(prefix, batch_id)
        except Exception:  # noqa: BLE001 - reconciliação/limpeza cobre falha
            pass


def complete_contribution(
    store: DocStore,
    blobs: BlobStore,
    keys: HmacKeys,
    uid: Any,
    data: Any,
    *,
    now: datetime | str | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Valida o ZIP na generation fixada, copia para quarentena, transaciona e apaga incoming."""
    uid_s = _require_auth(uid)
    current = now_utc(now)
    contributor_id = keys.uid(uid_s)
    batch_id, token = _validate_receipt_payload(data, _COMPLETE_KEYS)
    token_hmac = token_hash(token)
    now_s = iso(current)

    def rate_tx(tx: Tx) -> None:
        _check_action_limit(tx, keys, contributor_id, "complete", COMPLETE_HOURLY_LIMIT, current)

    store.tx(rate_tx)

    # 1) Estado inicial (idempotência/erros baratos)
    batch = store.get("batches", batch_id)
    if batch is None:
        raise CoreError("not-found", "NOT_FOUND", "batch_not_found", 404)
    if batch.get("delete_token_hash") != token_hmac or batch.get("contributor_id") != contributor_id:
        raise CoreError("already-exists", "DUPLICATE", "token_or_owner", 409)
    state = batch.get("state")
    if state in ("quarantine", "approved"):
        return _receipt(batch, token, idempotent=True)
    if state in ("rejected", "deleted", "withdrawn"):
        raise CoreError("already-exists", "DUPLICATE", f"state_{state}", 409)
    if state != "pending_upload":
        raise CoreError("failed-precondition", "UPLOAD_INCOMPLETE", "state", 412)

    # 2) Objeto incoming na generation lida
    info = blobs.head("incoming", batch_id)
    if info is None:
        raise CoreError("failed-precondition", "UPLOAD_INCOMPLETE", "object_missing", 412)
    generation = str(info.get("generation"))
    size = int(info.get("size", -1))
    if size != batch.get("zip_size") or size > MAX_ZIP_BYTES:
        blobs.delete("incoming", batch_id, generation)
        raise CoreError("failed-precondition", "UPLOAD_INCOMPLETE", "size_mismatch", 412)
    try:
        raw = blobs.download("incoming", batch_id, generation)
    except Exception as exc:  # PreconditionFailed/NotFound
        raise CoreError("failed-precondition", "UPLOAD_INCOMPLETE", "generation_changed", 412) from exc
    if len(raw) != batch.get("zip_size") or sha256_hex(raw) != batch.get("zip_sha256"):
        blobs.delete("incoming", batch_id, generation)
        raise CoreError("failed-precondition", "UPLOAD_INCOMPLETE", "sha_mismatch", 412)

    # 3) Validação estrutural/conteúdo (stdlib)
    try:
        result = validate.validate_zip_bytes(raw)
    except validate.ValidationError as exc:
        return _reject_invalid_content(
            store, blobs, batch_id, contributor_id, token, token_hmac, generation, exc, current, log
        )

    manifest = result["manifest"]
    install_key = keys.install(manifest["install_id"])
    session_key = keys.session(manifest["session_id"])
    try:
        if manifest["batch_id"] != batch_id:
            raise validate.ValidationError("BAD_MANIFEST", "batch_id_mismatch")
        if manifest["consent"]["version"] != batch.get("consent_version"):
            raise validate.ValidationError("CONSENT_VERSION", "consent_version_changed")
        if install_key != batch.get("install_key") or session_key != batch.get("session_key"):
            raise validate.ValidationError("BAD_MANIFEST", "ids_mismatch")
    except validate.ValidationError as exc:
        return _reject_invalid_content(
            store, blobs, batch_id, contributor_id, token, token_hmac, generation, exc, current, log
        )

    sanitized = sanitize_manifest(manifest, install_key, session_key)
    sanitized["device"] = None
    sanitized.pop("device", None)
    # device técnico sanitizado fica nos campos do doc (sem accepted_at/device no manifesto)
    device_model = manifest["device"]["model"]
    android_api = manifest["device"]["android_api"]
    clip_hashes = _clip_hashes_from_manifest(sanitized)

    # 4) Copia exatamente a generation lida para quarantine (destino if_generation_match=0)
    try:
        blobs.copy(
            "incoming",
            "quarantine",
            batch_id,
            generation,
            dest_generation_match=0,
        )
    except Exception:
        # Pode ser corrida com outro complete bem-sucedido ou cópia órfã; reconcilia
        latest = store.get("batches", batch_id)
        if latest is not None and latest.get("state") in ("quarantine", "approved"):
            if latest.get("contributor_id") == contributor_id and latest.get("delete_token_hash") == token_hmac:
                return _receipt(latest, token, idempotent=True)
        raise CoreError("failed-precondition", "UPLOAD_INCOMPLETE", "copy_failed", 412)

    # 5) Transação Firestore: dedupe + estado quarantine
    def final_tx(tx: Tx) -> tuple[str, dict[str, Any] | None]:
        latest = tx.get("batches", batch_id)
        if latest is None:
            return ("gone", None)
        if latest.get("delete_token_hash") != token_hmac or latest.get("contributor_id") != contributor_id:
            return ("mismatch", None)
        if latest.get("state") in ("quarantine", "approved"):
            return ("already", latest)
        if latest.get("state") != "pending_upload":
            return ("state", latest)

        zip_idx = tx.get("zip_hashes", latest["zip_sha256"])
        duplicate = None
        if zip_idx is not None and zip_idx.get("batch_id") != batch_id:
            duplicate = "duplicate_zip"
        if duplicate is None:
            for digest in clip_hashes:
                ch = tx.get("clip_hashes", digest)
                if ch is not None and ch.get("batch_id") != batch_id:
                    duplicate = "duplicate_clip"
                    break
        if duplicate is not None:
            updated = _mark_rejected(
                tx, latest, duplicate, current, index_zip=duplicate == "duplicate_zip", audio_purged=True
            )
            return ("duplicate", updated)

        latest["device_model"] = device_model
        latest["android_api"] = android_api
        updated = _mark_quarantine(tx, latest, current, sanitized)
        return ("ok", updated)

    kind, updated_batch = store.tx(final_tx)
    if kind == "ok" and updated_batch is not None:
        blobs.delete("incoming", batch_id, generation)
        _log(log, "complete_ok", batch_id=batch_id, state="quarantine")
        return _receipt(updated_batch, token, idempotent=False)
    if kind == "already" and updated_batch is not None:
        blobs.delete("incoming", batch_id, generation)
        return _receipt(updated_batch, token, idempotent=True)
    if kind == "duplicate":
        _delete_batch_objects(blobs, batch_id)
        _log(log, "complete_duplicate", batch_id=batch_id, state="rejected", error="DUPLICATE")
        raise CoreError("already-exists", "DUPLICATE", "duplicate", 409)
    if kind == "mismatch":
        _delete_batch_objects(blobs, batch_id)
        raise CoreError("already-exists", "DUPLICATE", "token_or_owner", 409)
    if kind == "gone":
        _delete_batch_objects(blobs, batch_id)
        raise CoreError("not-found", "NOT_FOUND", "batch_not_found", 404)
    # state divergente
    _delete_batch_objects(blobs, batch_id)
    raise CoreError("already-exists", "DUPLICATE", "state_changed", 409)


def _reject_invalid_content(
    store: DocStore,
    blobs: BlobStore,
    batch_id: str,
    contributor_id: str,
    token: str,
    token_hmac: str,
    generation: str,
    exc: validate.ValidationError,
    now: datetime,
    log: Callable[[str], None] | None,
) -> dict[str, Any]:
    keep_audio = not _is_unsafe_zip_error(exc)
    copied = False
    if keep_audio:
        try:
            blobs.copy("incoming", "rejected", batch_id, generation, dest_generation_match=0)
            copied = True
        except Exception:
            # Destino existente (resto de tentativa anterior) ou erro: tenta limpar e copiar 1x
            try:
                blobs.delete("rejected", batch_id)
                blobs.copy("incoming", "rejected", batch_id, generation, dest_generation_match=0)
                copied = True
            except Exception:
                copied = False

    reason = f"{exc.code.lower()}_{exc.reason}"[:64]

    def reject_tx(tx: Tx) -> tuple[str, dict[str, Any] | None]:
        latest = tx.get("batches", batch_id)
        if latest is None:
            return ("gone", None)
        if latest.get("delete_token_hash") != token_hmac or latest.get("contributor_id") != contributor_id:
            return ("mismatch", None)
        if latest.get("state") in ("quarantine", "approved"):
            return ("already", latest)
        if latest.get("state") != "pending_upload":
            return ("state", latest)
        updated = _mark_rejected(tx, latest, reason, now, index_zip=True, audio_purged=not copied)
        return ("rejected", updated)

    kind, batch = store.tx(reject_tx)
    if kind == "rejected":
        if copied:
            blobs.delete("incoming", batch_id, generation)
        else:
            blobs.delete("incoming", batch_id, generation)
        _log(log, "complete_rejected", batch_id=batch_id, state="rejected", error=exc.code, reason=exc.reason)
        raise error_from_validation(exc)
    if kind == "already" and batch is not None:
        _delete_batch_objects(blobs, batch_id)
        return _receipt(batch, token, idempotent=True)
    if kind == "mismatch":
        _delete_batch_objects(blobs, batch_id)
        raise CoreError("already-exists", "DUPLICATE", "token_or_owner", 409)
    if kind == "gone":
        _delete_batch_objects(blobs, batch_id)
        raise CoreError("not-found", "NOT_FOUND", "batch_not_found", 404)
    _delete_batch_objects(blobs, batch_id)
    raise CoreError("already-exists", "DUPLICATE", "state_changed", 409)


# ---------------------------------------------------------------------------
# deleteContribution
# ---------------------------------------------------------------------------
def delete_contribution(
    store: DocStore,
    blobs: BlobStore,
    keys: HmacKeys,
    uid: Any,
    data: Any,
    *,
    now: datetime | str | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Exclusão pelo app: token prova propriedade; apaga áudio e anonimiza antes do snapshot."""
    uid_s = _require_auth(uid)
    current = now_utc(now)
    contributor_id = keys.uid(uid_s)
    batch_id, token = _validate_receipt_payload(data, _DELETE_KEYS)
    given_hash = token_hash(token)

    def rate_tx(tx: Tx) -> None:
        _check_action_limit(tx, keys, contributor_id, "delete", DELETE_HOURLY_LIMIT, current)

    store.tx(rate_tx)

    outcome: dict[str, Any] = {}

    def txn(tx: Tx) -> None:
        batch = tx.get("batches", batch_id)
        if batch is None:
            raise CoreError("not-found", "NOT_FOUND", "batch_not_found", 404)
        if not _hmac_equal(batch.get("delete_token_hash") or "", given_hash):
            raise CoreError("permission-denied", "FORBIDDEN", "token", 403)
        if batch.get("snapshot_id") is not None:
            raise CoreError("failed-precondition", "SNAPSHOTTED", "snapshotted", 409)
        state = batch.get("state")
        if state in ("deleted", "withdrawn"):
            outcome["result"] = {
                "batch_id": batch_id,
                "state": "deleted",
                "deleted_at": batch.get("deleted_at") or batch.get("withdrawn_at") or iso(current),
            }
            return
        clip_hashes = _batch_clip_hashes(batch)
        updated = copy.deepcopy(batch)
        updated.update(
            {
                "state": "deleted",
                "reason": "deleted_by_owner",
                "updated_at": iso(current),
                "deleted_at": iso(current),
                "audio_purged_at": iso(current),
                "owner_hmac": None,
                "contributor_id": None,
                "install_key": None,
                "session_key": None,
                "device_model": None,
                "android_api": None,
                "clip_hashes": clip_hashes,
            }
        )
        updated.pop("manifest_sanitized", None)
        updated.pop("clips", None)
        tx.set("batches", batch_id, updated)
        zip_idx = tx.get("zip_hashes", batch.get("zip_sha256") or "") or {
            "batch_id": batch_id,
            "created_at": iso(current),
        }
        zip_idx["state"] = "deleted"
        zip_idx["deleted_at"] = iso(current)
        zip_idx["updated_at"] = iso(current)
        tx.set("zip_hashes", batch["zip_sha256"], zip_idx)
        for digest in clip_hashes:
            ch = tx.get("clip_hashes", digest) or {"batch_id": batch_id, "created_at": iso(current)}
            ch["state"] = "deleted"
            ch["deleted_at"] = iso(current)
            ch["updated_at"] = iso(current)
            tx.set("clip_hashes", digest, ch)
        if state in ACTIVE_STATES:
            _bump_counter(tx, delta_active=-1)
        if state == "pending_upload":
            _update_uid_limits(tx, batch["contributor_id"], current, delta_pending=-1)
        outcome["result"] = {"batch_id": batch_id, "state": "deleted", "deleted_at": iso(current)}

    store.tx(txn)
    _delete_batch_objects(blobs, batch_id)
    _log(log, "delete_ok", batch_id=batch_id, state="deleted")
    return outcome["result"]


# ---------------------------------------------------------------------------
# Retenção + reconciliação + auto-fim + Auth/HMAC em fim+90d
# ---------------------------------------------------------------------------
def effective_pilot_end(config: dict[str, Any]) -> tuple[datetime | None, datetime | None, bool]:
    """Retorna (fim_efetivo, fim_planejado, auto_fim).

    Teto absoluto: se `pilot_started_at` existe, o fim efetivo nunca passa de
    `pilot_started_at + 90 dias` (auto-fim), mesmo que `pilot_ended_at` seja maior.
    """
    started = parse_optional_datetime(config.get("pilot_started_at"))
    ended = parse_optional_datetime(config.get("pilot_ended_at"))
    planned = parse_optional_datetime(config.get("pilot_planned_end_at"))
    cap = (started + PILOT_MAX_DURATION) if started is not None else None
    if ended is not None:
        if cap is not None and ended > cap:
            return cap, planned, True
        return ended, planned, False
    if cap is not None:
        return cap, planned, True
    return None, planned, False


def apply_config_update(
    existing: dict[str, Any],
    *,
    enabled: bool | None = None,
    started_at: str | None = None,
    planned_end_at: str | None = None,
    ended_at: str | None = None,
    global_cap: int | None = None,
    invite_required: bool | None = None,
) -> dict[str, Any]:
    """Aplica ajustes de config/pilot respeitando o teto absoluto do piloto.

    - `pilot_started_at` é imutável depois de definido (não pode ser alterado).
    - `pilot_ended_at` não pode passar de `pilot_started_at + 90 dias`.
    - `ended_at == ""` limpa `pilot_ended_at` (volta ao auto-fim).
    """
    cfg = copy.deepcopy(existing)
    existing_start_raw = cfg.get("pilot_started_at")
    existing_start = parse_optional_datetime(existing_start_raw)
    if started_at is not None:
        new_start = parse_datetime(started_at)
        if existing_start is not None:
            if new_start != existing_start:
                raise CoreError("invalid-argument", "BAD_REQUEST", "pilot_started_immutable", 400)
        elif existing_start_raw not in (None, ""):
            raise CoreError("invalid-argument", "BAD_REQUEST", "pilot_started_invalid", 400)
        else:
            cfg["pilot_started_at"] = iso(new_start)
    start_dt = parse_optional_datetime(cfg.get("pilot_started_at"))
    cap = (start_dt + PILOT_MAX_DURATION) if start_dt is not None else None

    if planned_end_at is not None:
        planned = parse_datetime(planned_end_at)
        cfg["pilot_planned_end_at"] = iso(planned)
    if ended_at is not None:
        if ended_at == "":
            cfg["pilot_ended_at"] = None
        else:
            ended = parse_datetime(ended_at)
            if cap is not None and ended > cap:
                raise CoreError("invalid-argument", "BAD_REQUEST", "pilot_ended_exceeds_cap", 400)
            cfg["pilot_ended_at"] = iso(ended)
    if enabled is not None:
        cfg["enabled"] = bool(enabled)
    if global_cap is not None:
        if type(global_cap) is not int or global_cap < 1:
            raise CoreError("invalid-argument", "BAD_REQUEST", "global_cap", 400)
        cfg["global_cap"] = global_cap
    if invite_required is not None:
        cfg["invite_required"] = bool(invite_required)
    return cfg


def _object_batch_id(obj_name: str) -> str | None:
    base = obj_name.rsplit("/", 1)[-1]
    if "/" not in obj_name:
        return None
    if base.endswith(".zip"):
        base = base[:-4]
    return base


def run_retention(
    store: DocStore,
    blobs: BlobStore,
    auth: AuthAdmin,
    secrets: SecretsAdmin,
    *,
    now: datetime | str | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Executa todas as fases de retenção/reconciliação; idempotente; sem dados privados no retorno."""
    current = now_utc(now)
    summary: dict[str, Any] = {
        "incoming_removed": 0,
        "pending_expired": 0,
        "rejected_removed": 0,
        "rejected_anonymized": 0,
        "quarantine_rejected": 0,
        "quarantine_audio_removed": 0,
        "post_pilot_purged": False,
        "post_pilot_cutoff": None,
        "effective_pilot_end": None,
        "auto_pilot_end": False,
        "approved_audio_removed": 0,
        "audio_objects_removed": 0,
        "metadata_anonymized": 0,
        "auth_users_deleted": 0,
        "uid_secret_versions_destroyed": 0,
        "metadata_expired": False,
        "metadata_cutoff": None,
        "snapshots_removed": 0,
        "snapshot_docs_removed": 0,
        "batches_removed": 0,
        "hashes_removed": 0,
        "reconciled_objects_removed": 0,
        "reconcile_skipped_recent": 0,
        "missing_objects": 0,
        "active_count_reconciled": 0,
        "pilot_disabled": False,
    }
    config = get_pilot_config(store)
    end, _planned, auto_end = effective_pilot_end(config)
    summary["auto_pilot_end"] = auto_end
    if end is not None:
        summary["effective_pilot_end"] = iso(end)

    pending_cutoff = current - INCOMING_MAX_AGE
    rejected_cutoff = current - REJECTED_RETENTION
    quarantine_cutoff = current - QUARANTINE_RETENTION
    post_pilot_cutoff = (end + POST_PILOT_AUDIO_RETENTION) if end is not None else None
    metadata_cutoff = _add_years(end, POST_PILOT_METADATA_YEARS) if end is not None else None
    summary["post_pilot_cutoff"] = iso(post_pilot_cutoff) if post_pilot_cutoff else None
    summary["metadata_cutoff"] = iso(metadata_cutoff) if metadata_cutoff else None

    post_purge_due = post_pilot_cutoff is not None and current >= post_pilot_cutoff
    metadata_due = metadata_cutoff is not None and current >= metadata_cutoff

    # 1) pending_upload > 24h (lote + objeto)
    for batch_id, batch in list(store.list("batches").items()):
        if batch.get("state") != "pending_upload":
            continue
        created = parse_optional_datetime(batch.get("created_at")) or parse_optional_datetime(
            batch.get("updated_at")
        )
        if created is None or created > pending_cutoff:
            continue

        def expire_tx(tx: Tx, bid: str = batch_id) -> None:
            b = tx.get("batches", bid)
            if b is None or b.get("state") != "pending_upload":
                return
            created_at = parse_optional_datetime(b.get("created_at"))
            if created_at is not None and created_at > pending_cutoff:
                return
            tx.delete("batches", bid)
            zh = tx.get("zip_hashes", b.get("zip_sha256") or "")
            if zh is not None and zh.get("batch_id") == bid:
                tx.delete("zip_hashes", b["zip_sha256"])
            if b.get("contributor_id"):
                _update_uid_limits(tx, b["contributor_id"], current, delta_pending=-1)
            if b.get("state") in ACTIVE_STATES:
                _bump_counter(tx, delta_active=-1)

        store.tx(expire_tx)
        blobs.delete("incoming", batch_id)
        summary["pending_expired"] += 1

    # 2) quarantine > 30d -> rejected (quarantine_expired), sem áudio
    for batch_id, batch in list(store.list("batches").items()):
        if batch.get("state") != "quarantine":
            continue
        expires = parse_optional_datetime(batch.get("quarantine_expires_at"))
        received = parse_optional_datetime(batch.get("received_at")) or parse_optional_datetime(
            batch.get("updated_at")
        )
        stamp = expires or (received + QUARANTINE_RETENTION if received else None)
        if stamp is None or stamp > current:
            continue

        def quarantine_tx(tx: Tx, bid: str = batch_id) -> None:
            b = tx.get("batches", bid)
            if b is None or b.get("state") != "quarantine":
                return
            _mark_rejected(tx, b, "quarantine_expired", current, index_zip=True, audio_purged=True)
            b2 = tx.get("batches", bid)
            if b2 is not None:
                b2["quarantine_expired_at"] = iso(current)
                tx.set("batches", bid, b2)
                for digest in _batch_clip_hashes(b):
                    ch = tx.get("clip_hashes", digest) or {
                        "batch_id": bid,
                        "created_at": iso(current),
                    }
                    ch["state"] = "rejected"
                    ch["updated_at"] = iso(current)
                    tx.set("clip_hashes", digest, ch)

        store.tx(quarantine_tx)
        blobs.delete("quarantine", batch_id)
        summary["quarantine_rejected"] += 1
        summary["quarantine_audio_removed"] += 1

    # 3) rejected > 7d -> remove áudio, indexa SHAs (se vier do ZIP), anonimiza e remove clips/manifesto
    for batch_id, batch in list(store.list("batches").items()):
        if batch.get("state") != "rejected":
            continue
        stamp = (
            parse_optional_datetime(batch.get("rejected_at"))
            or parse_optional_datetime(batch.get("updated_at"))
            or parse_optional_datetime(batch.get("received_at"))
        )
        if stamp is None or stamp > rejected_cutoff:
            continue
        extra_hashes: list[str] = []
        # Se ainda houver ZIP em rejected/, aproveita para indexar SHAs antes de apagar
        try:
            info = blobs.head("rejected", batch_id)
            if info is not None and int(info.get("size", -1)) <= MAX_ZIP_BYTES:
                try:
                    raw = blobs.download("rejected", batch_id, str(info.get("generation")))
                    manifest = validate.read_manifest_from_zip(raw)
                    extra_hashes = _clip_hashes_from_manifest(manifest)
                except Exception:
                    extra_hashes = []
        except Exception:
            extra_hashes = []

        def rejected_tx(tx: Tx, bid: str = batch_id, extras: list[str] = extra_hashes) -> None:
            b = tx.get("batches", bid)
            if b is None or b.get("state") != "rejected":
                return
            stamp_b = (
                parse_optional_datetime(b.get("rejected_at"))
                or parse_optional_datetime(b.get("updated_at"))
                or parse_optional_datetime(b.get("received_at"))
            )
            if stamp_b is not None and stamp_b > rejected_cutoff:
                return
            hashes = list(dict.fromkeys(_batch_clip_hashes(b) + extras))
            # preserva o carimbo antigo para que falha de deleção do objeto seja reprocessada
            b["rejected_at"] = b.get("rejected_at") or b.get("updated_at") or iso(current)
            b["updated_at"] = iso(current)
            b["audio_purged_at"] = iso(current)
            b["reason"] = b.get("reason") or "rejected"
            b["owner_hmac"] = None
            b["contributor_id"] = None
            b["install_key"] = None
            b["session_key"] = None
            b["device_model"] = None
            b["android_api"] = None
            b["clip_hashes"] = hashes
            b.pop("manifest_sanitized", None)
            b.pop("clips", None)
            tx.set("batches", bid, b)
            for digest in hashes:
                ch = tx.get("clip_hashes", digest) or {
                    "batch_id": bid,
                    "created_at": iso(current),
                }
                if ch.get("batch_id") == bid:
                    ch["state"] = "rejected"
                    ch["updated_at"] = iso(current)
                    tx.set("clip_hashes", digest, ch)

        store.tx(rejected_tx)
        blobs.delete("rejected", batch_id)
        summary["rejected_removed"] += 1
        summary["rejected_anonymized"] += 1

    # 4) Pós-fim + 90d: apaga TODO áudio, anonimiza lotes (mantém manifesto sanitizado),
    #    apaga usuários anônimos do Auth e destrói versões do segredo HMAC uid:.
    if post_purge_due:
        for prefix in PREFIXES:
            for obj in blobs.list(prefix):
                batch_id = obj.get("batch_id") or _object_batch_id(obj.get("name", ""))
                if not batch_id:
                    continue
                if blobs.delete(prefix, batch_id, obj.get("generation")):
                    summary["audio_objects_removed"] += 1

        all_batches = store.list("batches")
        for batch_id, batch in all_batches.items():
            def purge_tx(tx: Tx, bid: str = batch_id) -> None:
                b = tx.get("batches", bid)
                if b is None:
                    return
                state = b.get("state")
                if state == "quarantine":
                    b["state"] = "rejected"
                    b["reason"] = "quarantine_expired"
                    b["rejected_at"] = b.get("rejected_at") or iso(current)
                if state == "pending_upload":
                    b["state"] = "rejected"
                    b["reason"] = "incoming_expired"
                    b["rejected_at"] = b.get("rejected_at") or iso(current)
                manifest = b.get("manifest_sanitized")
                if isinstance(manifest, dict):
                    b["manifest_sanitized"] = _strip_manifest_keys(manifest)
                b["updated_at"] = iso(current)
                b["audio_purged_at"] = iso(current)
                b["owner_hmac"] = None
                b["contributor_id"] = None
                b["install_key"] = None
                b["session_key"] = None
                b["device_model"] = None
                b["android_api"] = None
                b["clip_hashes"] = _batch_clip_hashes(b)
                tx.set("batches", bid, b)

            store.tx(purge_tx)
        summary["metadata_anonymized"] = len(all_batches)
        # remove qualquer objeto residual (inclusive criado durante a varredura)
        for prefix in PREFIXES:
            for obj in blobs.list(prefix):
                batch_id = obj.get("batch_id") or _object_batch_id(obj.get("name", ""))
                if batch_id and blobs.delete(prefix, batch_id):
                    summary["audio_objects_removed"] += 1
        summary["approved_audio_removed"] = summary["audio_objects_removed"]
        summary["auth_users_deleted"] = auth.delete_all_users()
        summary["uid_secret_versions_destroyed"] = secrets.destroy_uid_secret()
        _persist_pilot_config(
            store, enabled=False, post_pilot_purged_at=iso(current)
        )
        summary["post_pilot_purged"] = True
        summary["pilot_disabled"] = True
        _log(log, "retention_post_pilot", action="purge90")

    # 5) Pós-fim + 2 anos: remove manifestos sanitizados, snapshots, tombstones, hashes, metadados
    if metadata_due:
        # snapshots + subcoleções (index/splits/meta)
        snapshots = store.list("snapshots")
        for snap_id in snapshots:
            for sub in ("index", "splits", "meta"):
                sub_path = f"snapshots/{snap_id}/{sub}"
                for doc_id in list(store.list(sub_path).keys()):
                    store.delete(sub_path, doc_id)
            store.delete("snapshots", snap_id)
            summary["snapshots_removed"] += 1
        # batches (não-deleted e tombstones/withdrawn) + zip/clip hashes + withdrawals + audit
        for path in ("batches", "zip_hashes", "clip_hashes", "withdrawals", "uid_limits", "rate_limits"):
            entries = store.list(path)
            for doc_id in list(entries.keys()):
                store.delete(path, doc_id)
                if path == "batches":
                    summary["batches_removed"] += 1
                elif path in ("zip_hashes", "clip_hashes"):
                    summary["hashes_removed"] += 1
        audit_entries = store.list("audit_log")
        for doc_id in list(audit_entries.keys()):
            store.delete("audit_log", doc_id)
        # snapshots list may include nested? apenas docs snapshot
        summary["snapshot_docs_removed"] = len(snapshots)
        _persist_pilot_config(store, metadata_expired_at=iso(current))
        summary["metadata_expired"] = True
        _log(log, "retention_metadata", action="expire2y")

    # 6) Reconciliação objetos órfãos/divergentes (cobre crash, URL tardia após complete)
    batches = store.list("batches")
    expected = {
        "pending_upload": "incoming",
        "quarantine": "quarantine",
        "approved": "approved",
        "rejected": "rejected",
    }
    for prefix in PREFIXES:
        for obj in blobs.list(prefix):
            batch_id = obj.get("batch_id") or _object_batch_id(obj.get("name", ""))
            if not batch_id:
                continue
            batch = batches.get(batch_id)
            want = expected.get((batch or {}).get("state", ""))
            if want != prefix:
                # Só remove órfão com idade mínima (>1h pelo updated do GCS): evita
                # apagar objeto recém-copiado entre copy e transação do complete/moderate.
                updated = parse_optional_datetime(obj.get("updated"))
                if updated is None or updated > current - ORPHAN_MIN_AGE:
                    summary["reconcile_skipped_recent"] += 1
                    continue
                if blobs.delete(prefix, batch_id, obj.get("generation")):
                    summary["reconciled_objects_removed"] += 1
                    _log(log, "reconcile_delete", batch_id=batch_id, action=prefix)
    # objetos esperados ausentes: só conta anomalia (sem conteúdo) para investigação
    present = {(prefix, obj.get("batch_id")) for prefix in PREFIXES for obj in blobs.list(prefix)}
    missing = 0
    for bid, batch in batches.items():
        want = expected.get(batch.get("state", ""))
        if want is not None and (want, bid) not in present:
            missing += 1
    summary["missing_objects"] = missing
    if missing:
        _log(log, "reconcile_missing", count=missing)
    # 7) contadores reconciliados (dataset pequeno)
    active = 0
    pending_by_uid: dict[str, int] = {}
    for batch in batches.values():
        state = batch.get("state")
        if state in ACTIVE_STATES:
            active += 1
        if state == "pending_upload" and batch.get("contributor_id"):
            cid = batch["contributor_id"]
            pending_by_uid[cid] = pending_by_uid.get(cid, 0) + 1
    counters = store.get("config", "counters") or {}
    if int(counters.get("active_count", 0)) != active:
        counters["active_count"] = active
        counters["reconciled_at"] = iso(current)
        store.set("config", "counters", counters)
        summary["active_count_reconciled"] = active
    for cid, data in (store.list("uid_limits") or {}).items():
        want_pending = pending_by_uid.get(cid, 0)
        if int(data.get("pending_count", 0)) != want_pending:
            data["pending_count"] = want_pending
            data["updated_at"] = iso(current)
            store.set("uid_limits", cid, data)
    # rate limits expirados
    for doc_id, data in (store.list("rate_limits") or {}).items():
        exp = parse_optional_datetime(data.get("updated_at"))
        if exp is not None and exp + RATE_LIMIT_TTL <= current:
            store.delete("rate_limits", doc_id)

    return summary


# ---------------------------------------------------------------------------
# Snapshot / export / withdraw (usados por admin.py; testáveis com fakes)
# ---------------------------------------------------------------------------
class SnapshotError(Exception):
    def __init__(self, code: str, detail: str | None = None):
        super().__init__(code if detail is None else f"{code}: {detail}")
        self.code = code


def validate_snapshot_version(version: str) -> str:
    if not isinstance(version, str) or _VERSION_RE.fullmatch(version) is None:
        raise SnapshotError("invalid_version")
    return version


def compute_splits(contributor_ids: set[str]) -> tuple[dict[str, str], dict[str, list[str]], int]:
    ordered = sorted(contributor_ids)
    n = len(ordered)
    if n < 3:
        raise SnapshotError("not_enough_contributors")
    heldout_n = min(n - 1, max(2, (n + 4) // 5))
    heldout = ordered[:heldout_n]
    train = ordered[heldout_n:]
    if len(train) < 1 or len(heldout) < 2:
        raise SnapshotError("not_enough_contributors")
    partitions: dict[str, list[str]] = {"train": train, "val": [], "test": []}
    for index, cid in enumerate(heldout):
        partitions["val" if index % 2 == 0 else "test"].append(cid)
    if not partitions["val"] or not partitions["test"]:
        raise SnapshotError("bad_splits")
    split_of: dict[str, str] = {}
    for split, cids in partitions.items():
        for cid in cids:
            split_of[cid] = split
    return split_of, partitions, heldout_n


def create_snapshot(
    store: DocStore,
    blobs: BlobStore,
    *,
    version: str | None = None,
    now: datetime | str | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Congela lotes approved sem snapshot em snapshots/{id} + index sanitizado + splits."""
    current = now_utc(now)
    created_at = iso(current)
    if version is None:
        version = f"snapshot-v1-{current.strftime('%Y%m%d')}"
    validate_snapshot_version(version)
    if store.get("snapshots", version) is not None:
        raise SnapshotError("already_exists", version)

    candidate_ids = sorted(store.list("batches").keys())

    def txn(tx: Tx) -> dict[str, Any]:
        if tx.get("snapshots", version) is not None:
            raise SnapshotError("already_exists", version)
        rows: list[tuple[str, dict[str, Any]]] = []
        for bid in candidate_ids:
            b = tx.get("batches", bid)
            if b is not None and b.get("state") == "approved" and b.get("snapshot_id") is None:
                rows.append((bid, b))
        if not rows:
            raise SnapshotError("no_approved_batches")
        contribs = {b.get("contributor_id") for _, b in rows if b.get("contributor_id")}
        if len(contribs) < 3:
            raise SnapshotError("not_enough_contributors")
        split_of, partitions, heldout_n = compute_splits({str(c) for c in contribs})
        index_records: list[dict[str, Any]] = []
        summary = {
            "train": {"contributors": set(), "batches": [], "session_keys": set(), "clips": 0, "duration_ms": 0},
            "val": {"contributors": set(), "batches": [], "session_keys": set(), "clips": 0, "duration_ms": 0},
            "test": {"contributors": set(), "batches": [], "session_keys": set(), "clips": 0, "duration_ms": 0},
        }
        for bid, b in rows:
            cid = str(b.get("contributor_id"))
            split = split_of[cid]
            manifest = b.get("manifest_sanitized") or {}
            clips = manifest.get("clips") or []
            ambient = manifest.get("ambient")
            all_clips = list(clips) + ([ambient] if isinstance(ambient, dict) else [])
            record = {
                "batch_id": bid,
                "contributor_id": cid,
                "split": split,
                "session_key": b.get("session_key"),
                "received_at": b.get("received_at"),
                "zip": {
                    "file": f"batches/{bid}.zip",
                    "sha256": b.get("zip_sha256"),
                    "size": b.get("zip_size"),
                },
                "consent": {
                    "version": b.get("consent_version"),
                    "license": b.get("consent_license"),
                },
                "app": manifest.get("app"),
                "wake_model": manifest.get("wake_model"),
                "capture": manifest.get("capture"),
                "clips": clips,
                "ambient": ambient,
            }
            index_records.append(record)
            part = summary[split]
            part["contributors"].add(cid)
            part["batches"].append(bid)
            if b.get("session_key"):
                part["session_keys"].add(b["session_key"])
            part["clips"] += len(all_clips)
            part["duration_ms"] += sum(int(c.get("duration_ms", 0)) for c in all_clips if isinstance(c, dict))
        index_doc = {
            "schema_version": 1,
            "snapshot_id": version,
            "created_at": created_at,
            "batches": index_records,
        }
        index_bytes = (json.dumps(index_doc, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode()
        index_sha = sha256_hex(index_bytes)
        splits_doc = {
            "schema_version": 1,
            "snapshot_id": version,
            "created_at": created_at,
            "policy": {
                "unit": "contributor+device+session",
                "group_by": "contributor_id (HMAC-SHA256 do UID anônimo); session_key = HMAC-SHA256(session_id)",
                "heldout_partitions": ["val", "test"],
                "min_heldout_contributors": 2,
                "whole_contributors": True,
            },
            "heldout_partitions": ["val", "test"],
            "heldout_contributors": heldout_n,
            "contributor_splits": [
                {"contributor_id": cid, "split": split} for cid, split in sorted(split_of.items())
            ],
            "partitions": {
                split: {
                    "contributors": sorted(partitions[split]),
                    "batches": sorted(summary[split]["batches"]),
                    "session_keys": sorted(summary[split]["session_keys"]),
                    "clips": summary[split]["clips"],
                    "duration_ms": summary[split]["duration_ms"],
                }
                for split in ("train", "val", "test")
            },
        }
        splits_bytes = (json.dumps(splits_doc, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode()
        splits_sha = sha256_hex(splits_bytes)
        clip_count = sum(len(r["clips"]) + (1 if isinstance(r["ambient"], dict) else 0) for r in index_records)
        duration_ms = sum(
            sum(int(c.get("duration_ms", 0)) for c in r["clips"])
            + (int(r["ambient"].get("duration_ms", 0)) if isinstance(r["ambient"], dict) else 0)
            for r in index_records
        )
        counts = {
            "batches": len(index_records),
            "clips": clip_count,
            "contributors": len(contribs),
            "heldout_contributors": heldout_n,
            "train_contributors": len(partitions["train"]),
            "duration_ms": duration_ms,
        }
        snapshot_doc = {
            "schema_version": 1,
            "snapshot_id": version,
            "created_at": created_at,
            "immutable": True,
            "counts": counts,
            "heldout_partitions": ["val", "test"],
            "index_sha256": index_sha,
            "splits_sha256": splits_sha,
            "index_json": index_doc,
            "splits_json": splits_doc,
        }
        tx.set("snapshots", version, snapshot_doc)
        for record in index_records:
            tx.set(f"snapshots/{version}/index", record["batch_id"], record)
        tx.set(f"snapshots/{version}/splits", "splits", splits_doc)
        tx.set(f"snapshots/{version}/meta", "snapshot", snapshot_doc)
        for bid, b in rows:
            b2 = copy.deepcopy(b)
            b2["snapshot_id"] = version
            b2["updated_at"] = created_at
            tx.set("batches", bid, b2)
        return {
            "snapshot_id": version,
            "counts": counts,
            "heldout_contributors": heldout_n,
            "splits": {
                split: {
                    "contributors": len(partitions[split]),
                    "batches": len(summary[split]["batches"]),
                    "clips": summary[split]["clips"],
                }
                for split in ("train", "val", "test")
            },
            "index_sha256": index_sha,
            "splits_sha256": splits_sha,
        }

    result = store.tx(txn)
    _log(log, "snapshot_created", action="snapshot", count=result["counts"]["batches"])
    return result


def export_snapshot(
    store: DocStore,
    blobs: BlobStore,
    snapshot_id: str,
    out_dir: Any,
    *,
    now: datetime | str | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Exporta snapshot sanitizado para out_dir (fora do repo).

    `now >= effective_end + 90d`: omite os ZIPs de áudio (já expirados pela política),
    exportando só metadados/índices sanitizados (`manifestos`/`index`/`splits`/`SHA256SUMS`).
    """
    import os
    from pathlib import Path

    current = now_utc(now)
    repo_root = Path(__file__).resolve().parents[2]
    out = Path(out_dir).expanduser().resolve()
    if out == repo_root or repo_root in out.parents:
        raise SnapshotError("out_inside_repo")
    validate_snapshot_version(snapshot_id)
    snap = store.get("snapshots", snapshot_id)
    if snap is None:
        raise SnapshotError("snapshot_not_found")
    index = snap.get("index_json")
    splits = snap.get("splits_json")
    if not isinstance(index, dict) or not isinstance(splits, dict):
        raise SnapshotError("invalid_snapshot_index")
    index_bytes = (json.dumps(index, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode()
    splits_bytes = (json.dumps(splits, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode()
    if sha256_hex(index_bytes) != snap.get("index_sha256"):
        raise SnapshotError("index_sha_mismatch")
    if sha256_hex(splits_bytes) != snap.get("splits_sha256"):
        raise SnapshotError("splits_sha_mismatch")

    cfg = get_pilot_config(store)
    effective_end, _planned, _auto = effective_pilot_end(cfg)
    audio_deadline = (effective_end + POST_PILOT_AUDIO_RETENTION) if effective_end is not None else None
    metadata_deadline = _add_years(effective_end, POST_PILOT_METADATA_YEARS) if effective_end is not None else None
    audio_omitted = audio_deadline is not None and current >= audio_deadline

    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(out, 0o700)
    except OSError:
        pass
    batches_dir = out / "batches"
    manifests_dir = out / "manifests"
    batches_dir.mkdir(mode=0o700, exist_ok=True)
    manifests_dir.mkdir(mode=0o700, exist_ok=True)
    sums: dict[str, str] = {}

    def write_private(path: "Path", data: bytes) -> None:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())

    for record in index.get("batches", []):
        bid = record["batch_id"]
        zip_info = record.get("zip") or {}
        want_sha = zip_info.get("sha256")
        batch_doc = store.get("batches", bid)
        if batch_doc is not None and batch_doc.get("state") in ("withdrawn", "deleted"):
            # retirada/exclusão não exporta áudio; registra ausência no índice local
            continue
        if not audio_omitted:
            raw = blobs.download("approved", bid)
            if sha256_hex(raw) != want_sha:
                raise SnapshotError("zip_sha_mismatch", bid)
            rel = f"batches/{bid}.zip"
            write_private(out / rel, raw)
            sums[rel] = want_sha
        sanitized = record
        manifest_bytes = (
            json.dumps(sanitized, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
        ).encode("utf-8")
        rel_m = f"manifests/{bid}.json"
        write_private(out / rel_m, manifest_bytes)
        sums[rel_m] = sha256_hex(manifest_bytes)

    write_private(out / "index.json", index_bytes)
    sums["index.json"] = sha256_hex(index_bytes)
    write_private(out / "splits.json", splits_bytes)
    sums["splits.json"] = sha256_hex(splits_bytes)
    sums_bytes = "".join(f"{sums[name]}  {name}\n" for name in sorted(sums)).encode("ascii")
    write_private(out / "SHA256SUMS", sums_bytes)
    result: dict[str, Any] = {
        "snapshot_id": snapshot_id,
        "out_dir": str(out),
        "files": len(sums),
        "audio_omitted": audio_omitted,
        "effective_end": iso(effective_end) if effective_end else None,
        "audio_deadline": iso(audio_deadline) if audio_deadline else None,
        "metadata_deadline": iso(metadata_deadline) if metadata_deadline else None,
    }
    _log(log, "snapshot_exported", action="export", count=len(sums))
    return result


def withdraw_batch(
    store: DocStore,
    blobs: BlobStore,
    batch_id: str,
    *,
    reason: str = "owner_request",
    request_id: str | None = None,
    export_dir: Any = None,
    now: datetime | str | None = None,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Canal manual LGPD pós-snapshot: apaga áudio, anonimiza, marca withdrawn e registra retirada."""
    current = now_utc(now)
    if not isinstance(reason, str) or _SLUG.fullmatch(reason) is None:
        raise CoreError("invalid-argument", "BAD_REQUEST", "reason", 400)
    if not isinstance(batch_id, str) or _UUID4.fullmatch(batch_id) is None:
        raise CoreError("invalid-argument", "BAD_REQUEST", "batch_id", 400)
    outcome: dict[str, Any] = {}

    def txn(tx: Tx) -> None:
        batch = tx.get("batches", batch_id)
        if batch is None:
            raise CoreError("not-found", "NOT_FOUND", "batch_not_found", 404)
        state = batch.get("state")
        if state in ("withdrawn", "deleted"):
            outcome["result"] = {
                "batch_id": batch_id,
                "state": "withdrawn",
                "withdrawn_at": batch.get("withdrawn_at") or batch.get("deleted_at") or iso(current),
                "already": True,
            }
            return
        clip_hashes = _batch_clip_hashes(batch)
        updated = copy.deepcopy(batch)
        updated.update(
            {
                "state": "withdrawn",
                "reason": f"withdrawn_{reason}"[:64],
                "updated_at": iso(current),
                "withdrawn_at": iso(current),
                "audio_purged_at": iso(current),
                "owner_hmac": None,
                "contributor_id": None,
                "install_key": None,
                "session_key": None,
                "device_model": None,
                "android_api": None,
                "clip_hashes": clip_hashes,
            }
        )
        updated.pop("manifest_sanitized", None)
        updated.pop("clips", None)
        tx.set("batches", batch_id, updated)
        for digest in clip_hashes:
            ch = tx.get("clip_hashes", digest) or {"batch_id": batch_id, "created_at": iso(current)}
            ch["state"] = "withdrawn"
            ch["updated_at"] = iso(current)
            tx.set("clip_hashes", digest, ch)
        if state in ACTIVE_STATES:
            _bump_counter(tx, delta_active=-1)
        if state == "pending_upload":
            _update_uid_limits(tx, batch["contributor_id"], current, delta_pending=-1)
        withdrawal = {
            "batch_id": batch_id,
            "reason": reason,
            "request_id": request_id or "",
            "withdrawn_at": iso(current),
            "snapshot_id": batch.get("snapshot_id"),
        }
        tx.set("withdrawals", batch_id, withdrawal)
        audit_id = f"withdraw_{batch_id}_{current.strftime('%Y%m%dT%H%M%SZ')}"
        tx.set("audit_log", audit_id, {**withdrawal, "action": "withdraw", "actor": "admin"})
        outcome["result"] = {
            "batch_id": batch_id,
            "state": "withdrawn",
            "withdrawn_at": iso(current),
            "already": False,
            "had_snapshot": batch.get("snapshot_id") is not None,
        }

    store.tx(txn)
    _delete_batch_objects(blobs, batch_id)
    removed_local = 0
    if export_dir:
        from pathlib import Path

        exp = Path(export_dir).expanduser().resolve()
        repo_root = Path(__file__).resolve().parents[2]
        if exp == repo_root or repo_root in exp.parents:
            raise CoreError("invalid-argument", "BAD_REQUEST", "export_dir_inside_repo", 400)
        for candidate in (
            exp / "batches" / f"{batch_id}.zip",
            exp / "manifests" / f"{batch_id}.json",
        ):
            if candidate.is_file():
                try:
                    candidate.unlink()
                    removed_local += 1
                except OSError:
                    pass
        sums_path = exp / "SHA256SUMS"
        if sums_path.is_file():
            try:
                lines = [
                    line
                    for line in sums_path.read_text(encoding="ascii").splitlines()
                    if batch_id not in line
                ]
                sums_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="ascii")
            except OSError:
                pass
    outcome["result"]["local_files_removed"] = removed_local
    _log(log, "withdraw_ok", batch_id=batch_id, state="withdrawn")
    return outcome["result"]


_AUDIO_SUFFIXES = (".zip", ".wav")


def local_retention_deadlines(
    *,
    pilot_started_at: datetime | str | None = None,
    pilot_ended_at: datetime | str | None = None,
) -> tuple[datetime | None, datetime | None, datetime | None]:
    """Retorna (fim_efetivo, prazo_audio, prazo_metadados) com o mesmo cálculo do cleanup."""
    end, _planned, _auto = effective_pilot_end(
        {"pilot_started_at": pilot_started_at, "pilot_ended_at": pilot_ended_at}
    )
    if end is None:
        return None, None, None
    return end, end + POST_PILOT_AUDIO_RETENTION, _add_years(end, POST_PILOT_METADATA_YEARS)


def prune_local(
    out_dir: Any,
    *,
    now: datetime | str | None = None,
    all_files: bool = False,
    pilot_started_at: datetime | str | None = None,
    pilot_ended_at: datetime | str | None = None,
) -> dict[str, Any]:
    """Remove áudio/metadados locais de export/backup conforme o fim efetivo do piloto.

    Mesmo cálculo de `effective_end` do cleanup (`pilot_ended_at` ou
    `pilot_started_at + 90d`, limitado a `pilot_started_at + 90d`):
      - `now >= fim_efetivo + 90d`: remove áudio local (`.zip`/`.wav`, inclusive
        `batches/*.zip`), preservando metadados/índices sanitizados;
      - `now >= fim_efetivo + 2 anos`: remove metadados/índices sanitizados restantes.
    `all_files` (CLI `--all`) nunca apaga antes dos prazos: é apenas um alias explícito
    para incluir metadados quando o prazo de 2 anos já chegou (não existe force).
    """
    from pathlib import Path

    current = now_utc(now)
    root = Path(out_dir).expanduser().resolve()
    repo_root = Path(__file__).resolve().parents[2]
    if root == repo_root or repo_root in root.parents:
        raise SnapshotError("out_inside_repo")
    if not root.is_dir():
        raise SnapshotError("out_not_found")
    end, audio_deadline, metadata_deadline = local_retention_deadlines(
        pilot_started_at=pilot_started_at, pilot_ended_at=pilot_ended_at
    )
    if end is None or audio_deadline is None or metadata_deadline is None:
        raise SnapshotError("pilot_dates_missing")
    audio_due = current >= audio_deadline
    metadata_due = current >= metadata_deadline

    removed_audio = 0
    removed_metadata = 0
    kept = 0
    audio_deferred = 0
    metadata_deferred = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        is_audio = path.suffix.lower() in _AUDIO_SUFFIXES
        if is_audio:
            if not audio_due:
                audio_deferred += 1
                continue
            target = True
        else:
            if not metadata_due:
                metadata_deferred += 1
                continue
            # default e --all removem metadados somente após fim+2 anos
            target = True
        if target:
            try:
                path.unlink()
                if is_audio:
                    removed_audio += 1
                else:
                    removed_metadata += 1
            except OSError:
                kept += 1
    if metadata_due:
        # remove diretórios vazios (batches/manifests) sem tocar no diretório raiz
        for directory in sorted((p for p in root.rglob("*") if p.is_dir()), reverse=True):
            try:
                directory.rmdir()
            except OSError:
                pass
    return {
        "out_dir": str(root),
        "effective_end": iso(end),
        "audio_deadline": iso(audio_deadline),
        "metadata_deadline": iso(metadata_deadline),
        "audio_due": audio_due,
        "metadata_due": metadata_due,
        "removed": removed_audio + removed_metadata,
        "removed_audio": removed_audio,
        "removed_metadata": removed_metadata,
        "kept": kept,
        "audio_deferred": audio_deferred,
        "metadata_deferred": metadata_deferred,
        "all_files": bool(all_files),
    }


# ---------------------------------------------------------------------------
# Moderação (usadas por admin.py)
# ---------------------------------------------------------------------------
def moderate_batch(
    store: DocStore,
    blobs: BlobStore,
    batch_id: str,
    decision: str,
    *,
    reason: str | None = None,
    export_removed: Any = None,
    now: datetime | str | None = None,
    actor: str = "admin",
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Aprova/rejeita lote em quarentena (move objeto + transação + audit)."""
    if decision not in ("approved", "rejected"):
        raise CoreError("invalid-argument", "BAD_REQUEST", "decision", 400)
    if not isinstance(batch_id, str) or _UUID4.fullmatch(batch_id) is None:
        raise CoreError("invalid-argument", "BAD_REQUEST", "batch_id", 400)
    current = now_utc(now)
    now_s = iso(current)
    if decision == "rejected":
        reason_slug = reason or "moderation_rejected"
        if not isinstance(reason_slug, str) or _SLUG.fullmatch(reason_slug) is None:
            raise CoreError("invalid-argument", "BAD_REQUEST", "reason", 400)
    else:
        reason_slug = "approved"

    batch = store.get("batches", batch_id)
    if batch is None:
        raise CoreError("not-found", "NOT_FOUND", "batch_not_found", 404)
    if batch.get("state") != "quarantine":
        raise CoreError("failed-precondition", "BAD_REQUEST", "not_quarantined", 409)
    if batch.get("snapshot_id") is not None:
        raise CoreError("failed-precondition", "SNAPSHOTTED", "snapshotted", 409)
    # Move objeto (quarantine -> approved/rejected) preservando generation
    info = blobs.head("quarantine", batch_id)
    if info is None:
        raise CoreError("failed-precondition", "UPLOAD_INCOMPLETE", "quarantine_object_missing", 412)
    gen = str(info.get("generation"))
    try:
        blobs.copy("quarantine", decision, batch_id, gen, dest_generation_match=0)
    except Exception as exc:
        raise CoreError("failed-precondition", "UPLOAD_INCOMPLETE", "move_failed", 412) from exc

    outcome: dict[str, Any] = {}

    def txn(tx: Tx) -> None:
        b = tx.get("batches", batch_id)
        if b is None:
            raise CoreError("not-found", "NOT_FOUND", "batch_not_found", 404)
        if b.get("state") != "quarantine" or b.get("snapshot_id") is not None:
            raise CoreError("failed-precondition", "SNAPSHOTTED", "state_changed", 409)
        b2 = copy.deepcopy(b)
        b2["state"] = decision
        b2["reason"] = reason_slug
        b2["updated_at"] = now_s
        if decision == "approved":
            b2["approved_at"] = now_s
        else:
            b2["rejected_at"] = now_s
        tx.set("batches", batch_id, b2)
        for digest in _batch_clip_hashes(b):
            ch = tx.get("clip_hashes", digest) or {"batch_id": batch_id, "created_at": now_s}
            if ch.get("batch_id") == batch_id:
                ch["state"] = decision
                ch["updated_at"] = now_s
                tx.set("clip_hashes", digest, ch)
        zh = tx.get("zip_hashes", b.get("zip_sha256") or "") or {"batch_id": batch_id, "created_at": now_s}
        zh["state"] = decision
        zh["updated_at"] = now_s
        tx.set("zip_hashes", b["zip_sha256"], zh)
        if decision == "rejected":
            _bump_counter(tx, delta_active=-1)
        audit_id = f"moderate_{batch_id}_{current.strftime('%Y%m%dT%H%M%SZ')}"
        tx.set(
            "audit_log",
            audit_id,
            {
                "action": decision,
                "actor": actor,
                "batch_id": batch_id,
                "reason": reason_slug,
                "at": now_s,
            },
        )
        outcome["batch"] = b2

    store.tx(txn)
    blobs.delete("quarantine", batch_id, gen)
    _log(log, "moderate_ok", batch_id=batch_id, state=decision)
    return {"batch_id": batch_id, "state": decision, "reason": reason_slug, "updated_at": now_s}
