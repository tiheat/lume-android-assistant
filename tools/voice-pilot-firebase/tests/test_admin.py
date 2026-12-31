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
            res = core.export_snapshot(self.store, self.blobs, "snapshot-v1-exp", out, now=NOW + timedelta(days=2))
            self.assertEqual(res["files"], 4 * 2 + 2)
            self.assertFalse(res["audio_omitted"])  # 4 zips + 4 manifests + index + splits (SHA256SUMS fora da lista)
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
            core.export_snapshot(self.store, self.blobs, "snapshot-v1-w1", out, now=NOW + timedelta(days=2))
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

    def test_export_omits_audio_after_pilot_end_plus_90d_but_keeps_metadata(self):
        core.create_snapshot(self.store, self.blobs, version="snapshot-v1-late", now=NOW + timedelta(days=1))
        # auto-fim = started+90d; prazo de áudio local = auto-fim+90d = started+180d
        with tempfile.TemporaryDirectory(prefix="lume-wakeword-late-") as tmp:
            # janela pós-fim (após auto-fim, antes de +90d): áudio ainda pode ser exportado
            out_window = Path(tmp) / "window"
            res_w = core.export_snapshot(
                self.store, self.blobs, "snapshot-v1-late", out_window, now=NOW + timedelta(days=100)
            )
            self.assertFalse(res_w["audio_omitted"])
            self.assertEqual(res_w["files"], 4 * 2 + 2)
            self.assertEqual(len(list((out_window / "batches").glob("*.zip"))), 4)
            # now >= fim efetivo+90d: omite ZIPs, mantém manifestos/index/splits sanitizados
            out_late = Path(tmp) / "late"
            res_l = core.export_snapshot(
                self.store, self.blobs, "snapshot-v1-late", out_late, now=NOW + timedelta(days=180)
            )
            self.assertTrue(res_l["audio_omitted"])
            self.assertEqual(res_l["audio_deadline"], core.iso(NOW + timedelta(days=180)))
            self.assertFalse(list((out_late / "batches").glob("*.zip")))
            self.assertEqual(res_l["files"], 4 + 2)  # 4 manifests + index + splits
            self.assertTrue((out_late / "index.json").is_file())
            self.assertTrue((out_late / "splits.json").is_file())
            self.assertEqual(len(list((out_late / "manifests").glob("*.json"))), 4)
            self.assertTrue((out_late / "SHA256SUMS").is_file())

    def test_admin_prune_local_reads_config_and_accepts_offline_end(self):
        import admin

        now = datetime.now(timezone.utc).replace(microsecond=0)
        store = FakeStore()
        seed(store)
        # started_at 200d atrás => auto-fim 110d atrás => áudio vencido há 20d
        store.set(
            "config",
            "pilot",
            {**store.get("config", "pilot"), "pilot_started_at": core.iso(now - timedelta(days=200))},
        )
        with tempfile.TemporaryDirectory(prefix="lume-wakeword-admin-prune-") as tmp:
            out = Path(tmp)
            (out / "batches").mkdir()
            (out / "manifests").mkdir()
            audio = out / "batches" / "a.zip"
            wav = out / "clip.wav"
            meta = out / "manifests" / "a.json"
            for f in (audio, wav, meta):
                f.write_bytes(b"x")
            args = Namespace(dir=str(out), all=False, pilot_ended_at=None)
            with mock.patch.object(admin, "_setup_runtime", return_value=(store, FakeBlobStore())), contextlib.redirect_stdout(io.StringIO()):
                admin.cmd_prune_local(args)
            self.assertFalse(audio.exists())
            self.assertFalse(wav.exists())
            self.assertTrue(meta.exists())
            # override offline: não precisa de Firestore e é tratado como fim do piloto
            audio2 = out / "batches" / "b.zip"
            audio2.write_bytes(b"y")
            args2 = Namespace(
                dir=str(out),
                all=False,
                pilot_ended_at=core.iso(now - timedelta(days=91)),
            )
            with mock.patch.object(admin, "_setup_runtime", side_effect=AssertionError("nao deve ler Firestore")), contextlib.redirect_stdout(io.StringIO()):
                admin.cmd_prune_local(args2)
            self.assertFalse(audio2.exists())
            self.assertTrue(meta.exists())

    def test_prune_local_uses_effective_end_deadlines_and_never_forces(self):
        with tempfile.TemporaryDirectory(prefix="lume-wakeword-prune-") as tmp:
            out = Path(tmp) / "snapshot-v1-prune"
            (out / "batches").mkdir(parents=True)
            (out / "manifests").mkdir()
            (out / "nested").mkdir()
            old = out / "batches" / "old.zip"
            wav = out / "nested" / "clip.wav"
            meta = out / "index.json"
            manifest = out / "manifests" / "b.json"
            sums = out / "SHA256SUMS"
            for f in (old, wav, meta, manifest, sums):
                f.write_bytes(b"x")
            # mtime antigo não antecipa a purga: o prazo é fim efetivo do piloto
            past = (NOW - timedelta(days=500)).timestamp()
            os.utime(old, (past, past))
            os.utime(wav, (past, past))
            # auto-fim: started NOW -> fim efetivo NOW+90d; áudio NOW+180d; metadados +2a do fim
            end = NOW + timedelta(days=90)
            audio_deadline = end + timedelta(days=90)
            metadata_deadline = end.replace(year=end.year + 2)
            # antes do prazo de áudio: nada é removido, nem com all_files=True
            res0 = core.prune_local(
                out, now=NOW + timedelta(days=179), all_files=True, pilot_started_at=core.iso(NOW)
            )
            self.assertFalse(res0["audio_due"])
            self.assertFalse(res0["metadata_due"])
            self.assertEqual(res0["removed"], 0)
            self.assertEqual(res0["audio_deferred"], 2)
            self.assertEqual(res0["metadata_deferred"], 3)
            self.assertEqual(res0["audio_deadline"], core.iso(audio_deadline))
            for f in (old, wav, meta, manifest, sums):
                self.assertTrue(f.exists())
            # no prazo de áudio: remove ZIP/WAV, preserva metadados/índices
            res1 = core.prune_local(
                out, now=audio_deadline, pilot_started_at=core.iso(NOW)
            )
            self.assertTrue(res1["audio_due"])
            self.assertEqual(res1["removed_audio"], 2)
            self.assertEqual(res1["removed_metadata"], 0)
            self.assertFalse(old.exists())
            self.assertFalse(wav.exists())
            self.assertTrue(meta.exists())
            self.assertTrue(manifest.exists())
            self.assertTrue(sums.exists())
            # antes de +2a: --all não remove metadados
            res2 = core.prune_local(
                out,
                now=metadata_deadline - timedelta(seconds=1),
                all_files=True,
                pilot_started_at=core.iso(NOW),
            )
            self.assertFalse(res2["metadata_due"])
            self.assertEqual(res2["removed"], 0)
            self.assertTrue(meta.exists())
            # em fim+2a: metadados/índices removidos (default também remove)
            res3 = core.prune_local(
                out, now=metadata_deadline, pilot_started_at=core.iso(NOW)
            )
            self.assertTrue(res3["metadata_due"])
            self.assertEqual(res3["removed_metadata"], 3)
            self.assertFalse(meta.exists())
            self.assertFalse(manifest.exists())
            self.assertFalse(sums.exists())
            self.assertFalse((out / "batches").exists())
            self.assertFalse((out / "manifests").exists())
            # com fim explícito, usa o mesmo effective_end (cap start+90d)
            res4 = core.prune_local(
                out,
                now=NOW + timedelta(days=10 + 90),
                pilot_started_at=core.iso(NOW),
                pilot_ended_at=core.iso(NOW + timedelta(days=10)),
            )
            self.assertTrue(res4["audio_due"])
            self.assertEqual(res4["effective_end"], core.iso(NOW + timedelta(days=10)))
            # sem datas do piloto recusa
            with self.assertRaises(core.SnapshotError) as exc:
                core.prune_local(out, now=NOW)
            self.assertEqual(exc.exception.code, "pilot_dates_missing")
            # --all em pasta vazia/pós-prazo não falha
            res5 = core.prune_local(
                out, now=metadata_deadline, all_files=True, pilot_started_at=core.iso(NOW)
            )
            self.assertEqual(res5["removed"], 0)
        with self.assertRaises(core.SnapshotError) as ctx:
            core.prune_local(ROOT, now=NOW, pilot_started_at=core.iso(NOW))
        self.assertEqual(ctx.exception.code, "out_inside_repo")


if __name__ == "__main__":
    unittest.main()
