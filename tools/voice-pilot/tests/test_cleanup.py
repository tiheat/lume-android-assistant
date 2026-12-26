import contextlib
import hashlib
import http.client
import io
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cleanup  # noqa: E402
import helpers  # noqa: E402
import ingest  # noqa: E402
import server  # noqa: E402
import snapshot  # noqa: E402
import storage  # noqa: E402
import validate  # noqa: E402

NOW = datetime(2026, 12, 26, 20, 0, 0, tzinfo=timezone.utc)
NOW_ISO = "2026-12-26T20:00:00Z"


def ts(dt: datetime) -> float:
    return dt.timestamp()


def add_batch_with_zip(
    root: Path,
    key: str,
    seed: int,
    *,
    include_ambient: bool = False,
    received_at: str = "2026-12-01T00:00:00Z",
) -> tuple[str, str, bytes]:
    manifest, files = helpers.make_batch_parts(key=key, seed=seed, include_ambient=include_ambient)
    data = helpers.build_zip(manifest, files)
    light = validate.read_manifest_from_zip(data)
    token = ("tok_" + key.replace(":", "_") + "_" + "x" * 48)[:64]
    storage.receive_batch(
        root,
        light,
        hashlib.sha256(data).hexdigest(),
        data,
        storage.token_hash(token),
        received_at=received_at,
    )
    return light["batch_id"], token, data


def add_batch(
    root: Path,
    key: str,
    seed: int,
    *,
    include_ambient: bool = False,
    received_at: str = "2026-12-01T00:00:00Z",
) -> tuple[str, str]:
    batch_id, token, _ = add_batch_with_zip(
        root, key, seed, include_ambient=include_ambient, received_at=received_at
    )
    return batch_id, token


def retry_post_status(root: Path, data: bytes, token: str) -> tuple[int, dict]:
    """POST de retentativa com X-Delete-Token contra um servidor real (in-memory)."""
    cfg = server.ServerConfig(
        data_dir=root,
        invite=None,
        global_cap=10_000,
        install_day_limit=10_000,
        ip_hour_limit=10_000,
        ip_day_limit=10_000,
    )
    srv = server.create_server(cfg, "127.0.0.1", 0)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
        try:
            conn.request(
                "POST",
                "/v1/voice-contributions",
                body=data,
                headers={"Content-Type": "application/zip", "X-Delete-Token": token},
            )
            resp = conn.getresponse()
            raw = resp.read()
            return resp.status, json.loads(raw)
        finally:
            conn.close()
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(3)


