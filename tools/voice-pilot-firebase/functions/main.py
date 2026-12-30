#!/usr/bin/env python3
"""Adaptador Firebase (Cloud Functions 2nd gen, Python 3.12) do piloto de voz.

Callables (southamerica-east1, App Check enforced): prepareContribution,
completeContribution, deleteContribution. Função agendada privada:
runRetention (`scheduler_fn.on_schedule`, sem HTTP/OIDC manual).

Toda a lógica fica em core.py/validate.py (stdlib, testada offline). Este
arquivo só traduz Auth/App Check/Firestore/Storage/Secret Manager/Auth Admin.
Nunca registra corpo, áudio, token, convite, URL assinada ou IP cru.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import sys
from datetime import timedelta
from typing import Any, Callable

from firebase_functions import https_fn, options, params, scheduler_fn

import core
import validate
from adapters import (
    FirebaseAuthAdmin,
    FirestoreStore,
    GcsBlobStore,
    SecretManagerAdmin,
    project_id,
    storage_bucket_name,
)

# ---------------------------------------------------------------------------
# Log seguro (só IDs técnicos/códigos/contagens; nunca conteúdo/PII/IP)
# ---------------------------------------------------------------------------
_logger = logging.getLogger("lume_voice_pilot")
if not _logger.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(_handler)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False


def _event_log(line: str) -> None:
    _logger.info(line)


def _internal_log() -> None:
    _logger.error('{"event":"internal_error"}')


# ---------------------------------------------------------------------------
# Parâmetros/segredos (Secret Manager; fora do repositório)
# ---------------------------------------------------------------------------
VOICE_UID_HMAC_SECRET = params.SecretParam("VOICE_UID_HMAC_SECRET")
VOICE_HMAC_SECRET = params.SecretParam("VOICE_HMAC_SECRET")
VOICE_INVITE_SHA256 = params.SecretParam("VOICE_INVITE_SHA256")

_FUNCTION_SECRETS = [VOICE_UID_HMAC_SECRET, VOICE_HMAC_SECRET, VOICE_INVITE_SHA256]
_SERVICE_ACCOUNT = (os.environ.get("VOICE_SERVICE_ACCOUNT") or "").strip() or None
_FIREBASE_OPTIONS = {
    "region": "southamerica-east1",
    "min_instances": 0,
    "concurrency": 1,
    "enforce_app_check": True,
    "secrets": _FUNCTION_SECRETS,
}
if _SERVICE_ACCOUNT:
    _FIREBASE_OPTIONS["service_account"] = _SERVICE_ACCOUNT


def _keys() -> core.HmacKeys:
    uid_secret = VOICE_UID_HMAC_SECRET.value
    main_secret = VOICE_HMAC_SECRET.value
    if len(uid_secret) < 16 or len(main_secret) < 16:
        raise RuntimeError("segredos HMAC ausentes/curtos")
    return core.HmacKeys(uid_secret, main_secret)


def _invite_hash() -> str | None:
    value = (VOICE_INVITE_SHA256.value or "").strip()
    return value.lower() if value else None


# ---------------------------------------------------------------------------
# Singletons preguiçosos
# ---------------------------------------------------------------------------
_state: dict[str, Any] = {}


def _init_firebase() -> None:
    import firebase_admin

    if not firebase_admin._apps:
        firebase_admin.initialize_app()


# O SDK dos callables valida Auth/App Check antes de chamar o handler; o app
# default precisa existir já no import (não só no primeiro _store()).
_init_firebase()


def _store() -> FirestoreStore:
    if "store" not in _state:
        _init_firebase()
        from google.cloud import firestore

        _state["store"] = FirestoreStore(firestore.client(project=project_id()))
    return _state["store"]


def _blobs() -> GcsBlobStore:
    if "blobs" not in _state:
        _state["blobs"] = GcsBlobStore(storage_bucket_name())
    return _state["blobs"]


def _auth() -> FirebaseAuthAdmin:
    return FirebaseAuthAdmin()


def _secrets_admin() -> SecretManagerAdmin:
    return SecretManagerAdmin()


# ---------------------------------------------------------------------------
# IP: entrada mais à direita do X-Forwarded-For (acrescentada pelo Google)
# ---------------------------------------------------------------------------
def _normalize_ip(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    if not value:
        return None
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    value = value.split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.compressed


def _client_ip(req: https_fn.CallableRequest) -> str | None:
    headers = req.raw_request.headers
    xff = headers.get("X-Forwarded-For") or ""
    if xff:
        parts = [part.strip() for part in xff.split(",") if part.strip()]
        if parts:
            return _normalize_ip(parts[-1])
    return _normalize_ip(getattr(req.raw_request, "remote_addr", None))


# ---------------------------------------------------------------------------
# Erros -> HttpsError
# ---------------------------------------------------------------------------
_HTTPS_CODES = {
    "invalid-argument": https_fn.FunctionsErrorCode.INVALID_ARGUMENT,
    "failed-precondition": https_fn.FunctionsErrorCode.FAILED_PRECONDITION,
    "already-exists": https_fn.FunctionsErrorCode.ALREADY_EXISTS,
    "permission-denied": https_fn.FunctionsErrorCode.PERMISSION_DENIED,
    "unauthenticated": https_fn.FunctionsErrorCode.UNAUTHENTICATED,
    "resource-exhausted": https_fn.FunctionsErrorCode.RESOURCE_EXHAUSTED,
    "unavailable": https_fn.FunctionsErrorCode.UNAVAILABLE,
    "not-found": https_fn.FunctionsErrorCode.NOT_FOUND,
    "internal": https_fn.FunctionsErrorCode.INTERNAL,
}


def _raise_core(err: core.CoreError) -> None:
    code = _HTTPS_CODES.get(err.https_code, https_fn.FunctionsErrorCode.INTERNAL)
    raise https_fn.HttpsError(code, err.error, {"error": err.error, "reason": err.reason})


def _call(fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return fn()
    except core.CoreError as err:
        _raise_core(err)
    except validate.ValidationError as exc:
        _raise_core(core.error_from_validation(exc))
    except https_fn.HttpsError:
        raise
    except Exception:  # noqa: BLE001 - nunca logar/corpo/stack com dados
        _internal_log()
        raise https_fn.HttpsError(https_fn.FunctionsErrorCode.INTERNAL, "INTERNAL")
    raise https_fn.HttpsError(https_fn.FunctionsErrorCode.INTERNAL, "INTERNAL")


def _uid(req: https_fn.CallableRequest) -> str | None:
    return req.auth.uid if req.auth is not None else None


# ---------------------------------------------------------------------------
# Callables (App Check enforced; região southamerica-east1)
# ---------------------------------------------------------------------------
@https_fn.on_call(**_FIREBASE_OPTIONS, max_instances=3, timeout_sec=15, memory=options.MemoryOption.MB_256)
def prepareContribution(req: https_fn.CallableRequest) -> dict[str, Any]:
    return _call(
        lambda: core.prepare_contribution(
            _store(),
            _blobs(),
            _keys(),
            _uid(req),
            req.data,
            ip=_client_ip(req),
            invite_sha256=_invite_hash(),
            log=_event_log,
        )
    )


@https_fn.on_call(**_FIREBASE_OPTIONS, max_instances=3, timeout_sec=60, memory=options.MemoryOption.MB_512)
def completeContribution(req: https_fn.CallableRequest) -> dict[str, Any]:
    return _call(
        lambda: core.complete_contribution(
            _store(),
            _blobs(),
            _keys(),
            _uid(req),
            req.data,
            log=_event_log,
        )
    )


@https_fn.on_call(**_FIREBASE_OPTIONS, max_instances=2, timeout_sec=30, memory=options.MemoryOption.MB_256)
def deleteContribution(req: https_fn.CallableRequest) -> dict[str, Any]:
    return _call(
        lambda: core.delete_contribution(
            _store(),
            _blobs(),
            _keys(),
            _uid(req),
            req.data,
            log=_event_log,
        )
    )


# ---------------------------------------------------------------------------
# Retenção agendada (privada; scheduler_fn.on_schedule cria Cloud Scheduler)
# ---------------------------------------------------------------------------
@scheduler_fn.on_schedule(
    schedule="17 * * * *",
    timezone=scheduler_fn.Timezone("America/Sao_Paulo"),
    region="southamerica-east1",
    min_instances=0,
    max_instances=1,
    timeout_sec=180,
    memory=options.MemoryOption.MB_512,
    secrets=_FUNCTION_SECRETS,
    **({"service_account": _SERVICE_ACCOUNT} if _SERVICE_ACCOUNT else {}),
)
def runRetention(event: scheduler_fn.ScheduledEvent) -> None:
    try:
        core.run_retention(
            _store(),
            _blobs(),
            _auth(),
            _secrets_admin(),
            log=_event_log,
        )
    except Exception:  # noqa: BLE001 - log só evento seguro; scheduler reexecuta na próxima hora
        _internal_log()
        raise
