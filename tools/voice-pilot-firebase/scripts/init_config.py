#!/usr/bin/env python3
"""Inicializa config/pilot e config/counters no Firestore via REST + ADC/gcloud.

Idempotente: se config/pilot já existir, não sobrescreve. Não imprime token.
Sem dependências externas (somente stdlib + `gcloud auth print-access-token`).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

CONSENT_VERSION = "piloto-2026-12-31-v4"


def _token() -> str:
    token = os.environ.get("CLOUDSDK_AUTH_ACCESS_TOKEN", "").strip()
    if token:
        return token
    out = subprocess.check_output(
        ["gcloud", "auth", "print-access-token"], stderr=subprocess.DEVNULL
    )
    return out.decode().strip()


def _request(method: str, url: str, token: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url,
        method=method,
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw) if raw else {}
        except ValueError:
            payload = {}
        return exc.code, payload


def _base(project: str) -> str:
    return f"https://firestore.googleapis.com/v1/projects/{project}/databases/(default)/documents"


def _value(v) -> dict:
    if isinstance(v, bool):
        return {"booleanValue": v}
    if isinstance(v, int):
        return {"integerValue": str(v)}
    if v is None:
        return {"nullValue": None}
    if isinstance(v, list):
        return {"arrayValue": {"values": [_value(x) for x in v]}}
    return {"stringValue": str(v)}


def _fields(d: dict) -> dict:
    return {k: _value(v) for k, v in d.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inicializa config/pilot e config/counters")
    parser.add_argument("--project", required=True)
    parser.add_argument("--started-at", default=None, help="ISO UTC (padrão: agora)")
    parser.add_argument("--planned-end-at", default=None)
    parser.add_argument("--global-cap", type=int, default=200)
    parser.add_argument("--invite-required", action="store_true")
    args = parser.parse_args(argv)
    token = _token()
    base = _base(args.project)
    started = args.started_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    status, payload = _request("GET", f"{base}/config/pilot", token)
    if status == 200:
        print(json.dumps({"config": "exists"}))
    else:
        config_doc = {
            "fields": _fields(
                {
                    "enabled": False,
                    "global_cap": args.global_cap,
                    "invite_required": bool(args.invite_required),
                    "accepted_consent_versions": [CONSENT_VERSION],
                    "pilot_started_at": started,
                    "pilot_planned_end_at": args.planned_end_at,
                    "pilot_ended_at": None,
                }
            )
        }
        status, payload = _request("PATCH", f"{base}/config/pilot", token, config_doc)
        if status not in (200, 201):
            print(f"erro ao criar config/pilot: HTTP {status}", file=sys.stderr)
            return 2
        print(json.dumps({"config": "created"}))

    status, payload = _request("GET", f"{base}/config/counters", token)
    if status != 200:
        counters_doc = {"fields": _fields({"active_count": 0})}
        status, payload = _request("PATCH", f"{base}/config/counters", token, counters_doc)
        if status not in (200, 201):
            print(f"erro ao criar config/counters: HTTP {status}", file=sys.stderr)
            return 2
        print(json.dumps({"counters": "created"}))
    else:
        print(json.dumps({"counters": "exists"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
