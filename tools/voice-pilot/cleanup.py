#!/usr/bin/env python3
"""Rotina diária de retenção do piloto de voz "oi, lume" (ADR 0035 §10).

Promete e aplica:
  - `incoming/` órfãos com mais de 24 h: remove `.part` (ou qualquer arquivo);
  - `quarantine/` sem moderação há mais de 30 dias: marca `rejected` com
    `reason='quarantine_expired'`, remove o ZIP/áudio e mantém registro/hashes;
  - `rejected/` com mais de 7 dias: remove o ZIP (metadados/hashes ficam no banco);
  - tombstones (`deleted/` + linhas `deleted` do banco) com mais de 2 anos (730 dias):
    remove JSON, hashes de tombstone (`deleted_clip_hashes`) e a linha/`clips` do lote;
  - após `pilot_ended_at + 90 dias`: remove qualquer áudio ainda em `quarantine/`,
    remove o áudio de `approved/` e os ZIPs de `snapshots/<versão>/batches/`,
    salva manifestos técnicos pseudonimizados, sem dados pessoais diretos (nome,
    e-mail, conta, localização, IP), em `manifests/`, anonimiza no SQLite as linhas
    `approved`/snapshot e preserva índices/hashes/metadados imutáveis;
  - após `pilot_ended_at + 2 anos`: remove manifestos sanitizados, diretórios de
    snapshot (metadados/índices), linhas de `snapshots` e hashes de lotes não
    `deleted` (tombstones seguem o prazo próprio de 2 anos desde a exclusão).

`pilot_ended_at` vem de `--pilot-ended-at` ou `LUME_VOICE_PILOT_ENDED_AT` (data
`AAAA-MM-DD` ou ISO UTC). Sem essa data, a fase pós-piloto é ignorada (não apaga
áudio aprovado/snapshot/quarentena por engano). O comando deve rodar via
cron/systemd timer diário com o usuário do serviço (`$LUME_VOICE_DATA` fora do git).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import stat
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import storage  # noqa: E402
import validate  # noqa: E402

INCOMING_MAX_AGE = timedelta(hours=24)
REJECTED_RETENTION = timedelta(days=7)
QUARANTINE_RETENTION = timedelta(days=30)
TOMBSTONE_RETENTION = timedelta(days=730)  # 2 anos
POST_PILOT_AUDIO_RETENTION = timedelta(days=90)
POST_PILOT_METADATA_YEARS = 2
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


def _add_years(dt: datetime, years: int) -> datetime:
    try:
        return dt.replace(year=dt.year + years)
    except ValueError:  # 29 de fevereiro -> 28 de fevereiro
        return dt.replace(year=dt.year + years, day=28)


def _remove_tree(path: Path) -> None:
    if not path.exists():
        return
    for current, dirs, _files in os.walk(path):
        with contextlib.suppress(OSError):
            os.chmod(current, 0o700)
        for name in dirs:
            with contextlib.suppress(OSError):
                os.chmod(Path(current) / name, 0o700)
    shutil.rmtree(path)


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


def _batch_clip_hashes(conn: sqlite3.Connection, batch_id: str, zip_path: Path) -> list[str]:
    """SHAs dos clipes (tabela `clips` + manifesto do ZIP, se existir) para dedupe."""
    hashes = [
        row["sha256"]
        for row in conn.execute(
            "SELECT sha256 FROM clips WHERE batch_id=? ORDER BY rowid", (batch_id,)
        ).fetchall()
    ]
    if zip_path.is_file():
        hashes.extend(_manifest_clip_hashes(zip_path))
    return hashes


def _anonymize_batch_row(
    conn: sqlite3.Connection, batch_id: str, state: str, extra_set: str = ""
) -> int:
    """Limpa install/sessão/aparelho da linha preservando batch_id/hashes/consent/estado."""
    cur = conn.execute(
        f"""
        UPDATE batches
        SET install_id='', session_id='', device_model=NULL, android_api=NULL{extra_set}
        WHERE batch_id=? AND state=? AND (
            install_id<>'' OR session_id<>'' OR device_model IS NOT NULL OR android_api IS NOT NULL
        )
        """,
        (batch_id, state),
    )
    return max(cur.rowcount, 0)


def cleanup_rejected(
    data_dir: Path,
    now: datetime,
    conn: sqlite3.Connection,
    *,
    retention: timedelta = REJECTED_RETENTION,
) -> dict[str, int]:
    """Rejeitados >7d: remove ZIP, anonimiza linha, indexa SHAs e apaga `clips`."""
    cutoff = now - retention
    rejected = data_dir / "rejected"
    now_iso = _iso(now)
    rows = conn.execute("SELECT * FROM batches WHERE state='rejected'").fetchall()
    removed = 0
    anonymized = 0
    changed = False
    for row in rows:
        zip_path = storage.batch_zip_path(data_dir, "rejected", row["storage_id"])
        stamps = [_db_time(row["updated_at"])]
        if zip_path.is_file():
            mtime = _safe_mtime(zip_path)
            if mtime is not None:
                stamps.append(mtime)
        if not any(stamp is not None and stamp <= cutoff for stamp in stamps):
            continue
        hashes = _batch_clip_hashes(conn, row["batch_id"], zip_path)
        if zip_path.is_file():
            try:
                zip_path.unlink()
                removed += 1
                changed = True
            except OSError:
                pass
        _index_quarantine_hashes(conn, row["batch_id"], hashes, now_iso)
        cur_clips = conn.execute("DELETE FROM clips WHERE batch_id=?", (row["batch_id"],))
        anonymized += _anonymize_batch_row(conn, row["batch_id"], "rejected")
        if cur_clips.rowcount or hashes:
            changed = True
    # Arquivos órfãos em rejected/ com >7d (sem linha em batches).
    if rejected.is_dir():
        remaining = {
            r["storage_id"]
            for r in conn.execute("SELECT storage_id FROM batches WHERE state='rejected'").fetchall()
        }
        for path in sorted(rejected.glob("*.zip")):
            if not path.is_file() or path.stem in remaining:
                continue
            mtime = _safe_mtime(path)
            if mtime is not None and mtime <= cutoff:
                try:
                    path.unlink()
                    removed += 1
                    changed = True
                except OSError:
                    continue
    if removed and rejected.is_dir():
        storage.fsync_dir(rejected)
    if changed or anonymized:
        conn.commit()
    return {"rejected_removed": removed, "rejected_anonymized": anonymized}


def _manifest_clip_hashes(zip_path: Path) -> list[str]:
    """Hashes dos clipes do manifesto (para dedupe mesmo se a quarentena não foi validada)."""
    try:
        if not zip_path.is_file() or zip_path.stat().st_size > storage.MAX_ZIP_BYTES:
            return []
        manifest = validate.read_manifest_from_zip(zip_path.read_bytes())
        hashes = [clip["sha256"] for clip in manifest["clips"]]
        if manifest.get("ambient") is not None:
            hashes.append(manifest["ambient"]["sha256"])
        return hashes
    except Exception:  # noqa: BLE001 - hash é melhor esforço; o registro/zip_sha fica sempre
        return []


def _index_quarantine_hashes(
    conn: sqlite3.Connection, batch_id: str, hashes: list[str], now_iso: str
) -> None:
    for digest in hashes:
        conn.execute(
            "INSERT OR IGNORE INTO deleted_clip_hashes (sha256, batch_id, deleted_at) VALUES (?, ?, ?)",
            (digest, batch_id, now_iso),
        )


def cleanup_quarantine(
    data_dir: Path,
    now: datetime,
    conn: sqlite3.Connection,
    *,
    retention: timedelta = QUARANTINE_RETENTION,
) -> dict[str, int]:
    """Quarentena sem moderação > 30 dias: rejected (quarantine_expired), sem ZIP, com hashes."""
    cutoff = now - retention
    quarantine = data_dir / "quarantine"
    rows = conn.execute("SELECT * FROM batches WHERE state='quarantine'").fetchall()
    expired: list[sqlite3.Row] = []
    for row in rows:
        src = storage.batch_zip_path(data_dir, "quarantine", row["storage_id"])
        stamps = [_db_time(row["received_at"]), _db_time(row["updated_at"])]
        if src.is_file():
            mtime = _safe_mtime(src)
            if mtime is not None:
                stamps.append(mtime)
        if any(stamp is not None and stamp <= cutoff for stamp in stamps):
            expired.append(row)
    removed_names: set[str] = set()
    audio_removed = 0
    for row in expired:
        src = storage.batch_zip_path(data_dir, "quarantine", row["storage_id"])
        hashes = _batch_clip_hashes(conn, row["batch_id"], src)
        if src.is_file():
            try:
                src.unlink()
                removed_names.add(src.name)
                audio_removed += 1
            except OSError:
                pass
        _index_quarantine_hashes(conn, row["batch_id"], hashes, _iso(now))
        conn.execute("DELETE FROM clips WHERE batch_id=?", (row["batch_id"],))
        conn.execute(
            """
            UPDATE batches
            SET state='rejected', reason='quarantine_expired',
                install_id='', session_id='', device_model=NULL, android_api=NULL
            WHERE batch_id=? AND state='quarantine'
            """,
            (row["batch_id"],),
        )
    remaining = conn.execute("SELECT storage_id FROM batches WHERE state='quarantine'").fetchall()
    remaining_names = {f"{r['storage_id']}.zip" for r in remaining}
    if quarantine.is_dir():
        for path in sorted(quarantine.iterdir()):
            if not path.is_file() or path.name in removed_names or path.name in remaining_names:
                continue
            mtime = _safe_mtime(path)
            if mtime is not None and mtime <= cutoff:
                try:
                    path.unlink()
                    removed_names.add(path.name)
                    audio_removed += 1
                except OSError:
                    continue
    if expired or audio_removed:
        conn.commit()
    if audio_removed and quarantine.is_dir():
        storage.fsync_dir(quarantine)
    return {"quarantine_rejected": len(expired), "quarantine_audio_removed": audio_removed}


def sanitize_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Manifesto técnico pseudonimizado: remove install/session/device e consentimento direto.

    Mantém schema_version, batch_id, app, wake_model, capture, clips/ambient
    (métricas/hashes) e consent apenas com version/license.
    """
    out: dict[str, Any] = {}
    for key in ("schema_version", "batch_id"):
        if key in manifest:
            out[key] = manifest[key]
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


