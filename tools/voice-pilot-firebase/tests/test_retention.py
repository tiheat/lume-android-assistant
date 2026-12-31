import copy
import hashlib
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "functions"))
sys.path.insert(0, str(ROOT / "tests"))

import core  # noqa: E402
import helpers  # noqa: E402
from fakes import FakeAuthAdmin, FakeBlobStore, FakeSecretsAdmin, FakeStore  # noqa: E402

NOW = datetime(2026, 12, 28, 18, 0, 0, tzinfo=timezone.utc)
START = NOW
KEYS = core.HmacKeys("uid-secret-0123456789abcdef0123456789", "main-secret-0123456789abcdef0123456789")


def token_for(key: str) -> str:
    return ("tok_" + key.replace(":", "_") + "_" + "x" * 48)[:64]


def seed(store, **overrides):
    cfg = {
        "enabled": True,
        "global_cap": 200,
        "invite_required": False,
        "accepted_consent_versions": [core.CONSENT_VERSION],
        "pilot_started_at": core.iso(START),
        "pilot_ended_at": None,
        "pilot_planned_end_at": None,
    }
    cfg.update(overrides)
    store.set("config", "pilot", cfg)
    store.set("config", "counters", {"active_count": 0})


def payload_for(manifest, data, token=None):
    return {
        "batch_id": manifest["batch_id"],
        "session_id": manifest["session_id"],
        "install_id": manifest["install_id"],
        "consent_version": manifest["consent"]["version"],
        "zip_size": len(data),
        "zip_sha256": hashlib.sha256(data).hexdigest(),
        "delete_token": token or token_for(manifest["batch_id"]),
    }


def approve_batch(store, blobs, uid="u1", key="a", seed_n=1, when=NOW):
    manifest, files = helpers.make_batch_parts(key=key, seed=seed_n)
    data = helpers.build_zip(manifest, files)
    payload = payload_for(manifest, data)
    prepared = core.prepare_contribution(store, blobs, KEYS, uid, payload, now=when)
    bid = manifest["batch_id"]
    blobs.put("incoming", bid, data)
    core.complete_contribution(store, blobs, KEYS, uid, {"batch_id": bid, "delete_token": payload["delete_token"]}, now=when)
    core.moderate_batch(store, blobs, bid, "approved", now=when)
    return bid, manifest, payload, data


