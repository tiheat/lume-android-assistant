import hashlib
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import helpers  # noqa: E402
import ingest  # noqa: E402
import storage  # noqa: E402
import validate  # noqa: E402


def receive(
    root,
    *,
    key,
    seed=1,
    include_ambient=False,
    make_kwargs=None,
    zip_bytes=None,
    received_at="2026-12-26T18:00:00Z",
):
    if zip_bytes is None:
        manifest_raw, files = helpers.make_batch_parts(
            key=key, seed=seed, include_ambient=include_ambient, **(make_kwargs or {})
        )
        zip_bytes = helpers.build_zip(manifest_raw, files)
    manifest = validate.read_manifest_from_zip(zip_bytes)
    storage.receive_batch(
        root,
        manifest,
        hashlib.sha256(zip_bytes).hexdigest(),
        zip_bytes,
        storage.token_hash(f"token:{key}"),
        received_at=received_at,
    )
    return manifest["batch_id"], manifest, zip_bytes


class IngestTests(unittest.TestCase):
    def test_structural_ingest_queue_and_moderation_flow(self):
        root = helpers.temp_data_dir(self)
        batch_a, manifest_a, _ = receive(root, key="ing-a", seed=1, include_ambient=True)
        batch_b, _, _ = receive(
            root, key="ing-b", seed=2, received_at="2026-12-26T18:01:00Z"
        )

        results = ingest.run_ingest(root)
        self.assertEqual({r["batch_id"]: r["state"] for r in results}, {batch_a: "quarantine", batch_b: "quarantine"})
        queue = ingest.queue_data(root)
        self.assertEqual({q["batch_id"] for q in queue}, {batch_a, batch_b})
        item_a = next(q for q in queue if q["batch_id"] == batch_a)
        self.assertEqual(len(item_a["clips"]), 11)
        self.assertEqual(item_a["asr_status"], "off")
        self.assertEqual(item_a["asr_flags"], [])
        self.assertEqual(item_a["device_model"], "SM-A325M")
        self.assertNotIn("delete_token", json.dumps(item_a))
        self.assertNotIn("install_id", json.dumps(item_a))
        self.assertNotIn("delete_token_hash", json.dumps(item_a))
        # fila de moderação não contém áudio/PCM
        self.assertLess(len(json.dumps(queue)), 5000)

        conn = storage.connect(root)
        try:
            row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_a,)).fetchone()
            self.assertEqual(row["validated"], 1)
            self.assertEqual(row["reason"], "awaiting_moderation")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips WHERE batch_id=?", (batch_a,)).fetchone()[0], 11)
            clip = conn.execute("SELECT * FROM clips WHERE batch_id=? LIMIT 1", (batch_a,)).fetchone()
            self.assertEqual(clip["duration_ms"], 700)
            self.assertGreater(clip["vad_speech_ms"], 200)
        finally:
            conn.close()

        approved = ingest.moderate(root, batch_a, "approved")
        self.assertEqual(approved["state"], "approved")
        self.assertEqual(approved["reason"], "approved")
        self.assertTrue(any(p.name.endswith(".zip") for p in (root / "approved").iterdir()))
        self.assertFalse(any(p.name.endswith(".zip") for p in (root / "quarantine").iterdir() if batch_a in p.read_bytes().decode("latin1", "ignore")))

        rejected = ingest.moderate(root, batch_b, "rejected", reason="moderation_phrase_mismatch")
        self.assertEqual(rejected["state"], "rejected")
        self.assertEqual(rejected["reason"], "moderation_phrase_mismatch")
        self.assertEqual(len(list((root / "rejected").glob("*.zip"))), 1)
        self.assertEqual(ingest.queue_data(root), [])

        with self.assertRaises(ValueError):
            ingest.moderate(root, batch_b, "rejected")
        with self.assertRaises(ValueError):
            ingest.moderate(root, batch_b, "rejected", reason="texto com espaço")
        # idempotente
        self.assertEqual(ingest.moderate(root, batch_a, "approved")["state"], "approved")

    def test_structural_rejections_and_duplicate_clip_dedupe(self):
        root = helpers.temp_data_dir(self)
        clipped_id, _, _ = receive(
            root, key="bad-clip", seed=3, make_kwargs={"wav_overrides": {"p1_near": helpers.wav_clipped()}}
        )
        parts_m, parts_f = helpers.make_batch_parts(key="bad-sha", seed=4)
        parts_m["clips"][0]["sha256"] = "0" * 64
        bad_sha_zip = helpers.build_zip(parts_m, parts_f)
        bad_sha_id, _, _ = receive(root, key="unused", zip_bytes=bad_sha_zip)

        # Dois lotes com os mesmos WAVs (manifestos diferentes) recebidos antes de ingerir.
        dup_a, _, _ = receive(root, key="dup-a", seed=5)
        dup_b, _, _ = receive(root, key="dup-b", seed=5)

        results = {r["batch_id"]: r for r in ingest.run_ingest(root)}
        self.assertEqual(results[clipped_id]["state"], "rejected")
        self.assertIn("bad_audio:clipped", results[clipped_id]["reason"])
        self.assertEqual(results[bad_sha_id]["state"], "rejected")
        self.assertIn("wav_sha_mismatch", results[bad_sha_id]["reason"])
        states = [results[dup_a]["state"], results[dup_b]["state"]]
        self.assertEqual(sorted(states), ["quarantine", "rejected"])
        rejected_dup = dup_a if results[dup_a]["state"] == "rejected" else dup_b
        self.assertEqual(results[rejected_dup]["reason"], "duplicate_clip")

        # Rejeitados estruturais vão para rejected/; duplicata tem corpo apagado.
        conn = storage.connect(root)
        try:
            dup_row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (rejected_dup,)).fetchone()
            self.assertEqual(dup_row["state"], "rejected")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM clips WHERE batch_id=?", (rejected_dup,)).fetchone()[0], 0)
            self.assertEqual(
                (root / "rejected" / f"{dup_row['storage_id']}.zip").exists(),
                False,
            )
            self.assertEqual(len(list((root / "rejected").glob("*.zip"))), 2)
        finally:
            conn.close()
        queue_ids = {q["batch_id"] for q in ingest.queue_data(root)}
        self.assertIn(dup_a if results[dup_a]["state"] == "quarantine" else dup_b, queue_ids)

    def test_zip_hash_mismatch_corrupted_quarantine_and_storage_dedupe(self):
        root = helpers.temp_data_dir(self)
        batch_id, manifest, zip_bytes = receive(root, key="store-dup", seed=6)
        with self.assertRaises(storage.StorageError) as ctx:
            storage.receive_batch(
                root,
                manifest,
                hashlib.sha256(zip_bytes).hexdigest(),
                zip_bytes,
                storage.token_hash("other"),
            )
        self.assertEqual(ctx.exception.code, "DUPLICATE")

        # Corrompe o arquivo em quarentena depois de recebido.
        conn = storage.connect(root)
        try:
            storage_id = conn.execute("SELECT storage_id FROM batches WHERE batch_id=?", (batch_id,)).fetchone()[0]
        finally:
            conn.close()
        p = storage.batch_zip_path(root, "quarantine", storage_id)
        p.write_bytes(p.read_bytes() + b"\x00")
        result = ingest.run_ingest(root)[0]
        self.assertEqual(result["state"], "rejected")
        self.assertEqual(result["reason"], "bad_zip:zip_hash_mismatch")
        self.assertFalse(p.exists())

    def test_optional_asr_flag_only_and_no_transcript(self):
        root = helpers.temp_data_dir(self)
        batch_id, _, _ = receive(root, key="asr", seed=7, include_ambient=True)
        with tempfile.TemporaryDirectory(prefix="lume-voice-asr-bin-") as bin_dir:
            script = Path(bin_dir) / "fake_asr.py"
            script.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys\n"
                "name = os.path.basename(sys.argv[1])\n"
                "if name == 'p2_near.wav':\n"
                "    print('segredo transcrito sem relacao')\n"
                "elif name == 'n1_lume.wav':\n"
                "    print('oi lume')\n"
                "elif name == 'ambient.wav':\n"
                "    print('tres palavras aqui')\n"
                "else:\n"
                "    print('oi lume')\n",
                encoding="utf-8",
            )
            os.chmod(script, 0o700)
            results = ingest.run_ingest(root, asr_cmd=str(script))
        self.assertEqual(results[0]["state"], "quarantine")
        self.assertEqual(results[0]["asr_status"], "done")
        item = ingest.queue_data(root)[0]
        self.assertEqual(item["batch_id"], batch_id)
        self.assertEqual(item["asr_status"], "done")
        flags = set(item["asr_flags"])
        self.assertIn("p2_near_positive_missing_phrase", flags)
        self.assertIn("n1_lume_negative_looks_positive", flags)
        self.assertIn("ambient_speech_suspected", flags)
        self.assertNotIn("p1_near_positive_missing_phrase", flags)
        dump = json.dumps(item)
        self.assertNotIn("segredo", dump)
        conn = storage.connect(root)
        try:
            row = conn.execute("SELECT asr_status, asr_flags FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
            self.assertEqual(row["asr_status"], "done")
            self.assertNotIn("segredo", row["asr_flags"])
        finally:
            conn.close()

        # Comando inexistente vira sinalizador, não veredito; lote segue na fila.
        root2 = helpers.temp_data_dir(self)
        batch2, _, _ = receive(root2, key="asr-missing", seed=8)
        res2 = ingest.run_ingest(root2, asr_cmd="/caminho/inexistente/asr")
        self.assertEqual(res2[0]["state"], "quarantine")
        self.assertEqual(res2[0]["asr_status"], "error")
        item2 = ingest.queue_data(root2)[0]
        self.assertIn("asr_unavailable", item2["asr_flags"])
        self.assertEqual(item2["batch_id"], batch2)

    def test_incoming_orphan_cleanup(self):
        root = helpers.temp_data_dir(self)
        storage.ensure_layout(root)
        old = root / "incoming" / "old.zip.part"
        new = root / "incoming" / "new.zip.part"
        old.write_bytes(b"old")
        new.write_bytes(b"new")
        old_time = time.time() - 25 * 3600
        os.utime(old, (old_time, old_time))
        ingest.run_ingest(root)
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())


if __name__ == "__main__":
    unittest.main()