def _sanitized_manifest_bytes(manifest: dict[str, Any]) -> bytes:
    return (
        json.dumps(manifest, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
    ).encode("utf-8")


def _write_manifest_atomic(target: Path, data: bytes) -> None:
    directory = target.parent
    temp = directory / f".{target.name}.{secrets.token_hex(4)}.tmp"
    try:
        fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, target)
        with contextlib.suppress(OSError):
            os.chmod(target, 0o600)
        storage.fsync_dir(directory)
    except Exception:
        with contextlib.suppress(OSError):
            temp.unlink()
        raise


def _save_manifest_from_zip(
    zip_path: Path, manifests_dir: Path, fallback_batch_id: str | None = None
) -> bool:
    """Salva manifesto técnico pseudonimizado, sem dados pessoais diretos (nome, e-mail, conta, localização, IP).

    Arquivo `manifests/<batch_id>.json` (0600), sem áudio/install/session/device e
    consentimento reduzido a version/license.
    """
    batch_id: str | None = None
    obj: Any = None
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
        obj = None
    if not isinstance(obj, dict):
        return False
    if not isinstance(batch_id, str) or _UUID4.fullmatch(batch_id) is None:
        if isinstance(fallback_batch_id, str) and _UUID4.fullmatch(fallback_batch_id):
            batch_id = fallback_batch_id
        else:
            return False
    sanitized = sanitize_manifest(obj)
    if sanitized.get("batch_id") != batch_id:
        sanitized["batch_id"] = batch_id
    data = _sanitized_manifest_bytes(sanitized)
    target = manifests_dir / f"{batch_id}.json"
    try:
        if target.is_file() and target.read_bytes() == data:
            return False
    except OSError:
        pass
    _write_manifest_atomic(target, data)
    return True


