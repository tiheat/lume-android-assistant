#!/usr/bin/env python3
"""Rotina diária de retenção do piloto de voz "oi, lume" (ADR 0035 §10).

Promete e aplica:
  - `incoming/` órfãos com mais de 24 h: remove `.part` (ou qualquer arquivo);
  - `rejected/` com mais de 7 dias: remove o ZIP (metadados/hashes ficam no banco);
  - tombstones (`deleted/` + linhas `deleted` do banco) com mais de 2 anos (730 dias):
    remove JSON, hashes de tombstone (`deleted_clip_hashes`) e a linha/`clips` do lote;
  - após `pilot_ended_at + 90 dias`: remove o áudio de `approved/` e os ZIPs de
    `snapshots/<versão>/batches/`, preservando índices, manifestos (`manifests/`),
    hashes e metadados imutáveis dos snapshots; `approved/`/banco continuam com
    os metadados técnicos para auditoria/dedupe.

`pilot_ended_at` vem de `--pilot-ended-at` ou `LUME_VOICE_PILOT_ENDED_AT` (data
`AAAA-MM-DD` ou ISO UTC). Sem essa data, a fase pós-piloto é ignorada (não apaga
áudio aprovado/snapshot por engano). O comando deve rodar via cron/systemd timer
diário com o usuário do serviço (`$LUME_VOICE_DATA` fora do git).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import secrets
import sqlite3
import stat
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import storage  # noqa: E402

INCOMING_MAX_AGE = timedelta(hours=24)
REJECTED_RETENTION = timedelta(days=7)
TOMBSTONE_RETENTION = timedelta(days=730)  # 2 anos
POST_PILOT_AUDIO_RETENTION = timedelta(days=90)
_UUID4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class CleanupError(ValueError):
    pass


def parse_datetime(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise CleanupError("data vazia")
        if _DATE_ONLY.fullmatch(raw):
            try:
                dt = datetime.strptime(raw, "%Y-%m-%d")
            except ValueError as exc:
                raise CleanupError("data invalida") from exc
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            try:
                dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError as exc:
                raise CleanupError("data invalida") from exc
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
    else:
        raise CleanupError("data invalida")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_mtime(path: Path) -> datetime | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    except OSError:
        return None


def _db_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return parse_datetime(value)
    except CleanupError:
        return None


def cleanup_incoming(data_dir: Path, now: datetime, *, max_age: timedelta = INCOMING_MAX_AGE) -> int:
    cutoff = now - max_age
    incoming = data_dir / "incoming"
    removed = 0
    if not incoming.is_dir():
        return 0
    for path in sorted(incoming.iterdir()):
        if not path.is_file():
            continue
        mtime = _safe_mtime(path)
        if mtime is not None and mtime <= cutoff:
            try:
                path.unlink()
                removed += 1
            except OSError:
                continue
    if removed:
        storage.fsync_dir(incoming)
    return removed


def cleanup_rejected(
    data_dir: Path,
    now: datetime,
    conn: sqlite3.Connection,
    *,
    retention: timedelta = REJECTED_RETENTION,
) -> int:
    cutoff = now - retention
    rejected = data_dir / "rejected"
    if not rejected.is_dir():
        return 0
    rows = conn.execute("SELECT storage_id, updated_at FROM batches WHERE state='rejected'").fetchall()
    by_storage = {row["storage_id"]: row for row in rows}
    removed = 0
    for path in sorted(rejected.glob("*.zip")):
        if not path.is_file():
            continue
        expired = False
        mtime = _safe_mtime(path)
        if mtime is not None and mtime <= cutoff:
            expired = True
        row = by_storage.get(path.stem)
        if row is not None:
            updated = _db_time(row["updated_at"])
            if updated is not None and updated <= cutoff:
                expired = True
        if expired:
            try:
                path.unlink()
                removed += 1
            except OSError:
                continue
    if removed:
        storage.fsync_dir(rejected)
    return removed


def _save_manifest_from_zip(
    zip_path: Path, manifests_dir: Path, fallback_batch_id: str | None = None
) -> bool:
    """Salva o manifesto original em `manifests/<batch_id>.json` (0600), sem áudio."""
    batch_id: str | None = None
    raw: bytes | None = None
    try:
        with zipfile.ZipFile(zip_path) as zf:
            info = zf.getinfo("manifest.json")
            if info.file_size < 0 or info.file_size > storage.MAX_MANIFEST_BYTES:
                raise ValueError("manifest_too_large")
            raw = zf.read(info)
            if len(raw) > storage.MAX_MANIFEST_BYTES:
                raise ValueError("manifest_too_large")
        obj = json.loads(raw.decode("utf-8"))
        if isinstance(obj, dict) and isinstance(obj.get("batch_id"), str):
            batch_id = obj["batch_id"]
    except Exception:  # noqa: BLE001 - áudio ainda é removido mesmo com ZIP/manifesto corrompido
        raw = None
    if raw is None:
        return False
    if not isinstance(batch_id, str) or _UUID4.fullmatch(batch_id) is None:
        if isinstance(fallback_batch_id, str) and _UUID4.fullmatch(fallback_batch_id):
            batch_id = fallback_batch_id
        else:
            return False
    target = manifests_dir / f"{batch_id}.json"
    if target.exists():
        return False
    temp = manifests_dir / f".{batch_id}.{secrets.token_hex(4)}.tmp"
    try:
        fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, target)
        storage.fsync_dir(manifests_dir)
        return True
    except Exception:
        with contextlib.suppress(OSError):
            temp.unlink()
        raise


def cleanup_tombstones(
    data_dir: Path,
    now: datetime,
    conn: sqlite3.Connection,
    *,
    retention: timedelta = TOMBSTONE_RETENTION,
) -> dict[str, int]:
    cutoff = now - retention
    deleted_dir = data_dir / "deleted"
    expired_ids: set[str] = set()
    rows = conn.execute(
        "SELECT batch_id, deleted_at, updated_at FROM batches WHERE state='deleted'"
    ).fetchall()
    for row in rows:
        stamp = _db_time(row["deleted_at"]) or _db_time(row["updated_at"])
        if stamp is not None and stamp <= cutoff:
            expired_ids.add(row["batch_id"])
    if deleted_dir.is_dir():
        for path in deleted_dir.glob("*.json"):
            if not path.is_file():
                continue
            batch_id = path.stem
            expired = batch_id in expired_ids
            if not expired:
                try:
                    obj = json.loads(path.read_text(encoding="utf-8"))
                    stamp = _db_time(obj.get("deleted_at") if isinstance(obj, dict) else None)
                    if stamp is not None and stamp <= cutoff:
                        expired = True
                except (OSError, ValueError):
                    pass
            if not expired:
                mtime = _safe_mtime(path)
                if mtime is not None and mtime <= cutoff:
                    expired = True
            if expired:
                expired_ids.add(batch_id)
    files_removed = 0
    batches_removed = 0
    hashes_removed = 0
    for batch_id in sorted(expired_ids):
        tomb = deleted_dir / f"{batch_id}.json"
        if tomb.is_file():
            try:
                tomb.unlink()
                files_removed += 1
            except OSError:
                pass
        row = conn.execute("SELECT state FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
        if row is not None and row["state"] == "deleted":
            cur = conn.execute("DELETE FROM deleted_clip_hashes WHERE batch_id=?", (batch_id,))
            hashes_removed += max(cur.rowcount, 0)
            conn.execute("DELETE FROM clips WHERE batch_id=?", (batch_id,))
            cur2 = conn.execute("DELETE FROM batches WHERE batch_id=? AND state='deleted'", (batch_id,))
            batches_removed += max(cur2.rowcount, 0)
    if expired_ids:
        conn.commit()
        if files_removed:
            storage.fsync_dir(deleted_dir)
    return {"tombstones_removed": files_removed, "deleted_batches_expired": batches_removed, "hashes_removed": hashes_removed}


def _remove_snapshot_zips(
    snap_dir: Path,
    manifests_dir: Path,
    conn: sqlite3.Connection,
) -> tuple[int, int]:
    """Remove áudio ZIP de um snapshot, preservando seus metadados e permissões."""
    batches_dir = snap_dir / "batches"
    if not batches_dir.is_dir():
        return 0, 0
    zips = sorted(batches_dir.glob("*.zip"))
    if not zips:
        return 0, 0
    stored_modes: list[tuple[Path, int]] = []
    for directory in (snap_dir, batches_dir):
        try:
            mode = stat.S_IMODE(directory.stat().st_mode)
        except OSError:
            continue
        stored_modes.append((directory, mode))
        if (mode & 0o200) == 0:
            with contextlib.suppress(OSError):
                os.chmod(directory, mode | 0o700)
    removed = 0
    manifests_saved = 0
    try:
        for zpath in zips:
            batch_id = zpath.stem if _UUID4.fullmatch(zpath.stem) else None
            row = conn.execute(
                "SELECT batch_id FROM batches WHERE storage_id=? OR batch_id=? LIMIT 1",
                (zpath.stem, zpath.stem),
            ).fetchone()
            if row is not None:
                batch_id = row["batch_id"]
            try:
                if _save_manifest_from_zip(zpath, manifests_dir, batch_id):
                    manifests_saved += 1
            except OSError:
                pass
            try:
                zpath.unlink()
                removed += 1
            except OSError:
                continue
    finally:
        for directory, mode in reversed(stored_modes):
            with contextlib.suppress(OSError):
                os.chmod(directory, mode)
    if removed:
        storage.fsync_dir(batches_dir)
    return removed, manifests_saved


def cleanup_post_pilot(
    data_dir: Path,
    now: datetime,
    pilot_ended_at: str | datetime,
    conn: sqlite3.Connection,
    *,
    retention: timedelta = POST_PILOT_AUDIO_RETENTION,
) -> dict[str, Any]:
    ended = parse_datetime(pilot_ended_at)
    cutoff = ended + retention
    result: dict[str, Any] = {
        "post_pilot_purged": False,
        "pilot_ended_at": _iso(ended),
        "post_pilot_cutoff": _iso(cutoff),
        "approved_audio_removed": 0,
        "snapshot_audio_removed": 0,
        "manifests_saved": 0,
    }
    if now < cutoff:
        return result
    manifests_dir = data_dir / "manifests"
    approved_dir = data_dir / "approved"
    if approved_dir.is_dir():
        for zpath in sorted(approved_dir.glob("*.zip")):
            if not zpath.is_file():
                continue
            row = conn.execute(
                "SELECT batch_id FROM batches WHERE storage_id=? AND state='approved'",
                (zpath.stem,),
            ).fetchone()
            batch_id = row["batch_id"] if row is not None else None
            try:
                if _save_manifest_from_zip(zpath, manifests_dir, batch_id):
                    result["manifests_saved"] += 1
            except OSError:
                pass
            try:
                zpath.unlink()
                result["approved_audio_removed"] += 1
            except OSError:
                continue
        if result["approved_audio_removed"]:
            storage.fsync_dir(approved_dir)
    snapshots_dir = data_dir / "snapshots"
    if snapshots_dir.is_dir():
        for snap in sorted(snapshots_dir.iterdir()):
            if not snap.is_dir() or snap.name.startswith("."):
                continue
            removed, saved = _remove_snapshot_zips(snap, manifests_dir, conn)
            result["snapshot_audio_removed"] += removed
            result["manifests_saved"] += saved
    result["post_pilot_purged"] = True
    return result


def run_cleanup(
    data_dir: str | os.PathLike[str] | None = None,
    *,
    now: str | datetime | None = None,
    pilot_ended_at: str | datetime | None = None,
    incoming_max_age: timedelta = INCOMING_MAX_AGE,
    rejected_retention: timedelta = REJECTED_RETENTION,
    tombstone_retention: timedelta = TOMBSTONE_RETENTION,
    post_pilot_retention: timedelta = POST_PILOT_AUDIO_RETENTION,
) -> dict[str, Any]:
    """Executa todas as fases de retenção e devolve contagens sem dados privados."""
    root = storage.resolve_data_dir(data_dir)
    current = parse_datetime(now) if now is not None else datetime.now(timezone.utc).replace(microsecond=0)
    parsed_pilot = parse_datetime(pilot_ended_at) if pilot_ended_at is not None else None
    storage.ensure_layout(root)
    summary: dict[str, Any] = {
        "incoming_removed": 0,
        "rejected_removed": 0,
        "tombstones_removed": 0,
        "deleted_batches_expired": 0,
        "tombstone_hashes_removed": 0,
        "manifests_saved": 0,
        "approved_audio_removed": 0,
        "snapshot_audio_removed": 0,
        "post_pilot_purged": False,
        "pilot_ended_at": None,
        "post_pilot_cutoff": None,
    }
    summary["incoming_removed"] = cleanup_incoming(root, current, max_age=incoming_max_age)
    conn = storage.connect(root)
    try:
        summary["rejected_removed"] = cleanup_rejected(
            root, current, conn, retention=rejected_retention
        )
        tomb = cleanup_tombstones(root, current, conn, retention=tombstone_retention)
        summary["tombstones_removed"] = tomb["tombstones_removed"]
        summary["deleted_batches_expired"] = tomb["deleted_batches_expired"]
        summary["tombstone_hashes_removed"] = tomb["hashes_removed"]
        if parsed_pilot is not None:
            post = cleanup_post_pilot(
                root,
                current,
                parsed_pilot,
                conn,
                retention=post_pilot_retention,
            )
            summary["post_pilot_purged"] = post["post_pilot_purged"]
            summary["pilot_ended_at"] = post["pilot_ended_at"]
            summary["post_pilot_cutoff"] = post["post_pilot_cutoff"]
            summary["approved_audio_removed"] = post["approved_audio_removed"]
            summary["snapshot_audio_removed"] = post["snapshot_audio_removed"]
            summary["manifests_saved"] = post["manifests_saved"]
    finally:
        conn.close()
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Limpeza/retenção do piloto de voz")
    parser.add_argument("--data-dir", default=None, help="$LUME_VOICE_DATA (fora do repo)")
    parser.add_argument(
        "--pilot-ended-at",
        default=None,
        help="data de fim do piloto (AAAA-MM-DD ou ISO UTC); padrão: $LUME_VOICE_PILOT_ENDED_AT",
    )
    parser.add_argument("--now", default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    pilot_ended = args.pilot_ended_at if args.pilot_ended_at is not None else (
        os.environ.get("LUME_VOICE_PILOT_ENDED_AT") or None
    )
    try:
        summary = run_cleanup(args.data_dir, now=args.now, pilot_ended_at=pilot_ended)
    except (CleanupError, ValueError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, separators=(",", ":"), sort_keys=True, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
