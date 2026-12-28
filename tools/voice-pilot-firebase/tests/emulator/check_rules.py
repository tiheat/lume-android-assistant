#!/usr/bin/env python3
"""Teste de regras (Firestore/Storage) no Firebase Emulator Suite, sem chaves/projeto real.

Roda por `firebase emulators:exec --project demo-lume-voice --only auth,firestore,storage`.
Confirma que nem cliente anônimo autenticado do Auth emulator nem requisição sem token
conseguem ler/escrever Firestore ou Storage diretamente (rules `allow read, write: if false`).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

PROJECT = os.environ.get("GCLOUD_PROJECT") or os.environ.get("FIREBASE_PROJECT_ID") or "demo-lume-voice"
FIRESTORE = os.environ.get("FIRESTORE_EMULATOR_HOST", "127.0.0.1:8080")
STORAGE = os.environ.get("FIREBASE_STORAGE_EMULATOR_HOST") or os.environ.get("STORAGE_EMULATOR_HOST") or "127.0.0.1:9199"
AUTH = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST", "127.0.0.1:9099")
if "://" not in FIRESTORE:
    FIRESTORE = f"http://{FIRESTORE}"
if "://" not in STORAGE:
    STORAGE = f"http://{STORAGE}"
if "://" not in AUTH:
    AUTH = f"http://{AUTH}"
BUCKET = f"{PROJECT}.appspot.com"


def request(method: str, url: str, *, body: bytes | None = None, headers: dict[str, str] | None = None) -> tuple[int, bytes]:
    req = urllib.request.Request(url, method=method, data=body, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def anon_token() -> str | None:
    payload = json.dumps({"returnSecureToken": True}).encode()
    status, raw = request(
        "POST",
        f"{AUTH}/identitytoolkit.googleapis.com/v1/accounts:signUp?key=demo-api-key",
        body=payload,
        headers={"Content-Type": "application/json"},
    )
    if status != 200:
        print(f"AVISO: Auth emulator signUp status={status}; seguindo sem token")
        return None
    try:
        return json.loads(raw).get("idToken")
    except Exception:
        return None


def main() -> int:
    failures: list[str] = []
    token = anon_token()
    headers_auth = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"} if token else {"Content-Type": "application/json"}
    headers_anon = {"Content-Type": "application/json"}

    # Firestore: tentativa de escrita/leitura direta por cliente (autenticado anônimo e sem token)
    doc_url = f"{FIRESTORE}/v1/projects/{PROJECT}/databases/(default)/documents/batches/probe"
    create_body = json.dumps({"fields": {"state": {"stringValue": "quarantine"}}}).encode()
    for label, headers in (("anon-auth", headers_auth), ("no-token", headers_anon)):
        status, raw = request("PATCH", doc_url, body=create_body, headers=headers)
        if status not in (401, 403):
            failures.append(f"Firestore write {label} deveria ser negado, veio HTTP {status}: {raw[:120]!r}")
        status, raw = request("GET", doc_url, headers=headers)
        if status not in (401, 403, 404):
            failures.append(f"Firestore read {label} deveria ser negado, veio HTTP {status}")

    # Storage: upload/leitura direta negados
    upload_url = f"{STORAGE}/v0/b/{BUCKET}/o?uploadType=media&name=incoming/probe.zip"
    for label, extra in (("anon-auth", {"Authorization": f"Bearer {token}"} if token else {}), ("no-token", {})):
        headers = {"Content-Type": "application/zip", **extra}
        status, raw = request("POST", upload_url, body=b"PK\x03\x04probe", headers=headers)
        if status not in (401, 403):
            failures.append(f"Storage upload {label} deveria ser negado, veio HTTP {status}: {raw[:120]!r}")
        status, raw = request("GET", f"{STORAGE}/v0/b/{BUCKET}/o/incoming%2Fprobe.zip", headers=extra)
        if status in (200, 206):
            failures.append(f"Storage read {label} deveria ser negado, veio HTTP {status}")

    if failures:
        print("FALHAS:")
        for item in failures:
            print(" -", item)
        return 1
    print("OK: Firestore/Storage negam leitura e escrita direta (cliente anônimo e sem token)")
    print(f"token_anon={'sim' if token else 'nao'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