def _sanitize_existing_manifests(manifests_dir: Path) -> int:
    """Garante que manifestos já gravados (inclusive de versões anteriores) fiquem sanitizados."""
    if not manifests_dir.is_dir():
        return 0
    updated = 0
    for path in sorted(manifests_dir.glob("*.json")):
        if not path.is_file():
            continue
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(obj, dict):
            continue
        sanitized = sanitize_manifest(obj)
        batch_id = sanitized.get("batch_id")
        if not isinstance(batch_id, str) or _UUID4.fullmatch(batch_id) is None:
            if _UUID4.fullmatch(path.stem) is None:
                continue
            sanitized["batch_id"] = path.stem
        data = _sanitized_manifest_bytes(sanitized)
        try:
            if path.read_bytes() == data:
                continue
            _write_manifest_atomic(path, data)
            updated += 1
        except OSError:
            continue
    return updated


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
        "post_pilot_quarantine_rejected": 0,
        "post_pilot_quarantine_audio_removed": 0,
        "post_pilot_rejected_audio_removed": 0,
        "approved_audio_removed": 0,
        "snapshot_audio_removed": 0,
        "manifests_saved": 0,
        "approved_metadata_anonymized": 0,
        "metadata_anonymized": 0,
    }
    if now < cutoff:
        return result
    manifests_dir = data_dir / "manifests"
    # (1) Qualquer áudio ainda em quarentena é apagado após 90d do fim do piloto.
    quarantine_dir = data_dir / "quarantine"
    q_audio_removed = 0
    q_rows = conn.execute("SELECT * FROM batches WHERE state='quarantine'").fetchall()
    seen_q_names: set[str] = set()
    for row in q_rows:
        src = storage.batch_zip_path(data_dir, "quarantine", row["storage_id"])
        hashes = _batch_clip_hashes(conn, row["batch_id"], src)
        if src.is_file():
            try:
                src.unlink()
                seen_q_names.add(src.name)
                q_audio_removed += 1
            except OSError:
                pass
        _index_quarantine_hashes(conn, row["batch_id"], hashes, _iso(now))
        conn.execute("DELETE FROM clips WHERE batch_id=?", (row["batch_id"],))
        conn.execute(
            """
            UPDATE batches
            SET state='rejected', reason='quarantine_expired',
                install_id='', session_id='', device_model=NULL, android_api=NULL
            WHERE batch_id=? AND state='quarantine'
            """,
            (row["batch_id"],),
        )
    if quarantine_dir.is_dir():
        for qpath in sorted(quarantine_dir.iterdir()):
            if not qpath.is_file() or qpath.name in seen_q_names:
                continue
            try:
                qpath.unlink()
                q_audio_removed += 1
            except OSError:
                continue
    if q_audio_removed and quarantine_dir.is_dir():
        storage.fsync_dir(quarantine_dir)
    result["post_pilot_quarantine_audio_removed"] = q_audio_removed
    result["post_pilot_quarantine_rejected"] = len(q_rows)
    if q_audio_removed or q_rows:
        conn.commit()

    # Todo áudio restante de rejected também cumpre o prazo máximo pós-piloto+90d.
    rejected_dir = data_dir / "rejected"
    rej_audio_removed = 0
    for row in conn.execute("SELECT * FROM batches WHERE state='rejected'").fetchall():
        zpath = storage.batch_zip_path(data_dir, "rejected", row["storage_id"])
        hashes = _batch_clip_hashes(conn, row["batch_id"], zpath)
        if zpath.is_file():
            try:
                zpath.unlink()
                rej_audio_removed += 1
            except OSError:
                pass
        _index_quarantine_hashes(conn, row["batch_id"], hashes, _iso(now))
        conn.execute("DELETE FROM clips WHERE batch_id=?", (row["batch_id"],))
    if rejected_dir.is_dir():
        for rpath in sorted(rejected_dir.iterdir()):
            if not rpath.is_file():
                continue
            try:
                rpath.unlink()
                rej_audio_removed += 1
            except OSError:
                continue
        if rej_audio_removed:
            storage.fsync_dir(rejected_dir)
    result["post_pilot_rejected_audio_removed"] = rej_audio_removed
    if rej_audio_removed:
        conn.commit()

    # (2) Approved: salva manifesto sanitizado e apaga o ZIP/áudio.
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

    # (3) Snapshots: remove batches/*.zip; metadados imutáveis permanecem até 2 anos.
    snapshots_dir = data_dir / "snapshots"
    if snapshots_dir.is_dir():
        for snap in sorted(snapshots_dir.iterdir()):
            if not snap.is_dir() or snap.name.startswith("."):
                continue
            removed, saved = _remove_snapshot_zips(snap, manifests_dir, conn)
            result["snapshot_audio_removed"] += removed
            result["manifests_saved"] += saved

    # Manifestos já existentes (inclusive legados) também ficam sanitizados.
    result["manifests_saved"] += _sanitize_existing_manifests(manifests_dir)

    # (4) Anonimiza todas as linhas não deleted (approved/snapshot, rejected e
    # quarantine_expired), preservando batch_id, hashes, timestamps,
    # consent_version/license, snapshot_id, estado e motivo.
    cur_approved = conn.execute(
        """
        UPDATE batches
        SET install_id='', session_id='', device_model=NULL, android_api=NULL
        WHERE state='approved' AND (
            install_id<>'' OR session_id<>'' OR device_model IS NOT NULL OR android_api IS NOT NULL
        )
        """
    )
    cur_rest = conn.execute(
        """
        UPDATE batches
        SET install_id='', session_id='', device_model=NULL, android_api=NULL
        WHERE state <> 'deleted' AND state <> 'approved' AND (
            install_id<>'' OR session_id<>'' OR device_model IS NOT NULL OR android_api IS NOT NULL
        )
        """
    )
    approved_anonymized = max(cur_approved.rowcount, 0)
    total_anonymized = approved_anonymized + max(cur_rest.rowcount, 0)
    result["approved_metadata_anonymized"] = approved_anonymized
    result["metadata_anonymized"] = total_anonymized
    if total_anonymized:
        conn.commit()
    result["post_pilot_purged"] = True
    return result


