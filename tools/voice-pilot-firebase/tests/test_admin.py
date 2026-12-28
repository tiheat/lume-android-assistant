import contextlib
import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from argparse import Namespace
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "functions"))
sys.path.insert(0, str(ROOT / "tests"))

import core  # noqa: E402
import helpers  # noqa: E402
from fakes import FakeAuthAdmin, FakeBlobStore, FakeSecretsAdmin, FakeStore  # noqa: E402

NOW = datetime(2026, 12, 28, 18, 0, 0, tzinfo=timezone.utc)
KEYS = core.HmacKeys("uid-secret-0123456789abcdef0123456789", "main-secret-0123456789abcdef0123456789")


def token_for(key: str) -> str:
    return ("tok_" + key.replace(":", "_") + "_" + "x" * 48)[:64]


def seed(store):
    store.set(
        "config",
        "pilot",
        {
            "enabled": True,
            "global_cap": 200,
            "invite_required": False,
            "accepted_consent_versions": [core.CONSENT_VERSION],
            "pilot_started_at": core.iso(NOW),
            "pilot_ended_at": None,
            "pilot_planned_end_at": None,
        },
    )
    store.set("config", "counters", {"active_count": 0})


def make_approved(store, blobs, uid, key, seed_n, include_ambient=False):
    manifest, files = helpers.make_batch_parts(key=key, seed=seed_n, include_ambient=include_ambient)
    data = helpers.build_zip(manifest, files)
    token = token_for(key)
    payload = {
        "batch_id": manifest["batch_id"],
        "session_id": manifest["session_id"],
        "install_id": manifest["install_id"],
        "consent_version": manifest["consent"]["version"],
        "zip_size": len(data),
        "zip_sha256": hashlib.sha256(data).hexdigest(),
        "delete_token": token,
    }
    core.prepare_contribution(store, blobs, KEYS, uid, payload, now=NOW)
    bid = manifest["batch_id"]
    blobs.put("incoming", bid, data)
    core.complete_contribution(
        store, blobs, KEYS, uid, {"batch_id": bid, "delete_token": token}, now=NOW
    )
    core.moderate_batch(store, blobs, bid, "approved", now=NOW)
    return bid, manifest, payload, data


class AdminSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.blobs = FakeBlobStore()
        seed(self.store)
        self.items = {}
        # 3 contribuidores; c1 com 2 sessões
        for key, uid, seed_n in (
            ("c1s1", "uid-c1", 1),
            ("c1s2", "uid-c1", 2),
            ("c2", "uid-c2", 3),
            ("c3", "uid-c3", 4),
        ):
            self.items[key] = make_approved(
                self.store, self.blobs, uid, key, seed_n, include_ambient=(key == "c1s2")
            )

    def test_moderation_moves_object_audits_and_limits(self):
        for key, (bid, _, _, _) in self.items.items():
            b = self.store.get("batches", bid)
            self.assertEqual(b["state"], "approved")
            self.assertIsNotNone(self.blobs.head("approved", bid))
            self.assertIsNone(self.blobs.head("quarantine", bid))
        audits = self.store.list("audit_log")
        self.assertEqual(len(audits), 4)
        # rejeitar um lote em quarentena decrementa contador ativo e mantém áudio 7d
        bid, manifest, payload, data = make_approved(
            self.store, self.blobs, "uid-rej", "rej", 5
        )
        # volta um lote para quarentena para moderar reject
        b = self.store.get("batches", bid)
        b["state"] = "quarantine"
        self.store.set("batches", bid, b)
        self.blobs.delete("approved", bid)
        self.blobs.put("quarantine", bid, data)
        active_before = self.store.get("config", "counters")["active_count"]
        core.moderate_batch(self.store, self.blobs, bid, "rejected", reason="bad_quality", now=NOW + timedelta(minutes=1))
        self.assertEqual(self.store.get("batches", bid)["state"], "rejected")
        self.assertEqual(self.store.get("config", "counters")["active_count"], active_before - 1)
        self.assertIsNotNone(self.blobs.head("rejected", bid))
        self.assertIsNone(self.blobs.head("quarantine", bid))
        with self.assertRaises(core.CoreError) as ctx:
            core.moderate_batch(self.store, self.blobs, bid, "approved", now=NOW)
        self.assertEqual(ctx.exception.error, "BAD_REQUEST")

    def test_snapshot_sanitized_and_immutable(self):
        res = core.create_snapshot(self.store, self.blobs, version="snapshot-v1-t1", now=NOW + timedelta(days=1))
        self.assertEqual(res["counts"]["batches"], 4)
        self.assertEqual(res["counts"]["contributors"], 3)
        self.assertEqual(res["heldout_contributors"], 2)
        snap = self.store.get("snapshots", "snapshot-v1-t1")
        self.assertIsNotNone(snap)
        self.assertEqual(snap["index_sha256"], core.sha256_hex(
            (json.dumps(snap["index_json"], indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode()
        ))
        index_docs = self.store.list("snapshots/snapshot-v1-t1/index")
        self.assertEqual(len(index_docs), 4)
        for rec in index_docs.values():
            self.assertIn("contributor_id", rec)
            self.assertEqual(len(rec["contributor_id"]), 64)
            self.assertEqual(len(rec["session_key"]), 64)
            self.assertNotIn("install_id", rec)
            self.assertNotIn("session_id", rec)
            self.assertNotIn("device", rec)
            self.assertEqual(rec["consent"]["license"], "CC0-1.0")
            self.assertNotIn("accepted_at", rec["consent"])
        splits = self.store.get("snapshots/snapshot-v1-t1/splits", "splits")
        self.assertEqual(splits["heldout_contributors"], 2)
        self.assertTrue(splits["partitions"]["val"])
        self.assertTrue(splits["partitions"]["test"])
        self.assertTrue(splits["partitions"]["train"])
        # imutável: snapshot duplicado recusa e DELETE por token vira SNAPSHOTTED
        with self.assertRaises(core.SnapshotError) as ctx:
            core.create_snapshot(self.store, self.blobs, version="snapshot-v1-t1", now=NOW)
        self.assertEqual(ctx.exception.code, "already_exists")
        bid, manifest, payload, data = self.items["c1s1"]
        with self.assertRaises(core.CoreError) as ctx:
            core.delete_contribution(self.store, self.blobs, KEYS, "uid-c1", {"batch_id": bid, "delete_token": payload["delete_token"]}, now=NOW + timedelta(days=2))
        self.assertEqual((ctx.exception.https_code, ctx.exception.error), ("failed-precondition", "SNAPSHOTTED"))
        self.assertIsNotNone(self.blobs.head("approved", bid))

    def test_export_local_sanitized_outside_repo_and_checksums(self):
        core.create_snapshot(self.store, self.blobs, version="snapshot-v1-exp", now=NOW + timedelta(days=1))
        with tempfile.TemporaryDirectory(prefix="lume-wakeword-test-") as tmp:
            out = Path(tmp) / "snapshot-v1-exp"
            res = core.export_snapshot(self.store, self.blobs, "snapshot-v1-exp", out)
            self.assertEqual(res["files"], 4 * 2 + 2)  # 4 zips + 4 manifests + index + splits (SHA256SUMS fora da lista)
            self.assertTrue((out / "index.json").is_file())
            self.assertTrue((out / "splits.json").is_file())
            self.assertTrue((out / "SHA256SUMS").is_file())
            self.assertEqual(stat.S_IMODE((out / "index.json").stat().st_mode), 0o600)
            for key, (bid, manifest, payload, data) in self.items.items():
                self.assertEqual((out / "batches" / f"{bid}.zip").read_bytes(), data)
                m = json.loads((out / "manifests" / f"{bid}.json").read_text())
                self.assertNotIn("install_id", m)
                self.assertNotIn("session_id", m)
                self.assertNotIn("device", m)
                self.assertNotIn("accepted_at", json.dumps(m))
                self.assertNotIn(manifest["install_id"], json.dumps(m))
            sums_lines = (out / "SHA256SUMS").read_text().splitlines()
            self.assertEqual(len(sums_lines), res["files"])
            for line in sums_lines:
                digest, name = line.split("  ", 1)
                self.assertEqual(core.sha256_hex((out / name).read_bytes()), digest)
        with self.assertRaises(core.SnapshotError) as ctx:
            core.export_snapshot(self.store, self.blobs, "snapshot-v1-exp", ROOT / "inside-repo")
        self.assertEqual(ctx.exception.code, "out_inside_repo")

    def test_withdraw_after_snapshot_deletes_audio_local_and_future_snapshot_excludes(self):
        core.create_snapshot(self.store, self.blobs, version="snapshot-v1-w1", now=NOW + timedelta(days=1))
        with tempfile.TemporaryDirectory(prefix="lume-wakeword-test-") as tmp:
            out = Path(tmp) / "snapshot-v1-w1"
            core.export_snapshot(self.store, self.blobs, "snapshot-v1-w1", out)
            bid, manifest, payload, data = self.items["c1s1"]
            self.assertTrue((out / "batches" / f"{bid}.zip").is_file())
            res = core.withdraw_batch(
                self.store,
                self.blobs,
                bid,
                reason="owner_request",
                request_id="LGPD-1",
                export_dir=out,
                now=NOW + timedelta(days=3),
            )
            self.assertEqual(res["state"], "withdrawn")
            self.assertTrue(res["had_snapshot"])
            self.assertEqual(res["local_files_removed"], 2)
            self.assertIsNone(self.blobs.head("approved", bid))
            b = self.store.get("batches", bid)
            self.assertEqual(b["state"], "withdrawn")
            self.assertEqual(b["snapshot_id"], "snapshot-v1-w1")
            for field in ("owner_hmac", "contributor_id", "install_key", "session_key", "device_model", "android_api", "manifest_sanitized"):
                self.assertIsNone(b.get(field))
            self.assertTrue(self.store.get("withdrawals", bid))
            self.assertFalse((out / "batches" / f"{bid}.zip").exists())
            self.assertFalse((out / "manifests" / f"{bid}.json").exists())
            # idempotente
            again = core.withdraw_batch(self.store, self.blobs, bid, reason="owner_request", now=NOW + timedelta(days=4))
            self.assertTrue(again["already"])
            # exclusão por token após retirada não devolve recibo de upload; delete idempotente
            # (estado withdrawn com snapshot não permite DELETE do app)
            # futuros snapshots excluem lotes withdrawn
            for key, uid, seed_n in (("n1", "uid-n1", 11), ("n2", "uid-n2", 12), ("n3", "uid-n3", 13)):
                make_approved(self.store, self.blobs, uid, key, seed_n)
            w_bid, _, w_payload, _ = make_approved(self.store, self.blobs, "uid-n4", "n4", 14)
            w2 = make_approved(self.store, self.blobs, "uid-n5", "n5", 15)
            core.withdraw_batch(self.store, self.blobs, w_bid, reason="owner_request", now=NOW + timedelta(days=4))
            snap2 = core.create_snapshot(self.store, self.blobs, version="snapshot-v1-w2", now=NOW + timedelta(days=5))
            index2 = self.store.list("snapshots/snapshot-v1-w2/index")
            self.assertNotIn(w_bid, index2)
            self.assertNotIn(bid, index2)
            self.assertIn(w2[0], index2)
            self.assertEqual(snap2["counts"]["batches"], 4)  # n1,n2,n3,n5

    def test_admin_config_blocks_start_change_and_ended_after_cap(self):
        import admin

        store = FakeStore()
        seed(store)
        store.set("config", "counters", {"active_count": 0})
        blobs = FakeBlobStore()
        ctx = contextlib.redirect_stdout(io.StringIO())

        def run_config(**overrides):
            values = {
                "project": None,
                "bucket": None,
                "enabled": None,
                "started_at": None,
                "planned_end_at": None,
                "ended_at": None,
                "global_cap": None,
                "invite_required": None,
            }
            values.update(overrides)
            with mock.patch.object(admin, "_setup_runtime", return_value=(store, blobs)), ctx:
                return admin.cmd_config(Namespace(**values))

        # pilot_started_at definido não pode ser alterado
        with self.assertRaises(core.CoreError) as exc:
            run_config(started_at=core.iso(NOW + timedelta(days=1)))
        self.assertEqual(exc.exception.reason, "pilot_started_immutable")
        # ended_at não pode passar de started_at + 90d
        with self.assertRaises(core.CoreError) as exc:
            run_config(ended_at=core.iso(NOW + timedelta(days=90, seconds=1)))
        self.assertEqual(exc.exception.reason, "pilot_ended_exceeds_cap")
        # limite exato é aceito e fica gravado
        run_config(ended_at=core.iso(NOW + timedelta(days=90)))
        stored = store.get("config", "pilot")
        self.assertEqual(stored["pilot_ended_at"], core.iso(NOW + timedelta(days=90)))
        self.assertEqual(stored["pilot_started_at"], core.iso(NOW))
        # enabled continua ajustável (kill switch)
        run_config(enabled="false")
        self.assertIs(store.get("config", "pilot")["enabled"], False)

    def test_prune_local_respects_90d_and_all(self):
        with tempfile.TemporaryDirectory(prefix="lume-wakeword-prune-") as tmp:
            out = Path(tmp)
            (out / "batches").mkdir()
            (out / "manifests").mkdir()
            old = out / "batches" / "old.zip"
            new = out / "batches" / "new.zip"
            idx = out / "index.json"
            old.write_bytes(b"old")
            new.write_bytes(b"new")
            idx.write_text("{}")
            past = (datetime.now(timezone.utc) - timedelta(days=91)).timestamp()
            os.utime(old, (past, past))
            res = core.prune_local(out, now=datetime.now(timezone.utc))
            self.assertEqual(res["removed"], 1)
            self.assertFalse(old.exists())
            self.assertTrue(new.exists())
            self.assertTrue(idx.exists())
            res_all = core.prune_local(out, now=datetime.now(timezone.utc), all_files=True)
            self.assertGreaterEqual(res_all["removed"], 2)
            self.assertFalse(idx.exists())
        with self.assertRaises(core.SnapshotError) as ctx:
            core.prune_local(ROOT)
        self.assertEqual(ctx.exception.code, "out_inside_repo")


if __name__ == "__main__":
    unittest.main()