def run(store, blobs, now, auth=None, secrets=None):
    auth = auth or FakeAuthAdmin()
    secrets = secrets or FakeSecretsAdmin()
    return core.run_retention(store, blobs, auth, secrets, now=now)


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.blobs = FakeBlobStore()
        seed(self.store)

    def test_pending_24h_expires_and_releases_quota_hash_and_counter(self):
        manifest, files = helpers.make_batch_parts(key="pending")
        data = helpers.build_zip(manifest, files)
        payload = payload_for(manifest, data)
        core.prepare_contribution(self.store, self.blobs, KEYS, "u1", payload, now=NOW)
        bid = manifest["batch_id"]
        self.blobs.put("incoming", bid, data)
        self.assertEqual(self.store.get("config", "counters")["active_count"], 1)
        self.assertEqual(self.store.get("uid_limits", KEYS.uid("u1"))["pending_count"], 1)
        # ainda dentro de 24h não remove
        res = run(self.store, self.blobs, NOW + timedelta(hours=23))
        self.assertEqual(res["pending_expired"], 0)
        self.assertIsNotNone(self.store.get("batches", bid))
        res = run(self.store, self.blobs, NOW + timedelta(hours=25))
        self.assertEqual(res["pending_expired"], 1)
        self.assertIsNone(self.store.get("batches", bid))
        self.assertIsNone(self.store.get("zip_hashes", hashlib.sha256(data).hexdigest()))
        self.assertIsNone(self.blobs.head("incoming", bid))
        # reconcile counters no final da mesma rotina
        counters = self.store.get("config", "counters")
        self.assertEqual(counters["active_count"], 0)
        self.assertEqual(self.store.get("uid_limits", KEYS.uid("u1"))["pending_count"], 0)

    def test_quarantine_30d_then_rejected_7d_anonimiza_e_apaga(self):
        bid, manifest, payload, data = approve_batch(self.store, self.blobs, uid="u1", key="q", seed_n=2)
        # força estado quarantine original (volta aprovação manual) para testar expiração de 30d
        b = self.store.get("batches", bid)
        b["state"] = "quarantine"
        b.pop("snapshot_id", None)
        self.store.set("batches", bid, b)
        self.store.set("config", "counters", {"active_count": 1})
        # coloca de volta em quarantine
        self.blobs.delete("approved", bid)
        self.blobs.put("quarantine", bid, data)
        received = b["received_at"]
        t_after_30 = datetime(2026, 12, 28, 18, 0, 0, tzinfo=timezone.utc) + timedelta(days=30, minutes=1)
        res = run(self.store, self.blobs, t_after_30)
        self.assertEqual(res["quarantine_rejected"], 1)
        self.assertEqual(res["quarantine_audio_removed"], 1)
        b2 = self.store.get("batches", bid)
        self.assertEqual(b2["state"], "rejected")
        self.assertEqual(b2["reason"], "quarantine_expired")
        self.assertIsNone(self.blobs.head("quarantine", bid))
        self.assertIsNone(b2.get("manifest_sanitized"))
        for field in ("owner_hmac", "contributor_id", "install_key", "session_key", "device_model", "android_api"):
            self.assertIsNone(b2.get(field))
        self.assertEqual(self.store.get("config", "counters")["active_count"], 0)
        # 6 dias depois ainda mantém metadados; 8 dias depois limpa
        run(self.store, self.blobs, t_after_30 + timedelta(days=6))
        self.assertIsNotNone(self.store.get("batches", bid))
        res2 = run(self.store, self.blobs, t_after_30 + timedelta(days=8))
        self.assertEqual(res2["rejected_removed"], 1)
        self.assertEqual(res2["rejected_anonymized"], 1)
        b3 = self.store.get("batches", bid)
        self.assertEqual(b3["state"], "rejected")
        self.assertEqual(len(b3["clip_hashes"]), 18)
        self.assertIsNone(b3.get("manifest_sanitized"))

    def test_rejected_7d_removes_audio_indexes_hashes_and_anonymizes(self):
        # rejeição por áudio inválido (manifesto válido) -> guarda em rejected/ e indexa SHAs no cleanup
        manifest, files = helpers.make_batch_parts(key="rej", wav_overrides={"p1_near": helpers.wav_clipped()})
        data = helpers.build_zip(manifest, files)
        payload = payload_for(manifest, data)
        core.prepare_contribution(self.store, self.blobs, KEYS, "u1", payload, now=NOW)
        bid = manifest["batch_id"]
        self.blobs.put("incoming", bid, data)
        with self.assertRaises(core.CoreError) as ctx:
            core.complete_contribution(self.store, self.blobs, KEYS, "u1", {"batch_id": bid, "delete_token": payload["delete_token"]}, now=NOW)
        self.assertEqual(ctx.exception.error, "BAD_AUDIO")
        self.assertIsNotNone(self.blobs.head("rejected", bid))
        b = self.store.get("batches", bid)
        self.assertEqual(b["state"], "rejected")
        self.assertIsNone(b["audio_purged_at"])
        res = run(self.store, self.blobs, NOW + timedelta(days=6))
        self.assertEqual(res["rejected_removed"], 0)
        self.assertIsNotNone(self.blobs.head("rejected", bid))
        res = run(self.store, self.blobs, NOW + timedelta(days=8))
        self.assertEqual(res["rejected_removed"], 1)
        self.assertIsNone(self.blobs.head("rejected", bid))
        b2 = self.store.get("batches", bid)
        self.assertIsNotNone(b2["audio_purged_at"])
        self.assertIsNone(b2.get("manifest_sanitized"))
        for field in ("owner_hmac", "contributor_id", "install_key", "session_key", "device_model", "android_api"):
            self.assertIsNone(b2.get(field))
        # SHA dos 18 clipes indexados a partir do manifesto do ZIP
        self.assertEqual(len(b2["clip_hashes"]), 18)
        for h in b2["clip_hashes"]:
            self.assertEqual(self.store.get("clip_hashes", h)["batch_id"], bid)

    def test_auto_end_at_90_days_and_audio_removed_at_180_days_plus_auth_and_secret(self):
        ids = []
        for i, uid in enumerate(("c1", "c2", "c3")):
            bid, manifest, payload, data = approve_batch(self.store, self.blobs, uid=uid, key=f"c{i}", seed_n=10 + i, when=START)
            ids.append((bid, manifest, data))
        snap = core.create_snapshot(self.store, self.blobs, version="snapshot-v1-test", now=START + timedelta(days=1))
        self.assertEqual(snap["counts"]["batches"], 3)
        auth = FakeAuthAdmin(users=3)
        secrets = FakeSecretsAdmin()
        # 179 dias: ainda mantém áudio
        res = run(self.store, self.blobs, START + timedelta(days=179), auth=auth, secrets=secrets)
        self.assertEqual(res["effective_pilot_end"], core.iso(START + timedelta(days=90)))
        self.assertTrue(res["auto_pilot_end"])
        self.assertFalse(res["post_pilot_purged"])
        self.assertEqual(auth.delete_calls, 0)
        for bid, manifest, data in ids:
            self.assertIsNotNone(self.blobs.head("approved", bid))
            b = self.store.get("batches", bid)
            self.assertEqual(b["state"], "approved")
            self.assertEqual(b["manifest_sanitized"]["install_key"], KEYS.install(manifest["install_id"]))
        # 180 dias: purga total de áudio + Auth + segredo uid
        res = run(self.store, self.blobs, START + timedelta(days=180), auth=auth, secrets=secrets)
        self.assertTrue(res["post_pilot_purged"])
        self.assertEqual(res["auth_users_deleted"], 3)
        self.assertEqual(res["uid_secret_versions_destroyed"], 1)
        self.assertEqual(auth.delete_calls, 1)
        self.assertEqual(secrets.destroy_calls, 1)
        self.assertEqual(res.get("pilot_disabled"), True)
        self.assertIs(self.store.get("config", "pilot").get("enabled"), False)
        for bid, manifest, data in ids:
            for prefix in core.PREFIXES:
                self.assertIsNone(self.blobs.head(prefix, bid))
            b = self.store.get("batches", bid)
            self.assertEqual(b["state"], "approved")
            self.assertIsNotNone(b["manifest_sanitized"])
            self.assertNotIn("install_key", b["manifest_sanitized"])
            self.assertNotIn("session_key", b["manifest_sanitized"])
            self.assertEqual(b["manifest_sanitized"]["batch_id"], bid)
            self.assertEqual(b["manifest_sanitized"]["consent"], {"version": core.CONSENT_VERSION, "license": "CC0-1.0"})
            dumped = json.dumps(b)
            for raw in (manifest["install_id"], manifest["session_id"], manifest["consent"]["accepted_at"], "SM-A325M"):
                self.assertNotIn(raw, dumped)
            for field in ("owner_hmac", "contributor_id", "install_key", "session_key", "device_model", "android_api"):
                self.assertIsNone(b.get(field))
        # snapshot preserva índices HMAC e metadados
        snap_after = self.store.get("snapshots", "snapshot-v1-test")
        self.assertIsNotNone(snap_after)
        self.assertEqual(len(snap_after["index_json"]["batches"]), 3)
        for row in snap_after["index_json"]["batches"]:
            self.assertEqual(len(row["contributor_id"]), 64)
            self.assertEqual(len(row["session_key"]), 64)
            self.assertNotIn("install_id", row)
            self.assertNotIn("session_id", row)
        # +2 anos do fim efetivo (90d + 730d = 820d do início): remove metadados/tombstones/hashes
        end = START + timedelta(days=90)
        meta_cutoff = end.replace(year=end.year + 2) + timedelta(seconds=1)
        res2 = run(self.store, self.blobs, meta_cutoff, auth=auth, secrets=secrets)
        self.assertTrue(res2["metadata_expired"])
        self.assertEqual(self.store.list("batches"), {})
        self.assertEqual(self.store.list("snapshots"), {})
        self.assertEqual(self.store.list("zip_hashes"), {})
        self.assertEqual(self.store.list("clip_hashes"), {})
        self.assertEqual(self.store.list("snapshots/snapshot-v1-test/index"), {})

    def test_explicit_pilot_ended_at_governs_cutoff(self):
        seed(self.store, pilot_ended_at=core.iso(START + timedelta(days=10)))
        bid, manifest, payload, data = approve_batch(self.store, self.blobs, uid="u1", key="ended", seed_n=20)
        # fim+90 = START+100d
        res = run(self.store, self.blobs, START + timedelta(days=99))
        self.assertFalse(res["post_pilot_purged"])
        self.assertIsNotNone(self.blobs.head("approved", bid))
        res = run(self.store, self.blobs, START + timedelta(days=100))
        self.assertTrue(res["post_pilot_purged"])
        self.assertEqual(res["effective_pilot_end"], core.iso(START + timedelta(days=10)))
        self.assertIsNone(self.blobs.head("approved", bid))
        # metadados expiram em START+10d+730d
        end = START + timedelta(days=10)
        meta_cutoff = end.replace(year=end.year + 2) + timedelta(seconds=1)
        res = run(self.store, self.blobs, meta_cutoff)
        self.assertTrue(res["metadata_expired"])
        self.assertEqual(self.store.list("batches"), {})

    def test_reconciliation_removes_orphans_and_divergent_objects(self):
        old_ts = core.iso(NOW - timedelta(hours=2))
        bid_a, _, _, data_a = approve_batch(self.store, self.blobs, uid="u1", key="rec-a", seed_n=30)
        # PUT tardio na URL ainda válida após complete -> incoming/ de lote aprovado (>1h)
        self.blobs.put("incoming", bid_a, data_a, updated=old_ts)
        # cópia órfã em quarantine do mesmo lote aprovado (>1h)
        self.blobs.put("quarantine", bid_a, data_a, updated=old_ts)
        # lote pendente com cópia órfã em quarantine (crash entre copy e transação), >1h
        m_p, f_p = helpers.make_batch_parts(key="rec-p", seed=31)
        z_p = helpers.build_zip(m_p, f_p)
        payload_p = payload_for(m_p, z_p)
        core.prepare_contribution(self.store, self.blobs, KEYS, "u2", payload_p, now=NOW)
        bid_p = m_p["batch_id"]
        self.blobs.put("incoming", bid_p, z_p, updated=old_ts)
        self.blobs.put("quarantine", bid_p, z_p, updated=old_ts)
        # objetos órfãos sem lote (>1h)
        ghost1 = helpers.det_uuid("ghost")
        ghost2 = helpers.det_uuid("ghost2")
        self.blobs.put("approved", ghost1, b"x", updated=old_ts)
        self.blobs.put("rejected", ghost2, b"x", updated=old_ts)
        res = run(self.store, self.blobs, NOW + timedelta(minutes=5))
        self.assertIsNone(self.blobs.head("incoming", bid_a))
        self.assertIsNone(self.blobs.head("quarantine", bid_a))
        self.assertIsNotNone(self.blobs.head("approved", bid_a))  # esperado permanece
        self.assertIsNotNone(self.blobs.head("incoming", bid_p))  # pending esperado permanece
        self.assertIsNone(self.blobs.head("quarantine", bid_p))  # órfão do crash removido
        self.assertIsNone(self.blobs.head("approved", ghost1))
        self.assertIsNone(self.blobs.head("rejected", ghost2))
        self.assertGreaterEqual(res["reconciled_objects_removed"], 5)
        self.assertEqual(res["reconcile_skipped_recent"], 0)
        self.assertEqual(res["missing_objects"], 0)

    def test_reconciliation_preserves_recent_orphans_and_counts_missing(self):
        # órfãos recém-criados (copy→transação em andamento / PUT tardio) não são apagados
        bid_a, _, _, data_a = approve_batch(self.store, self.blobs, uid="u1", key="rec-new", seed_n=32)
        self.blobs.put("incoming", bid_a, data_a, updated=core.iso(NOW + timedelta(minutes=1)))
        ghost = helpers.det_uuid("ghost-recent")
        self.blobs.put("approved", ghost, b"x", updated=core.iso(NOW + timedelta(minutes=1)))
        m_p, f_p = helpers.make_batch_parts(key="rec-new-p", seed=33)
        z_p = helpers.build_zip(m_p, f_p)
        payload_p = payload_for(m_p, z_p)
        core.prepare_contribution(self.store, self.blobs, KEYS, "u2", payload_p, now=NOW)
        bid_p = m_p["batch_id"]
        self.blobs.put("incoming", bid_p, z_p, updated=core.iso(NOW))
        # cópia órfã recente em quarantine de lote pendente (crash entre copy e tx)
        self.blobs.put("quarantine", bid_p, z_p, updated=core.iso(NOW + timedelta(minutes=1)))
        res = run(self.store, self.blobs, NOW + timedelta(minutes=30))
        self.assertEqual(res["reconciled_objects_removed"], 0)
        self.assertEqual(res["reconcile_skipped_recent"], 3)
        self.assertIsNotNone(self.blobs.head("incoming", bid_a))
        self.assertIsNotNone(self.blobs.head("quarantine", bid_p))
        self.assertIsNotNone(self.blobs.head("approved", ghost))
        self.assertIsNotNone(self.blobs.head("incoming", bid_p))
        # depois de >1h os mesmos órfãos são removidos (batch pendente continua com incoming)
        res2 = run(self.store, self.blobs, NOW + timedelta(hours=2))
        self.assertEqual(res2["reconciled_objects_removed"], 3)
        self.assertIsNone(self.blobs.head("incoming", bid_a))
        self.assertIsNone(self.blobs.head("quarantine", bid_p))
        self.assertIsNone(self.blobs.head("approved", ghost))
        self.assertIsNotNone(self.blobs.head("incoming", bid_p))
        # objeto esperado ausente é apenas contado (não altera o lote)
        self.blobs.delete("incoming", bid_p)
        res3 = run(self.store, self.blobs, NOW + timedelta(hours=2, minutes=5))
        self.assertGreaterEqual(res3["missing_objects"], 1)
        self.assertEqual(self.store.get("batches", bid_p)["state"], "pending_upload")
        self.assertEqual(self.store.get("batches", bid_a)["state"], "approved")

    def test_effective_end_cap_and_config_update_immutability(self):
        cfg = {"pilot_started_at": core.iso(START), "pilot_ended_at": core.iso(START + timedelta(days=200))}
        end, _planned, auto = core.effective_pilot_end(cfg)
        self.assertEqual(core.iso(end), core.iso(START + timedelta(days=90)))
        self.assertTrue(auto)
        # admin/core não alteram pilot_started_at após definido
        with self.assertRaises(core.CoreError) as ctx:
            core.apply_config_update(
                {"pilot_started_at": core.iso(START), "enabled": True},
                started_at=core.iso(START + timedelta(days=1)),
            )
        self.assertEqual(ctx.exception.reason, "pilot_started_immutable")
        same = core.apply_config_update(
            {"pilot_started_at": core.iso(START), "enabled": True},
            started_at=core.iso(START),
        )
        self.assertEqual(same["pilot_started_at"], core.iso(START))
        # pilot_ended_at não pode passar do teto start+90d
        with self.assertRaises(core.CoreError) as ctx:
            core.apply_config_update(
                {"pilot_started_at": core.iso(START), "enabled": True},
                ended_at=core.iso(START + timedelta(days=90, seconds=1)),
            )
        self.assertEqual(ctx.exception.reason, "pilot_ended_exceeds_cap")
        ok = core.apply_config_update(
            {"pilot_started_at": core.iso(START), "enabled": True},
            ended_at=core.iso(START + timedelta(days=90)),
        )
        self.assertEqual(ok["pilot_ended_at"], core.iso(START + timedelta(days=90)))
        # preparar depois do fim explícito ou do auto-fim é recusado
        m, f = helpers.make_batch_parts(key="after-end")
        z = helpers.build_zip(m, f)
        payload = payload_for(m, z)
        self.store.set("config", "pilot", {**self.store.get("config", "pilot"), "pilot_started_at": core.iso(START), "pilot_ended_at": core.iso(START + timedelta(days=10))})
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(self.store, self.blobs, KEYS, "u-late", payload, now=START + timedelta(days=10))
        self.assertEqual((ctx.exception.https_code, ctx.exception.error), ("unavailable", "UNAVAILABLE"))
        self.assertEqual(ctx.exception.reason, "pilot_ended")
        # auto-fim em started+90d também recusa mesmo com enabled=true
        self.store.set("config", "pilot", {**self.store.get("config", "pilot"), "pilot_ended_at": None, "enabled": True})
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(self.store, self.blobs, KEYS, "u-late", payload, now=START + timedelta(days=90))
        self.assertEqual(ctx.exception.reason, "pilot_ended")

    def test_counters_reconciled_and_tombstones_after_delete_kept_until_2y(self):
        bid, manifest, payload, data = approve_batch(self.store, self.blobs, uid="u1", key="tomb", seed_n=40)
        core.delete_contribution(self.store, self.blobs, KEYS, "u1", {"batch_id": bid, "delete_token": payload["delete_token"]}, now=NOW + timedelta(hours=1))
        self.store.set("config", "counters", {"active_count": 99})
        res = run(self.store, self.blobs, NOW + timedelta(hours=2))
        self.assertEqual(res["active_count_reconciled"], 0)
        self.assertEqual(self.store.get("config", "counters")["active_count"], 0)
        # tombstone persiste até 2 anos pós-fim (820d c/ auto-fim)
        b = self.store.get("batches", bid)
        self.assertEqual(b["state"], "deleted")
        res = run(self.store, self.blobs, START + timedelta(days=819))
        self.assertFalse(res["metadata_expired"])
        self.assertIsNotNone(self.store.get("batches", bid))
        end = START + timedelta(days=90)
        meta_cutoff = end.replace(year=end.year + 2) + timedelta(seconds=1)
        res = run(self.store, self.blobs, meta_cutoff)
        self.assertTrue(res["metadata_expired"])
        self.assertIsNone(self.store.get("batches", bid))
        self.assertIsNone(self.store.get("zip_hashes", b["zip_sha256"]))


if __name__ == "__main__":
    unittest.main()
