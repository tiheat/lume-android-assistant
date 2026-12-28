"""Adaptadores em memória para testes offline (sem Firebase/chaves/rede)."""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any, Callable

from core import PreconditionFailed


class FakeTx:
    def __init__(self, data: dict[tuple[str, str], dict[str, Any]]):
        self._data = data

    def get(self, path: str, doc_id: str) -> dict[str, Any] | None:
        val = self._data.get((path, doc_id))
        return copy.deepcopy(val) if val is not None else None

    def set(self, path: str, doc_id: str, data: dict[str, Any]) -> None:
        self._data[(path, doc_id)] = copy.deepcopy(data)

    def delete(self, path: str, doc_id: str) -> None:
        self._data.pop((path, doc_id), None)


class FakeStore:
    def __init__(self) -> None:
        self.data: dict[tuple[str, str], dict[str, Any]] = {}
        self.tx_count = 0

    def get(self, path: str, doc_id: str) -> dict[str, Any] | None:
        val = self.data.get((path, doc_id))
        return copy.deepcopy(val) if val is not None else None

    def set(self, path: str, doc_id: str, data: dict[str, Any]) -> None:
        self.data[(path, doc_id)] = copy.deepcopy(data)

    def delete(self, path: str, doc_id: str) -> None:
        self.data.pop((path, doc_id), None)

    def list(self, path: str) -> dict[str, dict[str, Any]]:
        return {
            doc_id: copy.deepcopy(data)
            for (p, doc_id), data in self.data.items()
            if p == path
        }

    def tx(self, fn: Callable[[FakeTx], Any]) -> Any:
        self.tx_count += 1
        working = copy.deepcopy(self.data)
        tx = FakeTx(working)
        result = fn(tx)
        self.data = working
        return result

    def query_state(self, state: str) -> list[dict[str, Any]]:
        return [copy.deepcopy(v) for v in self.data.values() if v.get("state") == state]


class FakeBlobStore:
    def __init__(self, bucket: str = "demo-lume-voice.appspot.com") -> None:
        self.bucket = bucket
        self.objects: dict[tuple[str, str], dict[str, Any]] = {}
        self._generation = 0
        self.signed: list[dict[str, Any]] = []
        self.fail_next_copy = False

    def _next_gen(self) -> str:
        self._generation += 1
        return str(self._generation)

    def put(
        self,
        prefix: str,
        batch_id: str,
        data: bytes,
        generation: str | None = None,
        updated: str | None = None,
    ) -> str:
        gen = generation or self._next_gen()
        self.objects[(prefix, batch_id)] = {
            "data": bytes(data),
            "generation": gen,
            "size": len(data),
            "updated": updated or datetime.now(timezone.utc).isoformat(),
        }
        return gen

    def sign_put(self, batch_id: str, zip_size: int, expires_in: int) -> dict[str, Any]:
        headers = {
            "Content-Type": "application/zip",
            "x-goog-if-generation-match": "0",
            "x-goog-content-length-range": "0,8388608",
        }
        url = (
            f"https://storage.googleapis.com/{self.bucket}/incoming/{batch_id}.zip"
            f"?X-Goog-Algorithm=GOOG4-RSA-SHA256&expires={expires_in}"
        )
        entry = {
            "method": "PUT",
            "url": url,
            "headers": headers,
            "expires_at": "2099-01-01T00:00:00Z",
        }
        self.signed.append({"batch_id": batch_id, "zip_size": zip_size, "expires_in": expires_in, "upload": entry})
        return entry

    def head(self, prefix: str, batch_id: str) -> dict[str, Any] | None:
        obj = self.objects.get((prefix, batch_id))
        if obj is None:
            return None
        return {
            "name": f"{prefix}/{batch_id}.zip",
            "batch_id": batch_id,
            "generation": obj["generation"],
            "size": obj["size"],
            "updated": obj["updated"],
        }

    def download(self, prefix: str, batch_id: str, generation: str | None = None) -> bytes:
        obj = self.objects.get((prefix, batch_id))
        if obj is None:
            raise FileNotFoundError(f"{prefix}/{batch_id}")
        if generation is not None and str(obj["generation"]) != str(generation):
            raise PreconditionFailed("generation")
        return obj["data"]

    def copy(
        self,
        src_prefix: str,
        dst_prefix: str,
        batch_id: str,
        source_generation: str | None,
        dest_generation_match: int | None = 0,
        updated: str | None = None,
    ) -> dict[str, Any]:
        if self.fail_next_copy:
            self.fail_next_copy = False
            raise PreconditionFailed("injected_copy_failure")
        src = self.objects.get((src_prefix, batch_id))
        if src is None:
            raise FileNotFoundError(f"{src_prefix}/{batch_id}")
        if source_generation is not None and str(src["generation"]) != str(source_generation):
            raise PreconditionFailed("source_generation")
        if dest_generation_match == 0 and (dst_prefix, batch_id) in self.objects:
            raise PreconditionFailed("dest_exists")
        new_gen = self._next_gen()
        self.objects[(dst_prefix, batch_id)] = {
            "data": src["data"],
            "generation": new_gen,
            "size": src["size"],
            "updated": updated or datetime.now(timezone.utc).isoformat(),
        }
        return {"generation": new_gen, "size": src["size"]}

    def delete(self, prefix: str, batch_id: str, generation: str | None = None) -> bool:
        obj = self.objects.get((prefix, batch_id))
        if obj is None:
            return False
        if generation is not None and str(obj["generation"]) != str(generation):
            return False
        del self.objects[(prefix, batch_id)]
        return True

    def list(self, prefix: str) -> list[dict[str, Any]]:
        out = []
        for (p, batch_id), obj in sorted(self.objects.items()):
            if p != prefix:
                continue
            out.append(
                {
                    "name": f"{p}/{batch_id}.zip",
                    "batch_id": batch_id,
                    "generation": obj["generation"],
                    "size": obj["size"],
                    "updated": obj["updated"],
                }
            )
        return out


class FakeAuthAdmin:
    def __init__(self, users: int = 0) -> None:
        self.users = users
        self.delete_calls = 0

    def delete_all_users(self) -> int:
        self.delete_calls += 1
        removed = self.users
        self.users = 0
        return removed


class FakeSecretsAdmin:
    def __init__(self) -> None:
        self.destroy_calls = 0
        self.destroyed = 0

    def destroy_uid_secret(self) -> int:
        self.destroy_calls += 1
        if self.destroyed == 0:
            self.destroyed = 1
            return 1
        return 0