def cleanup_metadata_expiry(
    data_dir: Path,
    now: datetime,
    pilot_ended_at: str | datetime,
    conn: sqlite3.Connection,
    *,
    years: int = POST_PILOT_METADATA_YEARS,
) -> dict[str, Any]:
    """Após pilot_ended_at + 2 anos: remove manifestos, snapshots (metadados) e hashes."""
    ended = parse_datetime(pilot_ended_at)
    cutoff = _add_years(ended, years)
    result: dict[str, Any] = {
        "metadata_expired": False,
        "metadata_cutoff": _iso(cutoff),
        "manifests_removed": 0,
        "snapshot_metadata_removed": 0,
        "snapshots_db_removed": 0,
        "metadata_batches_removed": 0,
        "metadata_clips_removed": 0,
        "metadata_clip_hashes_removed": 0,
    }
    if now < cutoff:
        return result
    result["metadata_expired"] = True
    manifests_dir = data_dir / "manifests"
    if manifests_dir.is_dir():
        removed = 0
        for path in sorted(manifests_dir.iterdir()):
            try:
                if path.is_dir():
                    _remove_tree(path)
                    removed += 1
                else:
                    path.unlink()
                    removed += 1
            except OSError:
                continue
        if removed:
            storage.fsync_dir(manifests_dir)
        result["manifests_removed"] = removed
    snapshots_dir = data_dir / "snapshots"
    if snapshots_dir.is_dir():
        removed = 0
        for entry in sorted(snapshots_dir.iterdir()):
            try:
                if entry.is_dir():
                    _remove_tree(entry)
                    removed += 1
                elif entry.is_file():
                    entry.unlink()
                    removed += 1
            except OSError:
                continue
        if removed:
            storage.fsync_dir(snapshots_dir)
        result["snapshot_metadata_removed"] = removed
    cur_snap = conn.execute("DELETE FROM snapshots")
    result["snapshots_db_removed"] = max(cur_snap.rowcount, 0)
    states = ("approved", "rejected", "quarantine")
    placeholders = ",".join("?" for _ in states)
    cur_hashes = conn.execute(
        f"DELETE FROM deleted_clip_hashes WHERE batch_id IN (SELECT batch_id FROM batches WHERE state IN ({placeholders}))",
        states,
    )
    result["metadata_clip_hashes_removed"] = max(cur_hashes.rowcount, 0)
    cur_clips = conn.execute(
        f"DELETE FROM clips WHERE batch_id IN (SELECT batch_id FROM batches WHERE state IN ({placeholders}))",
        states,
    )
    result["metadata_clips_removed"] = max(cur_clips.rowcount, 0)
    cur_batches = conn.execute(
        f"DELETE FROM batches WHERE state IN ({placeholders})", states
    )
    result["metadata_batches_removed"] = max(cur_batches.rowcount, 0)
    conn.commit()
    return result


