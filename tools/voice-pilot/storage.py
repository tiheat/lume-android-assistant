#!/usr/bin/env python3
"""Armazenamento privado do piloto de voz "oi, lume" (ADR 0035).

Nada aqui grava áudio ou metadados no repositório: os dados ficam em
`$LUME_VOICE_DATA` (fora do git), com diretórios 0700 e arquivos 0600.
O SQLite guarda só metadados técnicos/hashes; IP nunca entra no banco.
"""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = Path("~/.cache/lume-voice-pilot").expanduser()

# Limites do contrato (ADR 0035, seção 7). Usamos MiB para os tamanhos de arquivo.
MAX_ZIP_BYTES = 8 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 40 * 1024 * 1024
MAX_WAV_BYTES = 1_500_000  # igual a ContributionPolicy.MAX_WAV_BYTES do app
MAX_MANIFEST_BYTES = 64 * 1024
MAX_ENTRIES = 12
MAX_COMPRESSION_RATIO = 50.0

STATE_DIRS = ("incoming", "quarantine", "approved", "rejected", "deleted", "snapshots", "manifests")


class StorageError(Exception):
    """Falha curta e sem detalhes internos para a camada HTTP/CLI."""

    def __init__(self, code: str, http_status: int, reason: str | None = None):
        super().__init__(f"{code}:{reason}" if reason else code)
        self.code = code
        self.http_status = http_status
        self.reason = reason or code.lower()


