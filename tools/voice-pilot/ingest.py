#!/usr/bin/env python3
"""Ingestão, validação estrutural, dedupe e fila de moderação (ADR 0035 §9).

Uso típico:
    python3 tools/voice-pilot/ingest.py --data-dir "$LUME_VOICE_DATA" run
    python3 tools/voice-pilot/ingest.py --data-dir "$LUME_VOICE_DATA" queue
    python3 tools/voice-pilot/ingest.py --data-dir "$LUME_VOICE_DATA" approve <batch_id>
    python3 tools/voice-pilot/ingest.py --data-dir "$LUME_VOICE_DATA" reject <batch_id> --reason <slug>

O ASR local é opcional e fica desligado por padrão (sem `--asr-cmd` e sem
`LUME_VOICE_ASR_CMD`). Quando ligado, o comando recebe o caminho de um WAV
temporário e pode imprimir o texto reconhecido; só um sinalizador curto é
gravado (nunca a transcrição, nunca o áudio).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import storage  # noqa: E402
import validate  # noqa: E402

_REASON = re.compile(r"^[a-z0-9_]{1,64}$")
_ASR_TIMEOUT_S = 30


def _reason_from_validation(exc: validate.ValidationError) -> str:
    return f"{exc.code.lower()}:{exc.reason}"[:120]


def _cleanup_incoming(root: Path, now_ts: float | None = None) -> int:
    """Remove `.zip.part` órfãos com mais de 24 h (crash no meio do upload)."""
    incoming = root / "incoming"
    cutoff = (now_ts if now_ts is not None else time.time()) - 86_400.0
    removed = 0
    for path in incoming.glob("*.zip.part"):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            continue
    if removed:
        storage.fsync_dir(incoming)
    return removed


def _finish_reject_tx(
    conn: sqlite3.Connection,
    root: Path,
    row: sqlite3.Row,
    reason: str,
    *,
    delete_body: bool,
    now: str,
    asr_status: str | None = None,
    asr_flags: list[str] | None = None,
) -> None:
    storage_id = row["storage_id"]
    src = storage.batch_zip_path(root, "quarantine", storage_id)
    if delete_body:
        with contextlib.suppress(FileNotFoundError):
            src.unlink()
        storage.fsync_dir(src.parent)
    elif src.exists():
        dst = storage.batch_zip_path(root, "rejected", storage_id)
        os.replace(src, dst)
        storage.fsync_dir(src.parent)
        storage.fsync_dir(dst.parent)
    conn.execute(
        """
        UPDATE batches
        SET state='rejected', validated=1, reason=?, updated_at=?,
            asr_status=COALESCE(?, asr_status), asr_flags=COALESCE(?, asr_flags)
        WHERE batch_id=?
        """,
        (
            reason,
            now,
            asr_status,
            json.dumps(asr_flags, separators=(",", ":")) if asr_flags is not None else None,
            row["batch_id"],
        ),
    )


def _reject_pending(
    root: Path,
    batch_id: str,
    reason: str,
    *,
    delete_body: bool,
    now: str | None = None,
    asr_status: str | None = None,
    asr_flags: list[str] | None = None,
) -> bool:
    stamp = now or storage.now_iso()
    conn = storage.connect(root)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
        if row is None or row["state"] != "quarantine" or row["validated"] != 0:
            conn.rollback()
            return False
        _finish_reject_tx(
            conn,
            root,
            row,
            reason,
            delete_body=delete_body,
            now=stamp,
            asr_status=asr_status,
            asr_flags=asr_flags,
        )
        conn.commit()
        return True
    except Exception:
        with contextlib.suppress(Exception):
            conn.rollback()
        raise
    finally:
        conn.close()


def _normalize_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    ascii_text = ascii_text.encode("ascii", "ignore").decode("ascii").lower()
    words = re.findall(r"[a-z0-9]+", ascii_text)
    return " ".join(words)


def _asr_flags_for(manifest: dict[str, Any], transcripts: dict[str, str]) -> list[str]:
    flags: set[str] = set()
    records = list(manifest["clips"])
    if manifest.get("ambient") is not None:
        records.append(manifest["ambient"])
    for rec in records:
        clip_id = rec["id"]
        text = transcripts.get(clip_id)
        if text is None:
            continue
        normalized = _normalize_text(text)
        if rec["kind"] == "positive":
            expected = validate.PHRASE_TEXT["oi_lume"]
            if expected not in normalized:
                flags.add(f"{clip_id}_positive_missing_phrase")
        elif rec["kind"] == "negative":
            if "oi lume" in normalized:
                flags.add(f"{clip_id}_negative_looks_positive")
            expected = validate.PHRASE_TEXT[rec["phrase_id"]]
            if expected not in normalized:
                flags.add(f"{clip_id}_negative_mismatch")
        else:
            if len(normalized.split()) >= 3:
                flags.add("ambient_speech_suspected")
    return sorted(flags)


def _run_asr(
    asr_cmd: str, zip_bytes: bytes, manifest: dict[str, Any]
) -> tuple[str, list[str]]:
    """Roda ASR local opcional (sem nuvem, sem shell, WAVs temporários 0600)."""
    records = list(manifest["clips"])
    if manifest.get("ambient") is not None:
        records.append(manifest["ambient"])
    flags: set[str] = set()
    transcripts: dict[str, str] = {}
    successes = 0
    failures = 0
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except (zipfile.BadZipFile, OSError):
        return "error", ["asr_zip_unreadable"]
    try:
        with tempfile.TemporaryDirectory(prefix="lume-voice-asr-") as tmp:
            os.chmod(tmp, 0o700)
            for rec in records:
                clip_id = rec["id"]
                wav_path = Path(tmp) / f"{clip_id}.wav"
                try:
                    raw = zf.read(rec["file"])
                except (KeyError, zipfile.BadZipFile, OSError):
                    failures += 1
                    flags.add(f"{clip_id}_asr_read_error")
                    continue
                fd = os.open(str(wav_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(raw)
                    f.flush()
                    os.fsync(f.fileno())
                env = {
                    "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                    "HOME": os.environ.get("HOME", "/nonexistent"),
                    "LANG": "C.UTF-8",
                }
                try:
                    proc = subprocess.run(
                        [asr_cmd, str(wav_path)],
                        capture_output=True,
                        timeout=_ASR_TIMEOUT_S,
                        check=False,
                        env=env,
                    )
                except subprocess.TimeoutExpired:
                    failures += 1
                    flags.add(f"{clip_id}_asr_timeout")
                    continue
                except OSError:
                    return "error", ["asr_unavailable"]
                finally:
                    with contextlib.suppress(FileNotFoundError):
                        wav_path.unlink()
                if proc.returncode != 0:
                    failures += 1
                    flags.add(f"{clip_id}_asr_error")
                    continue
                successes += 1
                out = proc.stdout[:4096].decode("utf-8", "replace")
                transcripts[clip_id] = out
    finally:
        zf.close()

    flags.update(_asr_flags_for(manifest, transcripts))
    if successes == 0 and failures > 0:
        return "error", sorted(flags)
    if failures > 0:
        return "partial", sorted(flags)
    return "done", sorted(flags)


def _process_one(
    root: Path,
    row: sqlite3.Row,
    asr_cmd: str | None,
    now: str,
) -> dict[str, Any]:
    batch_id = row["batch_id"]
    src = storage.batch_zip_path(root, "quarantine", row["storage_id"])
    if not src.is_file():
        _reject_pending(root, batch_id, "bad_zip:missing_file", delete_body=False, now=now)
        return {"batch_id": batch_id, "state": "rejected", "reason": "bad_zip:missing_file", "validated": 1}
    try:
        size = src.stat().st_size
        if size > storage.MAX_ZIP_BYTES:
            raise validate.ValidationError("TOO_LARGE", "zip")
        data = src.read_bytes()
    except OSError:
        _reject_pending(root, batch_id, "bad_zip:unreadable", delete_body=False, now=now)
        return {"batch_id": batch_id, "state": "rejected", "reason": "bad_zip:unreadable", "validated": 1}
    except validate.ValidationError as exc:
        reason = _reason_from_validation(exc)
        _reject_pending(root, batch_id, reason, delete_body=False, now=now)
        return {"batch_id": batch_id, "state": "rejected", "reason": reason, "validated": 1}

    if hashlib.sha256(data).hexdigest() != row["zip_sha256"]:
        reason = "bad_zip:zip_hash_mismatch"
        _reject_pending(root, batch_id, reason, delete_body=True, now=now)
        return {"batch_id": batch_id, "state": "rejected", "reason": reason, "validated": 1}

    try:
        result = validate.validate_zip_bytes(data)
    except validate.ValidationError as exc:
        reason = _reason_from_validation(exc)
        _reject_pending(root, batch_id, reason, delete_body=False, now=now)
        return {"batch_id": batch_id, "state": "rejected", "reason": reason, "validated": 1}

    manifest = result["manifest"]
    if manifest["batch_id"] != batch_id or manifest["session_id"] != row["session_id"]:
        reason = "bad_manifest:metadata_mismatch"
        _reject_pending(root, batch_id, reason, delete_body=True, now=now)
        return {"batch_id": batch_id, "state": "rejected", "reason": reason, "validated": 1}

    conn = storage.connect(root)
    try:
        duplicate = storage.find_duplicate(
            conn, batch_id, result["zip_sha256"], manifest, exclude_batch_id=batch_id
        )
    finally:
        conn.close()
    if duplicate is not None:
        _reject_pending(root, batch_id, duplicate, delete_body=True, now=now)
        return {"batch_id": batch_id, "state": "rejected", "reason": duplicate, "validated": 1}

    if asr_cmd:
        asr_status, asr_flags = _run_asr(asr_cmd, data, manifest)
    else:
        asr_status, asr_flags = "off", []

    clips = list(result["clips"])
    if result["ambient"] is not None:
        clips.append(result["ambient"])
    conn = storage.connect(root)
    try:
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
        if current is None or current["state"] != "quarantine" or current["validated"] != 0:
            conn.rollback()
            return {"batch_id": batch_id, "state": "skipped", "reason": None, "validated": None}
        duplicate = storage.find_duplicate(
            conn, batch_id, result["zip_sha256"], manifest, exclude_batch_id=batch_id
        )
        if duplicate is not None:
            _finish_reject_tx(
                conn,
                root,
                current,
                duplicate,
                delete_body=True,
                now=now,
                asr_status=asr_status,
                asr_flags=asr_flags,
            )
            conn.commit()
            return {"batch_id": batch_id, "state": "rejected", "reason": duplicate, "validated": 1}
        try:
            for clip in clips:
                conn.execute(
                    """
                    INSERT INTO clips (
                        sha256, batch_id, clip_id, kind, phrase_id, condition, file,
                        duration_ms, peak_dbfs, rms_dbfs, clipped_ratio, vad_speech_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        clip["sha256"],
                        batch_id,
                        clip["id"],
                        clip["kind"],
                        clip["phrase_id"],
                        clip["condition"],
                        clip["file"],
                        clip["duration_ms"],
                        clip["peak_dbfs"],
                        clip["rms_dbfs"],
                        clip["clipped_ratio"],
                        clip["vad_speech_ms"],
                    ),
                )
            conn.execute(
                """
                UPDATE batches
                SET validated=1, reason='awaiting_moderation', updated_at=?,
                    device_model=?, android_api=?, asr_status=?, asr_flags=?
                WHERE batch_id=?
                """,
                (
                    now,
                    manifest["device"]["model"],
                    manifest["device"]["android_api"],
                    asr_status,
                    json.dumps(asr_flags, separators=(",", ":")),
                    batch_id,
                ),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            conn.rollback()
            _reject_pending(
                root,
                batch_id,
                "duplicate_clip",
                delete_body=True,
                now=now,
                asr_status=asr_status,
                asr_flags=asr_flags,
            )
            return {"batch_id": batch_id, "state": "rejected", "reason": "duplicate_clip", "validated": 1}
    except Exception:
        with contextlib.suppress(Exception):
            conn.rollback()
        raise
    finally:
        conn.close()
    return {"batch_id": batch_id, "state": "quarantine", "reason": "awaiting_moderation", "validated": 1, "asr_status": asr_status}


def run_ingest(
    data_dir: str | os.PathLike[str] | None = None,
    *,
    asr_cmd: str | None = None,
    now: str | None = None,
    now_ts: float | None = None,
) -> list[dict[str, Any]]:
    """Drena lotes aguardando validação estrutural e enfileira os válidos."""
    root = storage.resolve_data_dir(data_dir)
    storage.ensure_layout(root)
    stamp = now or storage.now_iso()
    _cleanup_incoming(root, now_ts)
    conn = storage.connect(root)
    try:
        rows = conn.execute(
            "SELECT * FROM batches WHERE state='quarantine' AND validated=0 ORDER BY received_at, batch_id"
        ).fetchall()
    finally:
        conn.close()
    results: list[dict[str, Any]] = []
    for row in rows:
        results.append(_process_one(root, row, asr_cmd, stamp))
    return results


def queue_data(data_dir: str | os.PathLike[str] | None = None) -> list[dict[str, Any]]:
    """Fila de moderação: lotes estruturalmente válidos em quarentena (sem áudio)."""
    root = storage.resolve_data_dir(data_dir)
    storage.ensure_layout(root)
    conn = storage.connect(root)
    try:
        rows = conn.execute(
            """
            SELECT batch_id, session_id, device_model, android_api, received_at,
                   asr_status, asr_flags, reason
            FROM batches
            WHERE state='quarantine' AND validated=1
            ORDER BY received_at, batch_id
            """
        ).fetchall()
        queue: list[dict[str, Any]] = []
        for row in rows:
            clips = conn.execute(
                """
                SELECT clip_id, kind, phrase_id, condition, duration_ms,
                       peak_dbfs, rms_dbfs, clipped_ratio, vad_speech_ms
                FROM clips WHERE batch_id=? ORDER BY rowid
                """,
                (row["batch_id"],),
            ).fetchall()
            try:
                flags = json.loads(row["asr_flags"] or "[]")
            except ValueError:
                flags = []
            queue.append(
                {
                    "batch_id": row["batch_id"],
                    "session_id": row["session_id"],
                    "device_model": row["device_model"],
                    "android_api": row["android_api"],
                    "received_at": row["received_at"],
                    "reason": row["reason"],
                    "asr_status": row["asr_status"],
                    "asr_flags": flags if isinstance(flags, list) else [],
                    "clips": [
                        {
                            "id": c["clip_id"],
                            "kind": c["kind"],
                            "phrase_id": c["phrase_id"],
                            "condition": c["condition"],
                            "duration_ms": c["duration_ms"],
                            "peak_dbfs": c["peak_dbfs"],
                            "rms_dbfs": c["rms_dbfs"],
                            "clipped_ratio": c["clipped_ratio"],
                            "vad_speech_ms": c["vad_speech_ms"],
                        }
                        for c in clips
                    ],
                }
            )
        return queue
    finally:
        conn.close()


def moderate(
    data_dir: str | os.PathLike[str] | None,
    batch_id: str,
    decision: str,
    *,
    reason: str | None = None,
    now: str | None = None,
) -> dict[str, Any]:
    if decision not in ("approved", "rejected"):
        raise ValueError("decisao invalida")
    final_reason = (reason or ("approved" if decision == "approved" else "")).strip()
    if decision == "rejected" and not final_reason:
        raise ValueError("motivo obrigatorio ao rejeitar")
    if _REASON.fullmatch(final_reason) is None:
        raise ValueError("motivo curto invalido (use [a-z0-9_], ate 64)")
    root = storage.resolve_data_dir(data_dir)
    storage.ensure_layout(root)
    stamp = now or storage.now_iso()
    conn = storage.connect(root)
    moved_from: Path | None = None
    moved_to: Path | None = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
        if row is None or row["state"] == "deleted":
            raise storage.StorageError("NOT_FOUND", 404)
        if row["snapshot_id"] is not None:
            raise storage.StorageError("SNAPSHOTTED", 409)
        if row["state"] not in ("quarantine", "approved", "rejected"):
            raise storage.StorageError("BAD_STATE", 409)
        if row["validated"] != 1:
            raise storage.StorageError("NOT_READY", 409)
        if row["state"] == decision:
            conn.commit()
            return {"batch_id": batch_id, "state": decision, "reason": row["reason"]}
        src = storage.batch_zip_path(root, row["state"], row["storage_id"])
        if not src.is_file():
            raise storage.StorageError("BAD_STATE", 409, "missing_file")
        dst = storage.batch_zip_path(root, decision, row["storage_id"])
        os.replace(src, dst)
        moved_from, moved_to = src, dst
        storage.fsync_dir(src.parent)
        storage.fsync_dir(dst.parent)
        conn.execute(
            "UPDATE batches SET state=?, reason=?, updated_at=? WHERE batch_id=?",
            (decision, final_reason, stamp, batch_id),
        )
        conn.commit()
        moved_from = moved_to = None
        return {"batch_id": batch_id, "state": decision, "reason": final_reason}
    except Exception:
        with contextlib.suppress(Exception):
            conn.rollback()
        if moved_from is not None and moved_to is not None:
            with contextlib.suppress(OSError):
                os.replace(moved_to, moved_from)
        raise
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingestão/moderação do piloto de voz")
    parser.add_argument("--data-dir", default=None, help="$LUME_VOICE_DATA (fora do repo)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="valida lotes recebidos e monta a fila de moderação")
    p_run.add_argument("--asr-cmd", default=None, help="executável local de ASR (padrão: desligado)")
    p_run.add_argument("--no-asr", action="store_true", help="desliga o ASR mesmo se LUME_VOICE_ASR_CMD existir")

    p_queue = sub.add_parser("queue", help="lista a fila de moderação")
    p_queue.add_argument("--json", action="store_true", help="saída JSON")

    p_approve = sub.add_parser("approve", help="aprova um lote validado")
    p_approve.add_argument("batch_id")
    p_approve.add_argument("--reason", default="approved")

    p_reject = sub.add_parser("reject", help="rejeita um lote com motivo curto")
    p_reject.add_argument("batch_id")
    p_reject.add_argument("--reason", required=True)

    args = parser.parse_args(argv)
    try:
        if args.cmd == "run":
            if args.no_asr:
                asr_cmd = None
            else:
                asr_cmd = args.asr_cmd if args.asr_cmd is not None else (
                    os.environ.get("LUME_VOICE_ASR_CMD") or None
                )
            results = run_ingest(args.data_dir, asr_cmd=asr_cmd)
            print(json.dumps(results, separators=(",", ":"), ensure_ascii=False))
        elif args.cmd == "queue":
            items = queue_data(args.data_dir)
            if args.json:
                print(json.dumps(items, separators=(",", ":"), ensure_ascii=False))
            else:
                for item in items:
                    print(
                        f"{item['batch_id']} {item['device_model']} {item['received_at']} "
                        f"clips={len(item['clips'])} asr={item['asr_status']}"
                    )
                if not items:
                    print("(fila vazia)")
        elif args.cmd == "approve":
            print(json.dumps(moderate(args.data_dir, args.batch_id, "approved", reason=args.reason)))
        elif args.cmd == "reject":
            print(json.dumps(moderate(args.data_dir, args.batch_id, "rejected", reason=args.reason)))
    except (ValueError, storage.StorageError) as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
