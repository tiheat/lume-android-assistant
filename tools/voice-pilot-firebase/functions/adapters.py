#!/usr/bin/env python3
"""Adaptadores reais Firebase/Google Cloud usados por main.py e admin.py.

Imports de SDK são preguiçosos para manter core/validate testáveis sem Firebase.
"""
from __future__ import annotations

import copy
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import core

def project_id() -> str:
    return (
        os.environ.get("GCLOUD_PROJECT")
        or os.environ.get("GOOGLE_CLOUD_PROJECT")
        or os.environ.get("FIREBASE_PROJECT_ID")
        or "demo-lume-voice"
    )


def storage_bucket_name() -> str:
    name = os.environ.get("VOICE_STORAGE_BUCKET") or os.environ.get("STORAGE_BUCKET")
    if name:
        return name
    return f"{project_id()}.firebasestorage.app"


# ---------------------------------------------------------------------------
# Adaptador Firestore (transação com buffer: todas as leituras antes das escritas)
# ---------------------------------------------------------------------------
class _BufferedFirestoreTx:
    def __init__(self, transaction: Any, store: "FirestoreStore") -> None:
        self._tx = transaction
        self._store = store
        self._writes: dict[tuple[str, str], dict[str, Any] | None] = {}

    def get(self, path: str, doc_id: str) -> dict[str, Any] | None:
        key = (path, doc_id)
        if key in self._writes:
            val = self._writes[key]
            return copy.deepcopy(val) if val is not None else None
        ref = self._store._ref(path, doc_id)
        snap = ref.get(transaction=self._tx)
        if not snap.exists:
            return None
        data = snap.to_dict() or {}
        return _normalize_firestore_data(data)

    def set(self, path: str, doc_id: str, data: dict[str, Any]) -> None:
        self._writes[(path, doc_id)] = _sanitize_for_firestore(copy.deepcopy(data))

    def delete(self, path: str, doc_id: str) -> None:
        self._writes[(path, doc_id)] = None

    def flush(self) -> None:
        for (path, doc_id), data in self._writes.items():
            ref = self._store._ref(path, doc_id)
            if data is None:
                self._tx.delete(ref)
            else:
                self._tx.set(ref, data)


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime,)):
        return value.isoformat()
    raise TypeError("unsupported")