def run_cleanup(
    data_dir: str | os.PathLike[str] | None = None,
    *,
    now: str | datetime | None = None,
    pilot_ended_at: str | datetime | None = None,
    incoming_max_age: timedelta = INCOMING_MAX_AGE,
    rejected_retention: timedelta = REJECTED_RETENTION,
    quarantine_retention: timedelta = QUARANTINE_RETENTION,
    tombstone_retention: timedelta = TOMBSTONE_RETENTION,
    post_pilot_retention: timedelta = POST_PILOT_AUDIO_RETENTION,
    metadata_retention_years: int = POST_PILOT_METADATA_YEARS,
) -> dict[str, Any]:
    """Executa todas as fases de retenção e devolve contagens sem dados privados."""
    root = storage.resolve_data_dir(data_dir)
    current = parse_datetime(now) if now is not None else datetime.now(timezone.utc).replace(microsecond=0)
    parsed_pilot = parse_datetime(pilot_ended_at) if pilot_ended_at is not None else None
    storage.ensure_layout(root)
    summary: dict[str, Any] = {
        "incoming_removed": 0,
        "quarantine_rejected": 0,
        "quarantine_audio_removed": 0,
        "rejected_removed": 0,
        "rejected_anonymized": 0,
        "tombstones_removed": 0,
        "deleted_batches_expired": 0,
        "tombstone_hashes_removed": 0,
        "manifests_saved": 0,
        "approved_audio_removed": 0,
        "snapshot_audio_removed": 0,
        "post_pilot_quarantine_rejected": 0,
        "post_pilot_quarantine_audio_removed": 0,
        "post_pilot_rejected_audio_removed": 0,
        "approved_metadata_anonymized": 0,
        "metadata_anonymized": 0,
        "post_pilot_purged": False,
        "pilot_ended_at": None,
        "post_pilot_cutoff": None,
        "metadata_expired": False,
        "metadata_cutoff": None,
        "manifests_removed": 0,
        "snapshot_metadata_removed": 0,
        "snapshots_db_removed": 0,
        "metadata_batches_removed": 0,
        "metadata_clips_removed": 0,
        "metadata_clip_hashes_removed": 0,
    }
    summary["incoming_removed"] = cleanup_incoming(root, current, max_age=incoming_max_age)
    conn = storage.connect(root)
    try:
        quarantine = cleanup_quarantine(
            root, current, conn, retention=quarantine_retention
        )
        summary["quarantine_rejected"] = quarantine["quarantine_rejected"]
        summary["quarantine_audio_removed"] = quarantine["quarantine_audio_removed"]
        rejected = cleanup_rejected(
            root, current, conn, retention=rejected_retention
        )
        summary["rejected_removed"] = rejected["rejected_removed"]
        summary["rejected_anonymized"] = rejected["rejected_anonymized"]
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
            summary["post_pilot_quarantine_rejected"] = post["post_pilot_quarantine_rejected"]
            summary["post_pilot_quarantine_audio_removed"] = post["post_pilot_quarantine_audio_removed"]
            summary["post_pilot_rejected_audio_removed"] = post["post_pilot_rejected_audio_removed"]
            summary["approved_metadata_anonymized"] = post["approved_metadata_anonymized"]
            summary["metadata_anonymized"] = post["metadata_anonymized"]
            meta = cleanup_metadata_expiry(
                root,
                current,
                parsed_pilot,
                conn,
                years=metadata_retention_years,
            )
            summary["metadata_expired"] = meta["metadata_expired"]
            summary["metadata_cutoff"] = meta["metadata_cutoff"]
            summary["manifests_removed"] = meta["manifests_removed"]
            summary["snapshot_metadata_removed"] = meta["snapshot_metadata_removed"]
            summary["snapshots_db_removed"] = meta["snapshots_db_removed"]
            summary["metadata_batches_removed"] = meta["metadata_batches_removed"]
            summary["metadata_clips_removed"] = meta["metadata_clips_removed"]
            summary["metadata_clip_hashes_removed"] = meta["metadata_clip_hashes_removed"]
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