class CleanupTests(unittest.TestCase):
    def test_cleanup_incoming_rejected_and_tombstones(self):
        root = helpers.temp_data_dir(self)
        storage.ensure_layout(root)

        # rejected: um >7d (via DB updated_at), um recente e órfãos por mtime
        rej_old_id, rej_old_token, rej_old_zip = add_batch_with_zip(root, "rej-old", seed=1)
        rej_new_id, _ = add_batch(root, "rej-new", seed=2)
        ingest.run_ingest(root, now="2026-11-01T10:00:00Z")
        ingest.moderate(root, rej_old_id, "rejected", reason="moderation_old", now="2026-12-10T10:00:00Z")
        ingest.moderate(root, rej_new_id, "rejected", reason="moderation_new", now="2026-12-24T10:00:00Z")
        conn = storage.connect(root)
        try:
            old_storage = conn.execute("SELECT storage_id FROM batches WHERE batch_id=?", (rej_old_id,)).fetchone()["storage_id"]
            new_storage = conn.execute("SELECT storage_id FROM batches WHERE batch_id=?", (rej_new_id,)).fetchone()["storage_id"]
        finally:
            conn.close()
        old_rej = root / "rejected" / f"{old_storage}.zip"
        new_rej = root / "rejected" / f"{new_storage}.zip"
        os.utime(old_rej, (ts(NOW - timedelta(days=10)), ts(NOW - timedelta(days=10))))
        os.utime(new_rej, (ts(NOW - timedelta(days=2)), ts(NOW - timedelta(days=2))))
        orphan_old = root / "rejected" / "orphan-old.zip"
        orphan_new = root / "rejected" / "orphan-new.zip"
        orphan_old.write_bytes(b"orphan-old")
        orphan_new.write_bytes(b"orphan-new")
        os.utime(orphan_old, (ts(NOW - timedelta(days=8)), ts(NOW - timedelta(days=8))))
        os.utime(orphan_new, (ts(NOW - timedelta(days=1)), ts(NOW - timedelta(days=1))))

        # tombstones: antigo (>2 anos) expira arquivo + banco/hashes; recente fica
        tomb_old_id, tomb_old_token = add_batch(root, "tomb-old", seed=10)
        tomb_new_id, tomb_new_token = add_batch(root, "tomb-new", seed=11)
        ingest.run_ingest(root, now="2026-11-01T10:00:00Z")
        conn = storage.connect(root)
        try:
            old_install = conn.execute("SELECT install_id FROM batches WHERE batch_id=?", (tomb_old_id,)).fetchone()["install_id"]
            old_session = conn.execute("SELECT session_id FROM batches WHERE batch_id=?", (tomb_old_id,)).fetchone()["session_id"]
        finally:
            conn.close()
        self.assertTrue(old_install and old_session)
        self.assertEqual(
            storage.delete_batch(root, tomb_old_id, tomb_old_token, now="2023-12-01T00:00:00Z"), "ok"
        )
        self.assertEqual(
            storage.delete_batch(root, tomb_new_id, tomb_new_token, now="2026-12-20T00:00:00Z"), "ok"
        )
        orphan_tomb = root / "deleted" / "00000000-0000-4000-8000-000000000000.json"
        orphan_tomb.write_text(json.dumps({"batch_id": "00000000-0000-4000-8000-000000000000", "deleted_at": "2023-01-01T00:00:00Z"}), encoding="utf-8")
        os.utime(orphan_tomb, (ts(NOW - timedelta(days=800)), ts(NOW - timedelta(days=800))))

        # incoming: criado por último para não ser limpo pelo ingest.run_ingest do setup
        old_part = root / "incoming" / "old.zip.part"
        new_part = root / "incoming" / "new.zip.part"
        old_part.write_bytes(b"old")
        new_part.write_bytes(b"new")
        os.utime(old_part, (ts(NOW - timedelta(hours=25)), ts(NOW - timedelta(hours=25))))
        os.utime(new_part, (ts(NOW - timedelta(hours=1)), ts(NOW - timedelta(hours=1))))

        summary = cleanup.run_cleanup(root, now=NOW)
        self.assertEqual(summary["incoming_removed"], 1)
        self.assertEqual(summary["rejected_removed"], 2)  # lote antigo + órfão antigo
        self.assertEqual(summary["rejected_anonymized"], 1)
        self.assertEqual(summary["tombstones_removed"], 2)  # tombstone antigo + órfão antigo
        self.assertEqual(summary["deleted_batches_expired"], 1)
        self.assertGreaterEqual(summary["tombstone_hashes_removed"], 10)
        self.assertFalse(summary["post_pilot_purged"])
        self.assertIsNone(summary["pilot_ended_at"])

        self.assertFalse(old_part.exists())
        self.assertTrue(new_part.exists())
        self.assertFalse(old_rej.exists())
        self.assertTrue(new_rej.exists())
        self.assertFalse(orphan_old.exists())
        self.assertTrue(orphan_new.exists())
        self.assertFalse((root / "deleted" / f"{tomb_old_id}.json").exists())
        self.assertTrue((root / "deleted" / f"{tomb_new_id}.json").exists())
        self.assertFalse(orphan_tomb.exists())

        conn = storage.connect(root)
        try:
            # rejected >7d: áudio apagado, linha anonimizada, clips removidos e SHAs no dedupe.
            row_rej = conn.execute("SELECT * FROM batches WHERE batch_id=?", (rej_old_id,)).fetchone()
            self.assertEqual(row_rej["state"], "rejected")
            self.assertEqual(row_rej["reason"], "moderation_old")
            self.assertEqual(row_rej["install_id"], "")
            self.assertEqual(row_rej["session_id"], "")
            self.assertIsNone(row_rej["device_model"])
            self.assertIsNone(row_rej["android_api"])
            self.assertIsNotNone(row_rej["zip_sha256"])
            self.assertIsNotNone(row_rej["received_at"])
            self.assertEqual(row_rej["consent_version"], "piloto-2026-12-26-v1")
            self.assertEqual(row_rej["consent_license"], "CC0-1.0")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips WHERE batch_id=?", (rej_old_id,)).fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM deleted_clip_hashes WHERE batch_id=?", (rej_old_id,)).fetchone()[0], 10)
            # rejected recente (<7d) permanece com identificador/clips (ainda no prazo).
            row_recent = conn.execute("SELECT * FROM batches WHERE batch_id=?", (rej_new_id,)).fetchone()
            self.assertEqual(row_recent["state"], "rejected")
            self.assertNotEqual(row_recent["install_id"], "")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips WHERE batch_id=?", (rej_new_id,)).fetchone()[0], 10)
            # tombstone antigo expirou completamente (linha, clips e hashes)
            self.assertIsNone(conn.execute("SELECT 1 FROM batches WHERE batch_id=?", (tomb_old_id,)).fetchone())
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips WHERE batch_id=?", (tomb_old_id,)).fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM deleted_clip_hashes WHERE batch_id=?", (tomb_old_id,)).fetchone()[0], 0)
            # tombstone recente permanece e está anonimizado desde o DELETE
            row_new = conn.execute("SELECT * FROM batches WHERE batch_id=?", (tomb_new_id,)).fetchone()
            self.assertEqual(row_new["state"], "deleted")
            self.assertEqual(row_new["install_id"], "")
            self.assertEqual(row_new["session_id"], "")
            self.assertIsNone(row_new["device_model"])
            self.assertIsNone(row_new["android_api"])
            self.assertIsNotNone(row_new["delete_token_hash"])
            # DELETE remove as linhas de clips após copiar os SHAs para deleted_clip_hashes.
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips WHERE batch_id=?", (tomb_new_id,)).fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM deleted_clip_hashes WHERE batch_id=?", (tomb_new_id,)).fetchone()[0], 10)
        finally:
            conn.close()
        # retry de rejeitado expirado: 409 DUPLICATE
        status, payload = retry_post_status(root, rej_old_zip, rej_old_token)
        self.assertEqual(status, 409)
        self.assertEqual(payload, {"error": "DUPLICATE"})

    def test_post_pilot_approved_and_snapshot_audio_purge_preserves_metadata(self):
        root = helpers.temp_data_dir(self)
        ids = []
        tokens = []
        for idx in range(4):
            bid, tok = add_batch(root, f"app-{idx}", seed=20 + idx)
            ids.append(bid)
            tokens.append(tok)
        ingest.run_ingest(root)
        for bid in ids[:3]:
            ingest.moderate(root, bid, "approved")
        snap_version = "snapshot-v1-20261226"
        snapshot.create_snapshot(root, version=snap_version, now="2026-12-26T19:00:00Z")
        ingest.moderate(root, ids[3], "approved")
        # Rejeitado recente (<7d): ainda cru no s1; na purga pós-90d também é
        # anonimizado, tem áudio/clips removidos e SHAs copiados para dedupe.
        rej_id, rej_token, rej_zip = add_batch_with_zip(root, "post-reject", seed=24)
        ingest.run_ingest(root)
        ingest.moderate(root, rej_id, "rejected", reason="moderation_recent", now=NOW_ISO)

        approved_files = sorted((root / "approved").glob("*.zip"))
        self.assertEqual(len(approved_files), 4)
        snap_dir = root / "snapshots" / snap_version
        snap_zips = sorted((snap_dir / "batches").glob("*.zip"))
        self.assertEqual(len(snap_zips), 3)
        meta_before = {}
        for name in ("snapshot.json", "index.json", "splits.json", "SHA256SUMS"):
            p = snap_dir / name
            meta_before[name] = (p.read_bytes(), stat.S_IMODE(p.stat().st_mode))
        # manifesto bruto do ZIP para conferir que a cópia salva é sanitizada
        import zipfile

        with zipfile.ZipFile(approved_files[0]) as zf:
            original_manifest = zf.read("manifest.json")
            first_batch_id = json.loads(original_manifest)["batch_id"]

        # Sem pilot-ended-at: não apaga áudio aprovado/snapshot.
        s0 = cleanup.run_cleanup(root, now=NOW_ISO)
        self.assertFalse(s0["post_pilot_purged"])
        self.assertEqual(s0["approved_audio_removed"], 0)
        self.assertEqual(s0["snapshot_audio_removed"], 0)
        self.assertEqual(len(list((root / "approved").glob("*.zip"))), 4)
        self.assertEqual(len(list((snap_dir / "batches").glob("*.zip"))), 3)

        # Antes de 90 dias do fim do piloto: também não apaga.
        s1 = cleanup.run_cleanup(root, now=NOW_ISO, pilot_ended_at="2026-10-01")
        self.assertFalse(s1["post_pilot_purged"])
        self.assertEqual(s1["post_pilot_cutoff"], "2026-12-30T00:00:00Z")
        self.assertEqual(len(list((root / "approved").glob("*.zip"))), 4)
        self.assertEqual(len(list((snap_dir / "batches").glob("*.zip"))), 3)

        # Após 90 dias (fim 2026-09-01 => corte 2026-11-30): apaga áudio, mantém metadados/manifestos/hashes.
        s2 = cleanup.run_cleanup(root, now=NOW_ISO, pilot_ended_at="2026-09-01")
        self.assertTrue(s2["post_pilot_purged"])
        self.assertEqual(s2["post_pilot_cutoff"], "2026-11-30T00:00:00Z")
        self.assertEqual(s2["approved_audio_removed"], 4)
        self.assertEqual(s2["snapshot_audio_removed"], 3)
        self.assertEqual(s2["manifests_saved"], 4)
        self.assertEqual(s2["post_pilot_rejected_audio_removed"], 1)
        self.assertEqual(s2["approved_metadata_anonymized"], 4)
        self.assertEqual(s2["metadata_anonymized"], 5)  # 4 approved + 1 rejected expirado
        self.assertEqual(list((root / "approved").glob("*.zip")), [])
        self.assertEqual(list((snap_dir / "batches").glob("*.zip")), [])
        for name, (before, mode_before) in meta_before.items():
            p = snap_dir / name
            self.assertTrue(p.is_file(), name)
            self.assertEqual(p.read_bytes(), before, name)
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), mode_before, name)
        self.assertEqual(stat.S_IMODE(snap_dir.stat().st_mode), 0o555)
        self.assertEqual(stat.S_IMODE((snap_dir / "batches").stat().st_mode), 0o555)
        # Manifesto sanitizado preservado fora do snapshot (sem áudio/identificadores diretos).
        manifests_dir = root / "manifests"
        self.assertEqual(len(list(manifests_dir.glob("*.json"))), 4)
        self.assertEqual(stat.S_IMODE(manifests_dir.stat().st_mode), 0o700)
        preserved = manifests_dir / f"{first_batch_id}.json"
        self.assertTrue(preserved.is_file())
        preserved_obj = json.loads(preserved.read_text())
        expected_sanitized = cleanup.sanitize_manifest(json.loads(original_manifest))
        self.assertEqual(preserved_obj, expected_sanitized)
        self.assertNotEqual(preserved.read_bytes(), original_manifest)
        for removed_key in ("install_id", "session_id", "device"):
            self.assertNotIn(removed_key, preserved_obj)
        self.assertEqual(set(preserved_obj["consent"].keys()), {"version", "license"})
        self.assertEqual(preserved_obj["consent"]["version"], "piloto-2026-12-26-v1")
        self.assertEqual(preserved_obj["consent"]["license"], "CC0-1.0")
        for kept_key in ("schema_version", "batch_id", "app", "wake_model", "capture", "clips", "ambient"):
            self.assertIn(kept_key, preserved_obj)
        self.assertEqual(stat.S_IMODE(preserved.stat().st_mode), 0o600)
        self.assertEqual(s2["metadata_expired"], False)
        self.assertEqual(s2["metadata_cutoff"], "2028-09-01T00:00:00Z")

        conn = storage.connect(root)
        try:
            snap_row = conn.execute("SELECT * FROM snapshots WHERE snapshot_id=?", (snap_version,)).fetchone()
            self.assertIsNotNone(snap_row)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM batches WHERE state='approved'").fetchone()[0], 4)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips").fetchone()[0], 40)
            rej_row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (rej_id,)).fetchone()
            self.assertEqual(rej_row["state"], "rejected")
            self.assertEqual(rej_row["reason"], "moderation_recent")
            self.assertEqual(rej_row["install_id"], "")
            self.assertEqual(rej_row["session_id"], "")
            self.assertIsNone(rej_row["device_model"])
            self.assertIsNone(rej_row["android_api"])
            self.assertEqual(rej_row["consent_version"], "piloto-2026-12-26-v1")
            self.assertEqual(rej_row["consent_license"], "CC0-1.0")
            self.assertIsNotNone(rej_row["zip_sha256"])
            self.assertIsNotNone(rej_row["received_at"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips WHERE batch_id=?", (rej_id,)).fetchone()[0], 0)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM deleted_clip_hashes WHERE batch_id=?", (rej_id,)).fetchone()[0],
                10,
            )
            for row in conn.execute("SELECT * FROM batches WHERE state='approved'").fetchall():
                self.assertEqual(row["state"], "approved")
                self.assertIsNotNone(row["zip_sha256"])
                self.assertIsNotNone(row["received_at"])
                # Anonimização pós-piloto+90d no SQLite, preservando consentimento/hashes/estado.
                self.assertEqual(row["install_id"], "")
                self.assertEqual(row["session_id"], "")
                self.assertIsNone(row["device_model"])
                self.assertIsNone(row["android_api"])
                self.assertEqual(row["consent_version"], "piloto-2026-12-26-v1")
                self.assertEqual(row["consent_license"], "CC0-1.0")
            # metadata continua listando os lotes/hashes (snapshot imutável em metadados)
            index = json.loads((snap_dir / "index.json").read_text())
            self.assertEqual(len(index["batches"]), 3)
            self.assertTrue(all(b["clips"] for b in index["batches"]))
        finally:
            conn.close()

        # Idempotente: rodar de novo não quebra nem altera metadados.
        s3 = cleanup.run_cleanup(root, now=NOW_ISO, pilot_ended_at="2026-09-01")
        self.assertEqual(s3["approved_audio_removed"], 0)
        self.assertEqual(s3["snapshot_audio_removed"], 0)
        for name, (before, mode_before) in meta_before.items():
            self.assertEqual((snap_dir / name).read_bytes(), before)
            self.assertEqual(stat.S_IMODE((snap_dir / name).stat().st_mode), mode_before)

        # DELETE continua bloqueado antes do snapshot expirar (não foi tocado).
        self.assertEqual(storage.delete_batch(root, ids[0], tokens[0]), "snapshotted")
        # Retry do rejected pós-purga: 409 DUPLICATE.
        status, payload = retry_post_status(root, rej_zip, rej_token)
        self.assertEqual(status, 409)
        self.assertEqual(payload, {"error": "DUPLICATE"})

    def test_quarantine_expires_30_days_and_post_pilot_purges_remaining(self):
        root = helpers.temp_data_dir(self)
        old_id, old_token, old_zip_data = add_batch_with_zip(
            root, "q-old", seed=40, received_at="2026-11-01T00:00:00Z"
        )
        new_id, new_token, new_zip_data = add_batch_with_zip(
            root, "q-new", seed=41, received_at="2026-12-10T00:00:00Z"
        )
        ingest.run_ingest(root, now="2026-12-20T00:00:00Z")
        conn = storage.connect(root)
        try:
            old_storage = conn.execute("SELECT storage_id FROM batches WHERE batch_id=?", (old_id,)).fetchone()["storage_id"]
            new_storage = conn.execute("SELECT storage_id FROM batches WHERE batch_id=?", (new_id,)).fetchone()["storage_id"]
        finally:
            conn.close()
        old_zip = root / "quarantine" / f"{old_storage}.zip"
        new_zip = root / "quarantine" / f"{new_storage}.zip"
        self.assertTrue(old_zip.is_file() and new_zip.is_file())

        s = cleanup.run_cleanup(root, now=NOW_ISO)
        self.assertEqual(s["quarantine_rejected"], 1)
        self.assertEqual(s["quarantine_audio_removed"], 1)
        self.assertFalse(old_zip.exists())
        self.assertTrue(new_zip.exists())
        conn = storage.connect(root)
        try:
            old_row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (old_id,)).fetchone()
            self.assertEqual(old_row["state"], "rejected")
            self.assertEqual(old_row["reason"], "quarantine_expired")
            self.assertIsNotNone(old_row["zip_sha256"])
            self.assertIsNotNone(old_row["received_at"])
            self.assertEqual(old_row["install_id"], "")
            self.assertEqual(old_row["session_id"], "")
            self.assertIsNone(old_row["device_model"])
            self.assertIsNone(old_row["android_api"])
            self.assertEqual(old_row["consent_version"], "piloto-2026-12-26-v1")
            self.assertEqual(old_row["consent_license"], "CC0-1.0")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips WHERE batch_id=?", (old_id,)).fetchone()[0], 0)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM deleted_clip_hashes WHERE batch_id=?", (old_id,)).fetchone()[0],
                10,
            )
            new_row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (new_id,)).fetchone()
            self.assertEqual(new_row["state"], "quarantine")
            self.assertEqual(new_row["validated"], 1)
            self.assertNotEqual(new_row["install_id"], "")
        finally:
            conn.close()
        # Retry de lote que expirou em quarentena: 409 DUPLICATE.
        status, payload = retry_post_status(root, old_zip_data, old_token)
        self.assertEqual(status, 409)
        self.assertEqual(payload, {"error": "DUPLICATE"})

        # 90d após o fim do piloto: qualquer ZIP ainda em quarentena é apagado,
        # a linha vira rejected/anonimizada, clips saem e SHAs ficam no dedupe.
        s2 = cleanup.run_cleanup(root, now=NOW_ISO, pilot_ended_at="2026-09-01")
        self.assertEqual(s2["post_pilot_quarantine_rejected"], 1)
        self.assertEqual(s2["post_pilot_quarantine_audio_removed"], 1)
        self.assertEqual(list((root / "quarantine").glob("*")), [])
        conn = storage.connect(root)
        try:
            new_row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (new_id,)).fetchone()
            self.assertEqual(new_row["state"], "rejected")
            self.assertEqual(new_row["reason"], "quarantine_expired")
            self.assertEqual(new_row["install_id"], "")
            self.assertEqual(new_row["session_id"], "")
            self.assertIsNone(new_row["device_model"])
            self.assertIsNone(new_row["android_api"])
            self.assertEqual(new_row["consent_version"], "piloto-2026-12-26-v1")
            self.assertEqual(new_row["consent_license"], "CC0-1.0")
            self.assertIsNotNone(new_row["zip_sha256"])
            self.assertIsNotNone(new_row["received_at"])
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips WHERE batch_id=?", (new_id,)).fetchone()[0], 0)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM deleted_clip_hashes WHERE batch_id=?", (new_id,)).fetchone()[0],
                10,
            )
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM batches WHERE state='quarantine'").fetchone()[0], 0)
        finally:
            conn.close()
        status, payload = retry_post_status(root, new_zip_data, new_token)
        self.assertEqual(status, 409)
        self.assertEqual(payload, {"error": "DUPLICATE"})

    def test_metadata_expiry_two_years_removes_manifests_snapshots_and_hashes(self):
        root = helpers.temp_data_dir(self)
        ids = []
        for idx in range(3):
            bid, _ = add_batch(
                root,
                f"meta-{idx}",
                seed=60 + idx,
                received_at="2024-12-01T00:00:00Z",
            )
            ids.append(bid)
        ingest.run_ingest(root, now="2024-12-20T00:00:00Z")
        for bid in ids:
            ingest.moderate(root, bid, "approved", now="2024-12-20T00:00:00Z")
        snap_version = "snapshot-v1-20241220"
        snapshot.create_snapshot(root, version=snap_version, now="2024-12-20T12:00:00Z")

        # 1 ano após o fim do piloto: áudio já expurgado (90d), mas metadados ainda preservados.
        s1 = cleanup.run_cleanup(root, now="2025-12-26T20:00:00Z", pilot_ended_at="2024-12-26")
        self.assertTrue(s1["post_pilot_purged"])
        self.assertFalse(s1["metadata_expired"])
        self.assertEqual(s1["metadata_cutoff"], "2026-12-26T00:00:00Z")
        self.assertEqual(len(list((root / "manifests").glob("*.json"))), 3)
        self.assertTrue((root / "snapshots" / snap_version / "index.json").is_file())
        conn = storage.connect(root)
        try:
            row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (ids[0],)).fetchone()
            self.assertEqual(row["install_id"], "")
            self.assertEqual(row["session_id"], "")
            self.assertIsNone(row["device_model"])
            self.assertIsNone(row["android_api"])
            self.assertEqual(row["consent_version"], "piloto-2026-12-26-v1")
            self.assertEqual(row["consent_license"], "CC0-1.0")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 1)
        finally:
            conn.close()

        # Um lote rejected já sem clips (removidos na retenção de 7d) não pode
        # atrapalhar a expiração de metadados de 2 anos.
        rej_id, _ = add_batch(
            root, "meta-rej", seed=70, received_at="2025-12-01T00:00:00Z"
        )
        ingest.run_ingest(root, now="2025-12-20T00:00:00Z")
        ingest.moderate(
            root, rej_id, "rejected", reason="moderation_test", now="2025-12-20T00:00:00Z"
        )

        # 2 anos após o fim do piloto: remove manifestos/índices/hashes.
        s2 = cleanup.run_cleanup(root, now=NOW_ISO, pilot_ended_at="2024-12-26")
        self.assertTrue(s2["metadata_expired"])
        self.assertEqual(s2["metadata_cutoff"], "2026-12-26T00:00:00Z")
        self.assertEqual(s2["manifests_removed"], 3)
        self.assertEqual(s2["snapshot_metadata_removed"], 1)
        self.assertEqual(s2["snapshots_db_removed"], 1)
        self.assertEqual(s2["metadata_batches_removed"], 4)  # 3 approved + 1 rejected
        self.assertEqual(s2["metadata_clips_removed"], 30)  # rejected já tinha clips=0
        self.assertEqual(list((root / "manifests").glob("*")), [])
        self.assertEqual(list((root / "snapshots").glob("*")), [])
        conn = storage.connect(root)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 0)
        finally:
            conn.close()

    def test_cli_and_env_pilot_date_and_invalid_date(self):
        root = helpers.temp_data_dir(self)
        storage.ensure_layout(root)
        old_part = root / "incoming" / "x.zip.part"
        old_part.write_bytes(b"x")
        os.utime(old_part, (ts(NOW - timedelta(hours=30)), ts(NOW - timedelta(hours=30))))
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"LUME_VOICE_PILOT_ENDED_AT": "2026-09-01"}):
            with contextlib.redirect_stdout(out):
                rc = cleanup.main(["--data-dir", str(root), "--now", NOW_ISO])
        self.assertEqual(rc, 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["post_pilot_purged"])
        self.assertEqual(payload["incoming_removed"], 1)
        self.assertEqual(payload["pilot_ended_at"], "2026-09-01T00:00:00Z")

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = cleanup.main(["--data-dir", str(root), "--pilot-ended-at", "nao-e-data", "--now", NOW_ISO])
        self.assertEqual(rc, 2)
        self.assertIn("erro:", err.getvalue())
        with self.assertRaises(cleanup.CleanupError):
            cleanup.run_cleanup(root, now=NOW_ISO, pilot_ended_at="31-12-2026")


if __name__ == "__main__":
    unittest.main()