def _normalize_firestore_data(value: Any) -> Any:
    # Firestore devolve DatetimeWithNanoseconds para timestamps; normaliza p/ ISO UTC
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, dict):
        return {k: _normalize_firestore_data(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_firestore_data(v) for v in value]
    return value


def _sanitize_for_firestore(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _sanitize_for_firestore(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_for_firestore(v) for v in value]
    return value


class FirestoreStore:
    def __init__(self, db: Any) -> None:
        self.db = db

    def _ref(self, path: str, doc_id: str) -> Any:
        parts = [p for p in path.split("/") if p]
        if not parts or len(parts) % 2 != 1:
            raise ValueError("path inválido")
        coll = self.db.collection(parts[0])
        for index in range(1, len(parts), 2):
            coll = coll.document(parts[index]).collection(parts[index + 1])
        return coll.document(doc_id)

    def _collection(self, path: str) -> Any:
        parts = [p for p in path.split("/") if p]
        if not parts or len(parts) % 2 != 1:
            raise ValueError("path inválido")
        coll = self.db.collection(parts[0])
        for index in range(1, len(parts), 2):
            coll = coll.document(parts[index]).collection(parts[index + 1])
        return coll

    def get(self, path: str, doc_id: str) -> dict[str, Any] | None:
        snap = self._ref(path, doc_id).get()
        if not snap.exists:
            return None
        return _normalize_firestore_data(snap.to_dict() or {})

    def set(self, path: str, doc_id: str, data: dict[str, Any]) -> None:
        self._ref(path, doc_id).set(_sanitize_for_firestore(data))

    def delete(self, path: str, doc_id: str) -> None:
        self._ref(path, doc_id).delete()

    def list(self, path: str) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for snap in self._collection(path).stream():
            out[snap.id] = _normalize_firestore_data(snap.to_dict() or {})
        return out

    def tx(self, fn: Callable[[Any], Any]) -> Any:
        from google.cloud import firestore  # import preguiçoso (testes offline não carregam SDK)

        transaction = self.db.transaction()

        @firestore.transactional
        def run(tx: Any) -> Any:
            buffered = _BufferedFirestoreTx(tx, self)
            result = fn(buffered)
            buffered.flush()
            return result

        return run(transaction)


# ---------------------------------------------------------------------------
# Adaptador Cloud Storage (privado; bucket `southamerica-east1`; soft delete 0)
# ---------------------------------------------------------------------------
class GcsBlobStore:
    def __init__(self, bucket_name: str) -> None:
        from google.cloud import storage  # import preguiçoso

        self._storage_mod = storage
        self._client = storage.Client(project=project_id())
        self._bucket_name = bucket_name
        self.bucket = self._client.bucket(bucket_name)

    @staticmethod
    def _object_name(prefix: str, batch_id: str) -> str:
        return f"{prefix}/{batch_id}.zip"

    _SIGNING_SCOPE = "https://www.googleapis.com/auth/cloud-platform"

    def _adc_access_token(self) -> str | None:
        """Token cloud-platform para assinar via IAM signBlob quando a credencial não assina localmente."""
        credentials = getattr(self, "_signing_credentials", None)
        if credentials is None:
            try:
                import google.auth
                from google.auth.credentials import Signing

                credentials, _ = google.auth.default(scopes=[self._SIGNING_SCOPE])
            except Exception:  # noqa: BLE001 - sem ADC, mantém o caminho sem token
                return None
            if isinstance(credentials, Signing):
                return None
            self._signing_credentials = credentials
        try:
            if not getattr(credentials, "valid", False) or not getattr(credentials, "token", None):
                from google.auth.transport.requests import Request

                credentials.refresh(Request())
            token = getattr(credentials, "token", None)
            return token if isinstance(token, str) and token else None
        except Exception:  # noqa: BLE001 - fallback para o comportamento anterior
            return None

    def sign_put(self, batch_id: str, zip_size: int, expires_in: int) -> dict[str, Any]:
        headers = {
            "Content-Type": "application/zip",
            "x-goog-if-generation-match": "0",
            "x-goog-content-length-range": "0,8388608",
        }
        blob = self.bucket.blob(self._object_name("incoming", batch_id))
        sign_kwargs: dict[str, Any] = {
            "version": "v4",
            "expiration": timedelta(seconds=expires_in),
            "method": "PUT",
            "content_type": "application/zip",
            "headers": {
                "x-goog-if-generation-match": "0",
                "x-goog-content-length-range": "0,8388608",
            },
        }
        service_account_email = (os.environ.get("VOICE_SERVICE_ACCOUNT") or "").strip()
        if service_account_email:
            sign_kwargs["service_account_email"] = service_account_email
            access_token = self._adc_access_token()
            if access_token:
                sign_kwargs["access_token"] = access_token
        url = blob.generate_signed_url(**sign_kwargs)
        expires_at = core.iso(core.now_utc() + timedelta(seconds=expires_in))
        return {"method": "PUT", "url": url, "headers": headers, "expires_at": expires_at}

    def head(self, prefix: str, batch_id: str) -> dict[str, Any] | None:
        blob = self.bucket.get_blob(self._object_name(prefix, batch_id))
        if blob is None:
            return None
        return {
            "name": blob.name,
            "batch_id": batch_id,
            "generation": str(blob.generation),
            "size": int(blob.size or 0),
            "updated": blob.updated.isoformat() if blob.updated else None,
        }

    def download(self, prefix: str, batch_id: str, generation: str | None = None) -> bytes:
        from google.api_core import exceptions as gexc

        name = self._object_name(prefix, batch_id)
        blob = self.bucket.blob(name)
        try:
            kwargs: dict[str, Any] = {}
            if generation is not None:
                kwargs["if_generation_match"] = int(generation)
            return blob.download_as_bytes(timeout=30, **kwargs)
        except gexc.NotFound as exc:
            raise FileNotFoundError(name) from exc
        except gexc.PreconditionFailed as exc:
            raise core.PreconditionFailed("download_generation") from exc

    def copy(
        self,
        src_prefix: str,
        dst_prefix: str,
        batch_id: str,
        source_generation: str | None,
        dest_generation_match: int | None = 0,
    ) -> dict[str, Any]:
        from google.api_core import exceptions as gexc

        src_name = self._object_name(src_prefix, batch_id)
        dst_name = self._object_name(dst_prefix, batch_id)
        src_blob = self.bucket.blob(src_name)
        if source_generation is not None:
            src_blob = self.bucket.blob(src_name, generation=int(source_generation))
        try:
            new_blob = self.bucket.copy_blob(
                src_blob,
                self.bucket,
                dst_name,
                preserve_acl=False,
                source_generation=int(source_generation) if source_generation is not None else None,
                if_source_generation_match=int(source_generation) if source_generation is not None else None,
                if_generation_match=dest_generation_match,
                timeout=60,
            )
        except gexc.NotFound as exc:
            raise FileNotFoundError(src_name) from exc
        except gexc.PreconditionFailed as exc:
            raise core.PreconditionFailed("copy_precondition") from exc
        except gexc.Conflict as exc:
            raise core.PreconditionFailed("copy_conflict") from exc
        if new_blob is None:
            raise FileNotFoundError(src_name)
        gen = getattr(new_blob, "generation", None)
        if gen is None:
            meta = self.bucket.get_blob(dst_name)
            gen = meta.generation if meta is not None else None
        return {"generation": str(gen) if gen is not None else None, "size": int(getattr(new_blob, "size", 0) or 0)}

    def delete(self, prefix: str, batch_id: str, generation: str | None = None) -> bool:
        from google.api_core import exceptions as gexc

        name = self._object_name(prefix, batch_id)
        blob = self.bucket.blob(name)
        try:
            kwargs: dict[str, Any] = {}
            if generation is not None:
                kwargs["if_generation_match"] = int(generation)
            blob.delete(timeout=30, **kwargs)
            return True
        except (gexc.NotFound, gexc.PreconditionFailed, gexc.Conflict):
            return False

    def list(self, prefix: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for blob in self._client.list_blobs(self.bucket, prefix=f"{prefix}/", timeout=60):
            name = blob.name
            if "/" not in name:
                continue
            base = name.rsplit("/", 1)[-1]
            batch_id = base[:-4] if base.endswith(".zip") else base
            out.append(
                {
                    "name": name,
                    "batch_id": batch_id,
                    "generation": str(blob.generation),
                    "size": int(blob.size or 0),
                    "updated": blob.updated.isoformat() if blob.updated else None,
                }
            )
        return out


# ---------------------------------------------------------------------------
# Auth Admin / Secret Manager (retenção pós-fim +90d)
# ---------------------------------------------------------------------------
class FirebaseAuthAdmin:
    def delete_all_users(self) -> int:
        from firebase_admin import auth

        removed = 0
        page = auth.list_users()
        while page is not None:
            uids = [u.uid for u in page.users]
            if uids:
                for start in range(0, len(uids), 1000):
                    result = auth.delete_users(uids[start : start + 1000])
                    removed += int(getattr(result, "success_count", len(uids[start : start + 1000])))
            page = page.get_next_page() if hasattr(page, "get_next_page") else None
        return removed


class SecretManagerAdmin:
    def destroy_uid_secret(self) -> int:
        from google.cloud import secretmanager
        from google.api_core import exceptions as gexc

        secret_name = os.environ.get("VOICE_UID_SECRET_NAME", "VOICE_UID_HMAC_SECRET")
        client = secretmanager.SecretManagerServiceClient()
        parent = f"projects/{project_id()}/secrets/{secret_name}"
        destroyed = 0
        try:
            versions = list(client.list_secret_versions(request={"parent": parent}))
        except gexc.NotFound:
            return 0
        for version in versions:
            if getattr(version.state, "name", str(version.state)).upper().startswith("DESTROYED"):
                continue
            try:
                client.destroy_secret_version(request={"name": version.name})
                destroyed += 1
            except (gexc.NotFound, gexc.FailedPrecondition):
                continue
        return destroyed
