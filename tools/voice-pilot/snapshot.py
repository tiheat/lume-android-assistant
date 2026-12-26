#!/usr/bin/env python3
"""Snapshots imutáveis e splits do piloto de voz (ADR 0035 §§10–11).

Congela todos os lotes `approved` ainda sem `snapshot_id` em
`$LUME_VOICE_DATA/snapshots/<versão>/` com:
  - `batches/<batch_id>.zip` (cópias verificadas do ZIP aprovado);
  - `index.json` (índice técnico com `contributor_id` pseudônimo, nunca install_id cru);
  - `splits.json` (atribuição por contribuidor inteiro: train + held-out val/test ≥2);
  - `snapshot.json` e `SHA256SUMS` (integridade; diretório somente leitura).
Lotes `deleted` viram tombstones excluídos do snapshot. Depois de congelado,
o `DELETE` do lote responde 409 SNAPSHOTTED (ver `storage.delete_batch`).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import storage  # noqa: E402
import validate  # noqa: E402

_VERSION_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_SNAPSHOT_SCHEMA = 1


class SnapshotError(Exception):
    def __init__(self, code: str, detail: str | None = None):
        super().__init__(code if detail is None else f"{code}: {detail}")
        self.code = code


def _get_split_key(root: Path, override: str | bytes | None = None) -> bytes:
    """Chave estável de HMAC para contributor_id (fora do git, 0600)."""
    if override is not None:
        raw = override.encode("utf-8") if isinstance(override, str) else bytes(override)
        if not raw:
            raise SnapshotError("empty_split_secret")
        return hashlib.sha256(raw).digest()
    key_path = root / "split.key"
    if key_path.is_file():
        key = key_path.read_bytes()
        if len(key) < 16:
            raise SnapshotError("invalid_split_key")
        return key[:32]
    key = secrets.token_bytes(32)
    fd = os.open(str(key_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(key)
            f.flush()
            os.fsync(f.fileno())
        storage.fsync_dir(root)
    except Exception:
        with contextlib.suppress(OSError):
            key_path.unlink()
        raise
    return key


def contributor_id(key: bytes, install_id: str) -> str:
    return hmac.new(key, install_id.encode("utf-8"), hashlib.sha256).hexdigest()


def session_key(key: bytes, session_id: str) -> str:
    """HMAC-SHA256(split_key, 'session:'+session_id): domínio separado do contributor_id."""
    return hmac.new(
        key, ("session:" + session_id).encode("utf-8"), hashlib.sha256
    ).hexdigest()


def _compute_splits(contributor_ids: set[str]) -> tuple[dict[str, str], dict[str, list[str]], int]:
    """Atribui contribuidores inteiros a train + held-out val/test (≥2 no held-out)."""
    ordered = sorted(contributor_ids)
    n = len(ordered)
    if n < 3:
        raise SnapshotError("not_enough_contributors", "são necessários ≥3 contribuidores para treino + held-out de 2")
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
    return split_of, partitions, len(heldout)


def _write_file(path: Path, data: bytes) -> None:
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def _make_immutable(tree: Path) -> None:
    for current, dirs, files in os.walk(tree, topdown=False):
        current_path = Path(current)
        for name in files:
            with contextlib.suppress(OSError):
                os.chmod(current_path / name, 0o444)
        for name in dirs:
            with contextlib.suppress(OSError):
                os.chmod(current_path / name, 0o555)
    with contextlib.suppress(OSError):
        os.chmod(tree, 0o555)


def _remove_tree(tree: Path) -> None:
    if not tree.exists():
        return
    for current, dirs, _files in os.walk(tree):
        with contextlib.suppress(OSError):
            os.chmod(current, 0o700)
        for name in dirs:
            with contextlib.suppress(OSError):
                os.chmod(Path(current) / name, 0o700)
    with contextlib.suppress(OSError):
        shutil.rmtree(tree)


def _validate_version(version: str) -> str:
    if not isinstance(version, str) or _VERSION_RE.fullmatch(version) is None:
        raise SnapshotError("invalid_version")
    return version


def _batch_index_record(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    data: bytes,
    zip_rel: str,
    split: str,
    cid: str,
    session_key_value: str,
) -> tuple[dict[str, Any], list[str]]:
    try:
        manifest = validate.read_manifest_from_zip(data)
    except validate.ValidationError as exc:
        raise SnapshotError("invalid_approved_zip", exc.code) from exc
    if (
        manifest["batch_id"] != row["batch_id"]
        or manifest["session_id"] != row["session_id"]
        or manifest["install_id"] != row["install_id"]
    ):
        raise SnapshotError("metadata_mismatch")
    db_rows = conn.execute(
        "SELECT * FROM clips WHERE batch_id=? ORDER BY rowid", (row["batch_id"],)
    ).fetchall()
    by_id = {c["clip_id"]: c for c in db_rows}
    expected_ids = [s["id"] for s in validate.CLIP_SPECS]
    if manifest["ambient"] is not None:
        expected_ids.append("ambient")
    if set(by_id.keys()) != set(expected_ids) or len(by_id) != len(expected_ids):
        raise SnapshotError("clips_incomplete")

    def clip_record(clip_id: str) -> dict[str, Any]:
        c = by_id[clip_id]
        return {
            "id": c["clip_id"],
            "kind": c["kind"],
            "phrase_id": c["phrase_id"],
            "condition": c["condition"],
            "file": c["file"],
            "duration_ms": c["duration_ms"],
            "peak_dbfs": c["peak_dbfs"],
            "rms_dbfs": c["rms_dbfs"],
            "clipped_ratio": c["clipped_ratio"],
            "vad_speech_ms": c["vad_speech_ms"],
            "sha256": c["sha256"],
        }

    clips = [clip_record(spec["id"]) for spec in validate.CLIP_SPECS]
    ambient = clip_record("ambient") if manifest["ambient"] is not None else None
    all_clips = clips + ([ambient] if ambient is not None else [])
    record = {
        "batch_id": manifest["batch_id"],
        "contributor_id": cid,
        "split": split,
        "session_key": session_key_value,
        "received_at": row["received_at"],
        "zip": {"file": zip_rel, "sha256": row["zip_sha256"], "size": row["zip_size"]},
        "consent": {
            "version": manifest["consent"]["version"],
            "license": manifest["consent"]["license"],
        },
        "app": manifest["app"],
        "wake_model": manifest["wake_model"],
        "capture": manifest["capture"],
        "clips": clips,
        "ambient": ambient,
    }
    return record, [c["sha256"] for c in all_clips]


def create_snapshot(
    data_dir: str | os.PathLike[str] | None = None,
    *,
    version: str | None = None,
    now: str | None = None,
    split_secret: str | bytes | None = None,
) -> dict[str, Any]:
    """Cria um snapshot imutável e marca os lotes aprovados com seu id."""
    root = storage.resolve_data_dir(data_dir)
    storage.ensure_layout(root)
    snapshots_dir = root / "snapshots"
    created_at = now or storage.now_iso()
    if version is None:
        date_part = datetime.now(timezone.utc).strftime("%Y%m%d") if now is None else created_at[:10].replace("-", "")
        version = f"snapshot-v1-{date_part}"
    _validate_version(version)
    final = snapshots_dir / version
    if final.exists():
        raise SnapshotError("already_exists", version)
    key = _get_split_key(root, split_secret)
    temp = snapshots_dir / f".tmp-{secrets.token_hex(8)}"
    temp_created = False
    final_created = False
    conn = storage.connect(root)
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            """
            SELECT * FROM batches
            WHERE state='approved' AND snapshot_id IS NULL
            ORDER BY received_at, batch_id
            """
        ).fetchall()
        if not rows:
            raise SnapshotError("no_approved_batches")
        cid_by_install = {row["install_id"]: contributor_id(key, row["install_id"]) for row in rows}
        split_of, partitions, heldout_n = _compute_splits(set(cid_by_install.values()))

        temp.mkdir(mode=0o700)
        temp_created = True
        batches_dir = temp / "batches"
        batches_dir.mkdir(mode=0o700)
        batch_records: list[dict[str, Any]] = []
        files: dict[str, str] = {}
        clip_count = 0
        total_duration_ms = 0
        summary = {
            split: {"contributors": set(), "batches": [], "session_keys": set(), "clips": 0, "duration_ms": 0}
            for split in ("train", "val", "test")
        }

        for row in rows:
            src = storage.batch_zip_path(root, "approved", row["storage_id"])
            if not src.is_file():
                raise SnapshotError("approved_file_missing", row["batch_id"])
            data = src.read_bytes()
            if len(data) > storage.MAX_ZIP_BYTES:
                raise SnapshotError("approved_file_too_large", row["batch_id"])
            digest = hashlib.sha256(data).hexdigest()
            if digest != row["zip_sha256"] or len(data) != row["zip_size"]:
                raise SnapshotError("zip_hash_mismatch", row["batch_id"])
            zip_rel = f"batches/{row['batch_id']}.zip"
            dest = temp / zip_rel
            _write_file(dest, data)
            files[zip_rel] = digest
            cid = cid_by_install[row["install_id"]]
            split = split_of[cid]
            sess_key = session_key(key, row["session_id"])
            record, _clip_hashes = _batch_index_record(
                conn, row, data, zip_rel, split, cid, sess_key
            )
            batch_records.append(record)
            part = summary[split]
            part["contributors"].add(cid)
            part["batches"].append(row["batch_id"])
            part["session_keys"].add(sess_key)
            n_clips = len(record["clips"]) + (1 if record["ambient"] is not None else 0)
            duration_ms = sum(c["duration_ms"] for c in record["clips"]) + (
                record["ambient"]["duration_ms"] if record["ambient"] is not None else 0
            )
            part["clips"] += n_clips
            part["duration_ms"] += duration_ms
            clip_count += n_clips
            total_duration_ms += duration_ms

        deleted_rows = conn.execute(
            "SELECT batch_id, zip_sha256, received_at, deleted_at FROM batches WHERE state='deleted' ORDER BY deleted_at, batch_id"
        ).fetchall()
        excluded_tombstones = [
            {
                "batch_id": r["batch_id"],
                "zip_sha256": r["zip_sha256"],
                "received_at": r["received_at"],
                "deleted_at": r["deleted_at"],
            }
            for r in deleted_rows
        ]

        index_doc = {
            "schema_version": _SNAPSHOT_SCHEMA,
            "snapshot_id": version,
            "created_at": created_at,
            "batches": batch_records,
        }
        index_bytes = (json.dumps(index_doc, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode()
        _write_file(temp / "index.json", index_bytes)
        files["index.json"] = hashlib.sha256(index_bytes).hexdigest()

        splits_doc = {
            "schema_version": _SNAPSHOT_SCHEMA,
            "snapshot_id": version,
            "created_at": created_at,
            "policy": {
                "unit": "contributor+device+session",
                "group_by": "contributor_id (HMAC-SHA256 de install_id com segredo local); session_key = HMAC-SHA256(split_key, 'session:'+session_id)",
                "heldout_partitions": ["val", "test"],
                "min_heldout_contributors": 2,
                "whole_contributors": True,
            },
            "heldout_partitions": ["val", "test"],
            "heldout_contributors": heldout_n,
            "contributor_splits": [
                {"contributor_id": cid, "split": split}
                for cid, split in sorted(split_of.items(), key=lambda item: item[0])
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
        _write_file(temp / "splits.json", splits_bytes)
        files["splits.json"] = hashlib.sha256(splits_bytes).hexdigest()

        snapshot_doc = {
            "schema_version": _SNAPSHOT_SCHEMA,
            "snapshot_id": version,
            "created_at": created_at,
            "immutable": True,
            "counts": {
                "batches": len(batch_records),
                "clips": clip_count,
                "contributors": len(set(cid_by_install.values())),
                "heldout_contributors": heldout_n,
                "train_contributors": len(partitions["train"]),
                "duration_ms": total_duration_ms,
            },
            "heldout_partitions": ["val", "test"],
            "files": files,
            "excluded_tombstones": excluded_tombstones,
        }
        snapshot_bytes = (json.dumps(snapshot_doc, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode()
        _write_file(temp / "snapshot.json", snapshot_bytes)
        snapshot_sha = hashlib.sha256(snapshot_bytes).hexdigest()
        files_with_snapshot = dict(files)
        files_with_snapshot["snapshot.json"] = snapshot_sha
        sums = "".join(f"{files_with_snapshot[name]}  {name}\n" for name in sorted(files_with_snapshot))
        _write_file(temp / "SHA256SUMS", sums.encode("ascii"))
        storage.fsync_dir(batches_dir)
        storage.fsync_dir(temp)

        if final.exists():
            raise SnapshotError("already_exists", version)
        os.replace(temp, final)
        temp_created = False
        final_created = True
        storage.fsync_dir(snapshots_dir)
        _make_immutable(final)

        conn.execute(
            """
            INSERT INTO snapshots (
                snapshot_id, created_at, path, snapshot_sha256, batches_count,
                clips_count, contributors_count, heldout_contributors
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version,
                created_at,
                f"snapshots/{version}",
                snapshot_sha,
                len(batch_records),
                clip_count,
                len(set(cid_by_install.values())),
                heldout_n,
            ),
        )
        for record in batch_records:
            cur = conn.execute(
                """
                UPDATE batches SET snapshot_id=?, updated_at=?
                WHERE batch_id=? AND state='approved' AND snapshot_id IS NULL
                """,
                (version, created_at, record["batch_id"]),
            )
            if cur.rowcount != 1:
                raise SnapshotError("snapshot_race", record["batch_id"])
        conn.commit()
        return {
            "snapshot_id": version,
            "path": str(final),
            "counts": snapshot_doc["counts"],
            "splits": {
                split: {
                    "contributors": len(partitions[split]),
                    "batches": len(summary[split]["batches"]),
                    "clips": summary[split]["clips"],
                }
                for split in ("train", "val", "test")
            },
            "heldout_contributors": heldout_n,
            "snapshot_sha256": snapshot_sha,
        }
    except Exception:
        with contextlib.suppress(Exception):
            conn.rollback()
        if final_created:
            _remove_tree(final)
        elif temp_created:
            _remove_tree(temp)
        raise
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera snapshot imutável do piloto de voz")
    parser.add_argument("--data-dir", default=None, help="$LUME_VOICE_DATA (fora do repo)")
    parser.add_argument("--version", default=None, help="snapshot-v1-AAAAMMDD (padrão: data UTC)")
    parser.add_argument("--json", action="store_true", help="imprime o resumo em JSON")
    args = parser.parse_args(argv)
    secret = os.environ.get("LUME_VOICE_SPLIT_SECRET") or None
    try:
        summary = create_snapshot(args.data_dir, version=args.version, split_secret=secret)
    except (SnapshotError, ValueError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(summary, separators=(",", ":"), ensure_ascii=False))
    else:
        counts = summary["counts"]
        print(
            f"{summary['snapshot_id']}: {counts['batches']} lotes, {counts['clips']} clipes, "
            f"{counts['contributors']} contribuidores (held-out {summary['heldout_contributors']}); {summary['path']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
