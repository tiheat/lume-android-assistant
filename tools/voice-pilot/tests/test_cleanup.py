import contextlib
import hashlib
import io
import json
import os
import stat
import sys
import tempfile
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
import snapshot  # noqa: E402
import storage  # noqa: E402
import validate  # noqa: E402

NOW = datetime(2026, 12, 26, 20, 0, 0, tzinfo=timezone.utc)
NOW_ISO = "2026-12-26T20:00:00Z"


def ts(dt: datetime) -> float:
    return dt.timestamp()


def add_batch(root: Path, key: str, seed: int, *, include_ambient: bool = False) -> tuple[str, str]:
    manifest, files = helpers.make_batch_parts(key=key, seed=seed, include_ambient=include_ambient)
    data = helpers.build_zip(manifest, files)
    light = validate.read_manifest_from_zip(data)
    token = f"token:{key}"
    storage.receive_batch(
        root,
        light,
        hashlib.sha256(data).hexdigest(),
        data,
        storage.token_hash(token),
        received_at="2026-12-01T00:00:00Z",
    )
    return light["batch_id"], token


class CleanupTests(unittest.TestCase):
    def test_cleanup_incoming_rejected_and_tombstones(self):
        root = helpers.temp_data_dir(self)
        storage.ensure_layout(root)

        # rejected: um >7d (via DB updated_at), um recente e órfãos por mtime
        rej_old_id, _ = add_batch(root, "rej-old", seed=1)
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
            # rejected mantém a linha/metadados (só o áudio foi apagado)
            row_rej = conn.execute("SELECT * FROM batches WHERE batch_id=?", (rej_old_id,)).fetchone()
            self.assertEqual(row_rej["state"], "rejected")
            self.assertEqual(row_rej["reason"], "moderation_old")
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
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips WHERE batch_id=?", (tomb_new_id,)).fetchone()[0], 10)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM deleted_clip_hashes WHERE batch_id=?", (tomb_new_id,)).fetchone()[0], 10)
        finally:
            conn.close()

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

        approved_files = sorted((root / "approved").glob("*.zip"))
        self.assertEqual(len(approved_files), 4)
        snap_dir = root / "snapshots" / snap_version
        snap_zips = sorted((snap_dir / "batches").glob("*.zip"))
        self.assertEqual(len(snap_zips), 3)
        meta_before = {}
        for name in ("snapshot.json", "index.json", "splits.json", "SHA256SUMS"):
            p = snap_dir / name
            meta_before[name] = (p.read_bytes(), stat.S_IMODE(p.stat().st_mode))
        # manifesto original de um lote para conferir cópia exata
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
        self.assertEqual(list((root / "approved").glob("*.zip")), [])
        self.assertEqual(list((snap_dir / "batches").glob("*.zip")), [])
        for name, (before, mode_before) in meta_before.items():
            p = snap_dir / name
            self.assertTrue(p.is_file(), name)
            self.assertEqual(p.read_bytes(), before, name)
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), mode_before, name)
        self.assertEqual(stat.S_IMODE(snap_dir.stat().st_mode), 0o555)
        self.assertEqual(stat.S_IMODE((snap_dir / "batches").stat().st_mode), 0o555)
        # Manifestos originais preservados fora do snapshot (sem áudio).
        manifests_dir = root / "manifests"
        self.assertEqual(len(list(manifests_dir.glob("*.json"))), 4)
        self.assertEqual(stat.S_IMODE(manifests_dir.stat().st_mode), 0o700)
        preserved = manifests_dir / f"{first_batch_id}.json"
        self.assertTrue(preserved.is_file())
        self.assertEqual(preserved.read_bytes(), original_manifest)
        self.assertEqual(stat.S_IMODE(preserved.stat().st_mode), 0o600)

        conn = storage.connect(root)
        try:
            snap_row = conn.execute("SELECT * FROM snapshots WHERE snapshot_id=?", (snap_version,)).fetchone()
            self.assertIsNotNone(snap_row)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM batches WHERE state='approved'").fetchone()[0], 4)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips").fetchone()[0], 40)
            for row in conn.execute("SELECT * FROM batches WHERE state='approved'").fetchall():
                self.assertIsNotNone(row["zip_sha256"])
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