def now_iso(now: datetime | None = None) -> str:
    dt = now or datetime.now(timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_data_dir(override: str | os.PathLike[str] | None = None) -> Path:
    """Resolve `$LUME_VOICE_DATA` e recusa gravar dentro do repositório."""
    raw = override if override is not None else os.environ.get("LUME_VOICE_DATA")
    path = Path(raw).expanduser() if raw else DEFAULT_DATA_DIR
    path = path.resolve()
    if path == REPO_ROOT or REPO_ROOT in path.parents:
        raise ValueError("LUME_VOICE_DATA precisa ficar fora do repositório")
    return path


def _chmod(path: Path, mode: int) -> None:
    with contextlib.suppress(OSError):
        os.chmod(path, mode)


def ensure_layout(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    _chmod(data_dir, 0o700)
    for name in STATE_DIRS:
        p = data_dir / name
        p.mkdir(mode=0o700, exist_ok=True)
        _chmod(p, 0o700)
    db = data_dir / "index.sqlite"
    with contextlib.closing(sqlite3.connect(str(db), timeout=30)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        _init_schema(conn)
        _ensure_columns(conn)
        conn.commit()
    _chmod(db, 0o600)
    for suffix in ("-wal", "-shm"):
        p = data_dir / f"index.sqlite{suffix}"
        if p.exists():
            _chmod(p, 0o600)


def connect(data_dir: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(data_dir / "index.sqlite"), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS batches (
            batch_id TEXT PRIMARY KEY,
            storage_id TEXT NOT NULL UNIQUE,
            zip_sha256 TEXT NOT NULL UNIQUE,
            zip_size INTEGER NOT NULL,
            install_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            device_model TEXT,
            android_api INTEGER,
            consent_version TEXT,
            consent_license TEXT,
            state TEXT NOT NULL CHECK(state IN ('quarantine', 'approved', 'rejected', 'deleted')),
            validated INTEGER NOT NULL DEFAULT 0 CHECK(validated IN (0, 1)),
            reason TEXT,
            delete_token_hash TEXT NOT NULL,
            received_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT,
            snapshot_id TEXT,
            asr_status TEXT NOT NULL DEFAULT 'off',
            asr_flags TEXT NOT NULL DEFAULT '[]'
        );
        CREATE TABLE IF NOT EXISTS clips (
            sha256 TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL REFERENCES batches(batch_id) ON DELETE CASCADE,
            clip_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            phrase_id TEXT NOT NULL,
            condition TEXT NOT NULL,
            file TEXT NOT NULL,
            duration_ms INTEGER NOT NULL,
            peak_dbfs REAL NOT NULL,
            rms_dbfs REAL NOT NULL,
            clipped_ratio REAL NOT NULL,
            vad_speech_ms INTEGER NOT NULL,
            UNIQUE(batch_id, clip_id)
        );
        CREATE TABLE IF NOT EXISTS deleted_clip_hashes (
            sha256 TEXT PRIMARY KEY,
            batch_id TEXT NOT NULL,
            deleted_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS snapshots (
            snapshot_id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            path TEXT NOT NULL,
            snapshot_sha256 TEXT NOT NULL,
            batches_count INTEGER NOT NULL,
            clips_count INTEGER NOT NULL,
            contributors_count INTEGER NOT NULL,
            heldout_contributors INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_batches_state ON batches(state, validated);
        CREATE INDEX IF NOT EXISTS idx_clips_batch ON clips(batch_id);
        """
    )


def _ensure_columns(conn: sqlite3.Connection) -> None:
    """Migração leve para bancos criados antes de colunas de consentimento."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(batches)").fetchall()}
    for name in ("consent_version", "consent_license"):
        if name not in columns:
            conn.execute(f"ALTER TABLE batches ADD COLUMN {name} TEXT")


def fsync_dir(path: Path) -> None:
    with contextlib.suppress(OSError):
        fd = os.open(str(path), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def batch_zip_path(data_dir: Path, state: str, storage_id: str) -> Path:
    if state not in ("quarantine", "approved", "rejected"):
        raise ValueError("estado sem arquivo de lote")
    return data_dir / state / f"{storage_id}.zip"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_delete_token() -> str:
    # 32 bytes aleatórios -> 256 bits (> 128 bits exigidos no ADR).
    return secrets.token_urlsafe(32)


def _clip_hashes_from_manifest(manifest: dict[str, Any]) -> list[str]:
    hashes = [c["sha256"] for c in manifest["clips"]]
    if manifest.get("ambient") is not None:
        hashes.append(manifest["ambient"]["sha256"])
    return hashes


def find_duplicate(
    conn: sqlite3.Connection,
    batch_id: str,
    zip_sha256: str,
    manifest: dict[str, Any],
    *,
    exclude_batch_id: str | None = None,
) -> str | None:
    """Retorna `duplicate_batch`, `duplicate_zip`, `duplicate_clip` ou None."""
    if batch_id != exclude_batch_id:
        if conn.execute("SELECT 1 FROM batches WHERE batch_id=? LIMIT 1", (batch_id,)).fetchone():
            return "duplicate_batch"
    row = conn.execute(
        "SELECT 1 FROM batches WHERE zip_sha256=? AND batch_id<>? LIMIT 1",
        (zip_sha256, exclude_batch_id or ""),
    ).fetchone()
    if row is not None:
        return "duplicate_zip"
    for h in _clip_hashes_from_manifest(manifest):
        if conn.execute("SELECT 1 FROM clips WHERE sha256=? LIMIT 1", (h,)).fetchone():
            return "duplicate_clip"
        if conn.execute("SELECT 1 FROM deleted_clip_hashes WHERE sha256=? LIMIT 1", (h,)).fetchone():
            return "duplicate_clip"
    return None


def idempotent_retry_matches(
    conn: sqlite3.Connection,
    manifest: dict[str, Any],
    zip_sha256: str,
    delete_token_hash: str,
) -> bool:
    """True se já existe o MESMO batch_id + ZIP + clipes e o token confere.

    A retentativa idempotente do app (perda de resposta) reenvia o mesmo ZIP e o
    mesmo `X-Delete-Token`; nesse caso o servidor devolve 200 sem novo trabalho.
    """
    if not delete_token_hash:
        return False
    row = conn.execute(
        "SELECT * FROM batches WHERE batch_id=?", (manifest["batch_id"],)
    ).fetchone()
    if row is None:
        return False
    if row["state"] not in ("quarantine", "approved"):
        return False
    if row["zip_sha256"] != zip_sha256:
        return False
    stored = row["delete_token_hash"] or ""
    if not stored or not hmac.compare_digest(stored, delete_token_hash):
        return False
    expected_ids = [c["id"] for c in manifest["clips"]]
    if manifest.get("ambient") is not None:
        expected_ids.append(manifest["ambient"]["id"])
    clip_rows = conn.execute(
        "SELECT clip_id, sha256 FROM clips WHERE batch_id=? ORDER BY rowid",
        (row["batch_id"],),
    ).fetchall()
    if clip_rows:
        if [r["clip_id"] for r in clip_rows] != expected_ids:
            return False
        # O hash do ZIP já garante os mesmos bytes; o SHA do clipe no índice é
        # canônico (PCM), enquanto o manifesto legado pode ter o hash do WAV inteiro.
    return True


def _write_private_atomic(directory: Path, name: str, data: bytes) -> Path:
    """Escrita atômica de arquivo pequeno (tombstone etc.), modo 0600."""
    final = directory / name
    tmp = directory / f".{name}.{secrets.token_hex(6)}.tmp"
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, final)
        fsync_dir(directory)
    except Exception:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
    return final


def receive_batch(
    data_dir: Path,
    manifest: dict[str, Any],
    zip_sha256: str,
    data: bytes,
    delete_token_hash: str,
    *,
    global_cap: int = 200,
    received_at: str | None = None,
) -> str:
    """Grava `incoming/<uuid>.zip.part` e renomeia para `quarantine/<uuid>.zip`.

    Retorna o `storage_id` (UUID do arquivo em disco, independente do batch_id
    escolhido pelo aparelho). A transação SQLite reserva o registro antes do
    rename atômico; qualquer falha remove o arquivo parcial/final.
    """
    ensure_layout(data_dir)
    storage_id = str(uuid.uuid4())
    received = received_at or now_iso()
    incoming = data_dir / "incoming" / f"{storage_id}.zip.part"
    final = batch_zip_path(data_dir, "quarantine", storage_id)
    fd = os.open(str(incoming), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except Exception:
        with contextlib.suppress(OSError):
            incoming.unlink()
        raise

    conn = connect(data_dir)
    moved = False
    try:
        conn.execute("BEGIN IMMEDIATE")
        dup = find_duplicate(conn, manifest["batch_id"], zip_sha256, manifest)
        if dup:
            raise StorageError("DUPLICATE", 409, dup)
        count = conn.execute(
            "SELECT COUNT(*) FROM batches WHERE state IN ('quarantine', 'approved')"
        ).fetchone()[0]
        if count >= global_cap:
            raise StorageError("UNAVAILABLE", 503, "global_cap")
        conn.execute(
            """
            INSERT INTO batches (
                batch_id, storage_id, zip_sha256, zip_size, install_id, session_id,
                device_model, android_api, consent_version, consent_license,
                state, validated, reason, delete_token_hash, received_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'quarantine', 0, 'awaiting_validation', ?, ?, ?)
            """,
            (
                manifest["batch_id"],
                storage_id,
                zip_sha256,
                len(data),
                manifest["install_id"],
                manifest["session_id"],
                manifest["device"]["model"],
                manifest["device"]["android_api"],
                manifest["consent"]["version"],
                manifest["consent"]["license"],
                delete_token_hash,
                received,
                received,
            ),
        )
        os.replace(incoming, final)
        moved = True
        fsync_dir(final.parent)
        conn.commit()
        return storage_id
    except Exception:
        with contextlib.suppress(Exception):
            conn.rollback()
        with contextlib.suppress(OSError):
            incoming.unlink()
        if moved:
            with contextlib.suppress(OSError):
                final.unlink()
        raise
    finally:
        conn.close()


def delete_batch(
    data_dir: Path, batch_id: str, token: str, *, now: str | datetime | None = None
) -> str:
    """Exclusão por lote com token. Retorna `ok`, `not_found`, `forbidden` ou `snapshotted`.

    Além de apagar o ZIP (áudio/manifesto), anonimiza install/sessão/aparelho na
    linha de `batches`; mantém batch_id, hash do token, hashes, timestamps e estado
    `deleted`/tombstone para dedupe e bloqueio de reenvio.
    """
    conn = connect(data_dir)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
        if row is None:
            conn.rollback()
            return "not_found"
        expected = row["delete_token_hash"] or ""
        given = token_hash(token)
        if not expected or not hmac.compare_digest(expected, given):
            conn.rollback()
            return "forbidden"
        if row["snapshot_id"] is not None:
            conn.rollback()
            return "snapshotted"
        if row["state"] == "deleted":
            conn.commit()
            return "ok"

        storage_id = row["storage_id"]
        if isinstance(now, str):
            deleted_at = now
        else:
            deleted_at = now_iso(now)
        clip_rows = conn.execute(
            "SELECT sha256 FROM clips WHERE batch_id=? ORDER BY rowid", (batch_id,)
        ).fetchall()
        clip_hashes = [r["sha256"] for r in clip_rows]
        if not clip_hashes:
            # Exclusão antes da validação estrutural: lê só o manifesto para
            # guardar os hashes dos WAVs no tombstone/dedupe futuro.
            for state in ("quarantine", "approved", "rejected"):
                candidate = batch_zip_path(data_dir, state, storage_id)
                if not candidate.is_file():
                    continue
                try:
                    import validate  # import local evita ciclo storage <-> validate

                    size = candidate.stat().st_size
                    if size <= MAX_ZIP_BYTES:
                        manifest = validate.read_manifest_from_zip(candidate.read_bytes())
                        clip_hashes = _clip_hashes_from_manifest(manifest)
                except Exception:  # noqa: BLE001 - tombstone mínimo se o arquivo estiver corrompido
                    clip_hashes = []
                break
        tombstone = {
            "schema_version": 1,
            "batch_id": batch_id,
            "zip_sha256": row["zip_sha256"],
            "clip_sha256": clip_hashes,
            "received_at": row["received_at"],
            "deleted_at": deleted_at,
        }
        tomb_name = f"{batch_id}.json"
        tomb_path = data_dir / "deleted" / tomb_name
        try:
            _write_private_atomic(
                data_dir / "deleted",
                tomb_name,
                (json.dumps(tombstone, separators=(",", ":"), sort_keys=True) + "\n").encode(),
            )
            for state in ("quarantine", "approved", "rejected"):
                p = batch_zip_path(data_dir, state, storage_id)
                with contextlib.suppress(FileNotFoundError):
                    p.unlink()
            with contextlib.suppress(FileNotFoundError):
                (data_dir / "incoming" / f"{storage_id}.zip.part").unlink()
            conn.execute(
                """
                UPDATE batches
                SET state='deleted', reason='deleted_by_owner', updated_at=?, deleted_at=?,
                    install_id='', session_id='', device_model=NULL, android_api=NULL
                WHERE batch_id=?
                """,
                (deleted_at, deleted_at, batch_id),
            )
            for h in clip_hashes:
                conn.execute(
                    "INSERT OR IGNORE INTO deleted_clip_hashes (sha256, batch_id, deleted_at) VALUES (?, ?, ?)",
                    (h, batch_id, deleted_at),
                )
            # O lote deleted mantém só hashes/batch_id no tombstone; clips saem.
            conn.execute("DELETE FROM clips WHERE batch_id=?", (batch_id,))
            conn.commit()
        except Exception:
            with contextlib.suppress(Exception):
                conn.rollback()
            with contextlib.suppress(OSError):
                tomb_path.unlink()
            raise
        return "ok"
    finally:
        conn.close()


def record_tombstone_exists(data_dir: Path, batch_id: str) -> bool:
    return (data_dir / "deleted" / f"{batch_id}.json").is_file()
