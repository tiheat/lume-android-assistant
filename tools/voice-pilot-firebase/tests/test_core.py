import copy
import hashlib
import json
import sys
import unittest
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "functions"))
sys.path.insert(0, str(ROOT / "tests"))

import core  # noqa: E402
import helpers  # noqa: E402
import validate  # noqa: E402
from fakes import FakeAuthAdmin, FakeBlobStore, FakeSecretsAdmin, FakeStore  # noqa: E402

NOW = datetime(2026, 12, 28, 18, 0, 0, tzinfo=timezone.utc)
NOW_ISO = "2026-12-28T18:00:00Z"
KEYS = core.HmacKeys("uid-secret-0123456789abcdef0123456789", "main-secret-0123456789abcdef0123456789")


def token_for(key: str) -> str:
    return ("tok_" + key.replace(":", "_") + "_" + "x" * 48)[:64]


def seed_config(store, **overrides):
    cfg = {
        "enabled": True,
        "global_cap": 200,
        "invite_required": False,
        "accepted_consent_versions": [core.CONSENT_VERSION],
        "pilot_started_at": NOW_ISO,
        "pilot_ended_at": None,
        "pilot_planned_end_at": None,
    }
    cfg.update(overrides)
    store.set("config", "pilot", cfg)
    store.set("config", "counters", {"active_count": 0})


def make_payload(manifest, data, token=None, invite=None):
    payload = {
        "batch_id": manifest["batch_id"],
        "session_id": manifest["session_id"],
        "install_id": manifest["install_id"],
        "consent_version": manifest["consent"]["version"],
        "zip_size": len(data),
        "zip_sha256": hashlib.sha256(data).hexdigest(),
        "delete_token": token or token_for(manifest["batch_id"]),
    }
    if invite is not None:
        payload["invite"] = invite
    return payload


def upload_batch(store, blobs, uid="uid-a", key="default", seed=1, include_ambient=False, now=NOW, put=True, **manifest_kwargs):
    manifest, files = helpers.make_batch_parts(key=key, seed=seed, include_ambient=include_ambient, **manifest_kwargs)
    data = helpers.build_zip(manifest, files)
    token = token_for(key)
    payload = make_payload(manifest, data, token=token)
    prepared = core.prepare_contribution(store, blobs, KEYS, uid, payload, now=now)
    bid = prepared["batch_id"]
    if put:
        blobs.put("incoming", bid, data)
    return prepared, manifest, data, token, payload


def complete_ok(store, blobs, uid, payload, now=NOW):
    return core.complete_contribution(store, blobs, KEYS, uid, {"batch_id": payload["batch_id"], "delete_token": payload["delete_token"]}, now=now)


class PrepareCompleteTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.blobs = FakeBlobStore()
        seed_config(self.store)

    def test_prepare_contract_headers_and_minimization(self):
        manifest, files = helpers.make_batch_parts(key="p1")
        data = helpers.build_zip(manifest, files)
        payload = make_payload(manifest, data)
        res = core.prepare_contribution(self.store, self.blobs, KEYS, "uid-1", payload, now=NOW, ip="203.0.113.7")
        self.assertEqual(res["state"], "pending_upload")
        self.assertFalse(res["idempotent"])
        up = res["upload"]
        self.assertEqual(up["method"], "PUT")
        self.assertIn("incoming/" + manifest["batch_id"] + ".zip", up["url"])
        self.assertEqual(up["headers"]["Content-Type"], "application/zip")
        self.assertEqual(up["headers"]["x-goog-if-generation-match"], "0")
        self.assertEqual(up["headers"]["x-goog-content-length-range"], "0,8388608")
        self.assertEqual(self.blobs.signed[-1]["expires_in"], 600)

        batch = self.store.get("batches", manifest["batch_id"])
        self.assertEqual(batch["state"], "pending_upload")
        self.assertEqual(batch["contributor_id"], KEYS.uid("uid-1"))
        self.assertEqual(batch["install_key"], KEYS.install(manifest["install_id"]))
        self.assertEqual(batch["session_key"], KEYS.session(manifest["session_id"]))
        self.assertEqual(batch["delete_token_hash"], core.token_hash(payload["delete_token"]))
        dumped = json.dumps(batch)
        for raw in (manifest["install_id"], manifest["session_id"], payload["delete_token"], "accepted_at", "device"):
            self.assertNotIn(raw, dumped)
        self.assertEqual(self.store.get("config", "counters")["active_count"], 1)
        self.assertIsNotNone(self.store.get("zip_hashes", batch["zip_sha256"]))
        # IP só como HMAC em rate_limits; nada de IP cru no store
        self.assertNotIn("203.0.113.7", json.dumps({str(k): v for k, v in self.store.data.items()}, default=str))

    def test_prepare_idempotent_pending_and_receipt(self):
        prepared, manifest, data, token, payload = upload_batch(self.store, self.blobs, uid="u1", key="idem")
        again = core.prepare_contribution(self.store, self.blobs, KEYS, "u1", payload, now=NOW + timedelta(minutes=1))
        self.assertTrue(again["idempotent"])
        self.assertEqual(again["state"], "pending_upload")
        self.assertIn("url", again["upload"])
        self.assertEqual(self.store.get("config", "counters")["active_count"], 1)
        self.assertEqual(len(self.store.get("uid_limits", KEYS.uid("u1"))["accepted"]), 1)
        receipt = complete_ok(self.store, self.blobs, "u1", payload)
        self.assertEqual(receipt["state"], "quarantine")
        self.assertEqual(receipt["delete_token"], token)
        self.assertFalse(receipt["idempotent"])
        again_rec = core.prepare_contribution(self.store, self.blobs, KEYS, "u1", payload, now=NOW + timedelta(minutes=2))
        self.assertTrue(again_rec["idempotent"])
        self.assertEqual(again_rec["state"], "quarantine")
        self.assertNotIn("upload", again_rec)
        retry = complete_ok(self.store, self.blobs, "u1", payload, now=NOW + timedelta(minutes=3))
        self.assertTrue(retry["idempotent"])
        self.assertEqual(retry["state"], "quarantine")
        # outro token/batch divergente -> DUPLICATE
        bad = dict(payload, delete_token=token_for("other"))
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(self.store, self.blobs, KEYS, "u1", bad, now=NOW)
        self.assertEqual(ctx.exception.error, "DUPLICATE")
        # mesmo batch id com outro UID -> DUPLICATE
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(self.store, self.blobs, KEYS, "u2", payload, now=NOW)
        self.assertEqual(ctx.exception.error, "DUPLICATE")

    def test_complete_validates_sanitizes_moves_and_deletes_incoming(self):
        prepared, manifest, data, token, payload = upload_batch(
            self.store, self.blobs, uid="u1", key="ok", include_ambient=True
        )
        bid = manifest["batch_id"]
        gen_in = self.blobs.head("incoming", bid)["generation"]
        res = complete_ok(self.store, self.blobs, "u1", payload)
        self.assertEqual(res["state"], "quarantine")
        self.assertEqual(res["reason"], "awaiting_moderation")
        self.assertIsNone(self.blobs.head("incoming", bid))
        self.assertIsNotNone(self.blobs.head("quarantine", bid))
        batch = self.store.get("batches", bid)
        self.assertTrue(batch["validated"])
        self.assertEqual(batch["device_model"], manifest["device"]["model"])
        self.assertEqual(batch["android_api"], manifest["device"]["android_api"])
        self.assertEqual(batch["zip_sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(len(batch["clip_hashes"]), 19)
        for h in batch["clip_hashes"]:
            self.assertEqual(self.store.get("clip_hashes", h)["batch_id"], bid)
        sanitized = batch["manifest_sanitized"]
        self.assertEqual(sanitized["session_key"], KEYS.session(manifest["session_id"]))
        self.assertEqual(sanitized["install_key"], KEYS.install(manifest["install_id"]))
        self.assertEqual(sanitized["consent"], {"version": core.CONSENT_VERSION, "license": "CC0-1.0"})
        dumped = json.dumps(batch)
        for raw in (manifest["install_id"], manifest["session_id"], manifest["consent"]["accepted_at"]):
            self.assertNotIn(raw, dumped)
        self.assertNotIn("device", sanitized)
        self.assertNotIn("accepted_at", sanitized)
        self.assertEqual(
            self.store.get("uid_limits", KEYS.uid("u1"))["pending_count"], 0
        )
        # generation de incoming não é reaproveitada
        self.assertEqual(self.blobs.head("quarantine", bid)["generation"] != gen_in, True)

    def test_missing_object_and_sha_mismatch_are_retryable(self):
        prepared, manifest, data, token, payload = upload_batch(
            self.store, self.blobs, uid="u1", key="retry", put=False
        )
        bid = manifest["batch_id"]
        with self.assertRaises(core.CoreError) as ctx:
            complete_ok(self.store, self.blobs, "u1", payload)
        self.assertEqual((ctx.exception.https_code, ctx.exception.error), ("failed-precondition", "UPLOAD_INCOMPLETE"))
        self.assertEqual(self.store.get("batches", bid)["state"], "pending_upload")
        self.assertEqual(self.store.get("config", "counters")["active_count"], 1)
        self.assertEqual(self.store.get("uid_limits", KEYS.uid("u1"))["pending_count"], 1)

        # sha_mismatch/truncado: mantém pending, apaga incoming e permite reenvio do MESMO batch_id
        corrupted = bytearray(data)
        corrupted[100] ^= 0xFF
        self.blobs.put("incoming", bid, bytes(corrupted))
        with self.assertRaises(core.CoreError) as ctx:
            complete_ok(self.store, self.blobs, "u1", payload)
        self.assertEqual(ctx.exception.error, "UPLOAD_INCOMPLETE")
        self.assertEqual(self.store.get("batches", bid)["state"], "pending_upload")
        self.assertIsNone(self.blobs.head("incoming", bid))
        # reenvio do mesmo batch/token via prepare dá nova URL idempotente e completa
        rep = core.prepare_contribution(self.store, self.blobs, KEYS, "u1", payload, now=NOW + timedelta(minutes=1))
        self.assertEqual(rep["state"], "pending_upload")
        self.blobs.put("incoming", bid, data)
        rec = complete_ok(self.store, self.blobs, "u1", payload, now=NOW + timedelta(minutes=2))
        self.assertEqual(rec["state"], "quarantine")

    def test_oversized_or_truncated_upload_retryable(self):
        prepared, manifest, data, token, payload = upload_batch(self.store, self.blobs, uid="u1", key="trunc", put=False)
        bid = manifest["batch_id"]
        self.blobs.put("incoming", bid, data[:-10])
        with self.assertRaises(core.CoreError) as ctx:
            complete_ok(self.store, self.blobs, "u1", payload)
        self.assertEqual(ctx.exception.error, "UPLOAD_INCOMPLETE")
        self.assertEqual(self.store.get("batches", bid)["state"], "pending_upload")
        self.assertIsNone(self.blobs.head("incoming", bid))

    def test_invalid_content_rejected_keeps_audio_for_7_days_except_unsafe(self):
        # consent version antiga no manifesto -> CONSENT_VERSION e áudio rejeitado guardado 7d
        manifest, files = helpers.make_batch_parts(key="oldconsent")
        manifest["consent"]["version"] = "piloto-2026-12-26-v1"
        data = helpers.build_zip(manifest, files)
        payload = make_payload(manifest, data)
        payload["consent_version"] = core.CONSENT_VERSION  # prepare aceita v3; manifesto traz v1
        core.prepare_contribution(self.store, self.blobs, KEYS, "u1", payload, now=NOW)
        self.blobs.put("incoming", manifest["batch_id"], data)
        with self.assertRaises(core.CoreError) as ctx:
            complete_ok(self.store, self.blobs, "u1", payload)
        self.assertEqual((ctx.exception.https_code, ctx.exception.error), ("invalid-argument", "CONSENT_VERSION"))
        batch = self.store.get("batches", manifest["batch_id"])
        self.assertEqual(batch["state"], "rejected")
        self.assertTrue(batch["reason"].startswith("consent_version"))
        self.assertIsNone(batch["audio_purged_at"])
        self.assertIsNone(self.blobs.head("incoming", manifest["batch_id"]))
        self.assertIsNotNone(self.blobs.head("rejected", manifest["batch_id"]))
        self.assertEqual(self.store.get("config", "counters")["active_count"], 0)

        # zip bomb -> BAD_ZIP, apaga corpo imediatamente (sem cópia em rejected)
        manifest2, files2 = helpers.make_batch_parts(key="bomb")
        bomb = helpers.build_zip(manifest2, files2, extra_entries={"bomb.bin": b"\x00" * 100000})
        # precisa preparar com consent v3; o zip estoura compress ratio
        payload2 = make_payload(manifest2, bomb)
        core.prepare_contribution(self.store, self.blobs, KEYS, "u2", payload2, now=NOW)
        self.blobs.put("incoming", manifest2["batch_id"], bomb)
        with self.assertRaises(core.CoreError) as ctx:
            complete_ok(self.store, self.blobs, "u2", payload2)
        self.assertEqual(ctx.exception.error, "BAD_ZIP")
        self.assertIsNone(self.blobs.head("rejected", manifest2["batch_id"]))
        self.assertIsNone(self.blobs.head("incoming", manifest2["batch_id"]))
        self.assertEqual(self.store.get("batches", manifest2["batch_id"])["state"], "rejected")

    def test_ids_mismatch_and_duplicate_clip(self):
        manifest, files = helpers.make_batch_parts(key="ids")
        data = helpers.build_zip(manifest, files)
        payload = make_payload(manifest, data)
        payload["consent_version"] = core.CONSENT_VERSION  # prepare aceita v3; manifesto traz v1
        core.prepare_contribution(self.store, self.blobs, KEYS, "u1", payload, now=NOW)
        self.blobs.put("incoming", manifest["batch_id"], data)
        # simula manifesto com install_id diferente do prepare, mas mesmo zip_sha não dá; recria com
        # outros IDs mantendo mesmo batch_id e prepara com sha do novo zip -> ids_mismatch no complete
        manifest2, files2 = helpers.make_batch_parts(key="ids", batch_id=manifest["batch_id"], install_id=helpers.det_uuid("other-install"))
        data2 = helpers.build_zip(manifest2, files2)
        # primeiro lote pendente usa zip_sha de data; o segundo prepare teria outro batch_id? mesmo batch
        # conflita. Cancela o primeiro (deixa pending) e testa ids_mismatch em lote novo:
        p3_manifest, p3_files = helpers.make_batch_parts(key="ids2")
        data3 = helpers.build_zip(p3_manifest, p3_files)
        p3_payload = make_payload(p3_manifest, data3)
        core.prepare_contribution(self.store, self.blobs, KEYS, "u2", p3_payload, now=NOW)
        # troca o zip por um com outro install_id no manifesto
        m_bad, f_bad = helpers.make_batch_parts(
            key="ids2",
            batch_id=p3_manifest["batch_id"],
            session_id=p3_manifest["session_id"],
            install_id=helpers.det_uuid("wrong-install"),
        )
        bad_zip = helpers.build_zip(m_bad, f_bad)
        # prepara com sha/zip_size do zip errado além? prepare já foi feito com sha original;
        # complete detecta sha_mismatch antes do manifesto. Para testar ids_mismatch usamos prepare
        # com sha do zip errado porém payload com IDs originais.
        p4_m, p4_f = helpers.make_batch_parts(key="ids3")
        p4_zip = helpers.build_zip(p4_m, p4_f)
        m_wrong = copy.deepcopy(p4_m)
        m_wrong["install_id"] = helpers.det_uuid("wrong-install-2")
        # re-compacta mudando apenas o manifesto; sha do zip novo preparado explicitamente
        wrong_files = dict(p4_f)
        wrong_zip = helpers.build_zip(m_wrong, wrong_files)
        payload4 = make_payload(p4_m, wrong_zip)  # sha do zip errado, IDs originais no prepare
        core.prepare_contribution(self.store, self.blobs, KEYS, "u4", payload4, now=NOW)
        self.blobs.put("incoming", p4_m["batch_id"], wrong_zip)
        with self.assertRaises(core.CoreError) as ctx:
            complete_ok(self.store, self.blobs, "u4", payload4)
        self.assertEqual(ctx.exception.error, "BAD_MANIFEST")
        self.assertEqual(self.store.get("batches", p4_m["batch_id"])["state"], "rejected")
        self.assertIn("ids_mismatch", self.store.get("batches", p4_m["batch_id"])["reason"])

        # duplicate_clip: mesmo áudio (hashes iguais), ZIP e batch diferentes
        ok_prep, ok_manifest, ok_data, ok_token, ok_payload = upload_batch(self.store, self.blobs, uid="u5", key="dup-a", seed=50)
        self.assertEqual(complete_ok(self.store, self.blobs, "u5", ok_payload)["state"], "quarantine")
        dup_manifest = copy.deepcopy(ok_manifest)
        dup_manifest["batch_id"] = helpers.det_uuid("batch:dup-b")
        dup_manifest["session_id"] = helpers.det_uuid("session:dup-b")
        dup_manifest["install_id"] = helpers.det_uuid("install:dup-b")
        dup_data = helpers.build_zip(dup_manifest, files)  # mesmo WAVs do lote dup-a? files é do ids...
        # reusa os WAVs do lote ok
        _, ok_files = helpers.make_batch_parts(key="dup-a", seed=50)
        dup_data = helpers.build_zip(dup_manifest, ok_files)
        dup_payload = make_payload(dup_manifest, dup_data)
        core.prepare_contribution(self.store, self.blobs, KEYS, "u6", dup_payload, now=NOW)
        self.blobs.put("incoming", dup_manifest["batch_id"], dup_data)
        with self.assertRaises(core.CoreError) as ctx:
            complete_ok(self.store, self.blobs, "u6", dup_payload)
        self.assertEqual(ctx.exception.error, "DUPLICATE")
        dup_batch = self.store.get("batches", dup_manifest["batch_id"])
        self.assertEqual(dup_batch["state"], "rejected")
        self.assertEqual(dup_batch["reason"], "duplicate_clip")
        self.assertIsNone(self.blobs.head("incoming", dup_manifest["batch_id"]))
        self.assertIsNone(self.blobs.head("quarantine", dup_manifest["batch_id"]))


    def test_prepare_refused_after_explicit_or_auto_end(self):
        manifest, files = helpers.make_batch_parts(key="ended")
        data = helpers.build_zip(manifest, files)
        payload = make_payload(manifest, data)
        self.store.set(
            "config",
            "pilot",
            {**self.store.get("config", "pilot"), "pilot_started_at": NOW_ISO, "pilot_ended_at": core.iso(NOW + timedelta(days=5))},
        )
        # antes do fim explícito ainda aceita
        ok = core.prepare_contribution(self.store, self.blobs, KEYS, "u1", payload, now=NOW + timedelta(days=1))
        self.assertEqual(ok["state"], "pending_upload")
        # no fim explícito recusa, mesmo com enabled=true
        m2, f2 = helpers.make_batch_parts(key="ended2")
        z2 = helpers.build_zip(m2, f2)
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(
                self.store, self.blobs, KEYS, "u2", make_payload(m2, z2), now=NOW + timedelta(days=5)
            )
        self.assertEqual((ctx.exception.https_code, ctx.exception.error), ("unavailable", "UNAVAILABLE"))
        # auto-fim (pilot_ended_at nulo) em start+90d
        self.store.set(
            "config",
            "pilot",
            {**self.store.get("config", "pilot"), "pilot_started_at": NOW_ISO, "pilot_ended_at": None},
        )
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(
                self.store, self.blobs, KEYS, "u3", make_payload(m2, z2), now=NOW + timedelta(days=90)
            )
        self.assertEqual(ctx.exception.reason, "pilot_ended")

    def test_prepare_validation_errors_invite_cap_rate_limit(self):
        manifest, files = helpers.make_batch_parts(key="errs")
        data = helpers.build_zip(manifest, files)
        base = make_payload(manifest, data)

        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(self.store, self.blobs, KEYS, None, base, now=NOW)
        self.assertEqual(ctx.exception.error, "UNAUTHENTICATED")
        for mutate, expected in [
            (lambda p: p.__setitem__("consent_version", "piloto-2026-12-26-v1"), "CONSENT_VERSION"),
            (lambda p: p.__setitem__("zip_size", core.MAX_ZIP_BYTES + 1), "TOO_LARGE"),
            (lambda p: p.__setitem__("zip_sha256", "zz"), "BAD_REQUEST"),
            (lambda p: p.__setitem__("delete_token", "short"), "BAD_REQUEST"),
            (lambda p: p.__setitem__("batch_id", "not-a-uuid"), "BAD_REQUEST"),
        ]:
            p = copy.deepcopy(base)
            mutate(p)
            with self.assertRaises(core.CoreError) as ctx:
                core.prepare_contribution(self.store, self.blobs, KEYS, "u1", p, now=NOW)
            self.assertEqual(ctx.exception.error, expected)

        # invite obrigatório
        self.store.set("config", "pilot", {**self.store.get("config", "pilot"), "invite_required": True})
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(self.store, self.blobs, KEYS, "u1", base, now=NOW, invite_sha256=hashlib.sha256(b"segredo").hexdigest())
        self.assertEqual(ctx.exception.error, "INVITE_REQUIRED")
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(self.store, self.blobs, KEYS, "u1", {**base, "invite": "errado"}, now=NOW, invite_sha256=hashlib.sha256(b"segredo").hexdigest())
        self.assertEqual(ctx.exception.error, "INVITE_REQUIRED")
        res = core.prepare_contribution(self.store, self.blobs, KEYS, "u1", {**base, "invite": "segredo"}, now=NOW, invite_sha256=hashlib.sha256(b"segredo").hexdigest())
        self.assertEqual(res["state"], "pending_upload")
        self.store.set("config", "pilot", {**self.store.get("config", "pilot"), "invite_required": False})

        # kill switch
        self.store.set("config", "pilot", {**self.store.get("config", "pilot"), "enabled": False})
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(self.store, self.blobs, KEYS, "u9", base, now=NOW)
        self.assertEqual((ctx.exception.https_code, ctx.exception.error), ("unavailable", "UNAVAILABLE"))
        self.store.set("config", "pilot", {**self.store.get("config", "pilot"), "enabled": True})

        # 3 pending simultâneos
        for i in range(3):
            m, f = helpers.make_batch_parts(key=f"pend-{i}", seed=100 + i)
            z = helpers.build_zip(m, f)
            p = make_payload(m, z)
            core.prepare_contribution(self.store, self.blobs, KEYS, "u-rate", p, now=NOW)
        m4, f4 = helpers.make_batch_parts(key="pend-3", seed=103)
        z4 = helpers.build_zip(m4, f4)
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(self.store, self.blobs, KEYS, "u-rate", make_payload(m4, z4), now=NOW)
        self.assertEqual((ctx.exception.https_code, ctx.exception.error), ("resource-exhausted", "RATE_LIMITED"))

        # global cap
        self.store.set("config", "pilot", {**self.store.get("config", "pilot"), "global_cap": 3})
        m, f = helpers.make_batch_parts(key="cap", seed=200)
        z = helpers.build_zip(m, f)
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(self.store, self.blobs, KEYS, "u-cap", make_payload(m, z), now=NOW)
        self.assertEqual((ctx.exception.https_code, ctx.exception.error), ("unavailable", "UNAVAILABLE"))

        # IP limit (20/h): mesma IP em outro UID esbarra
        self.store.set("config", "pilot", {**self.store.get("config", "pilot"), "global_cap": 200})
        for i in range(20):
            mm, ff = helpers.make_batch_parts(key=f"ip-{i}", seed=300 + i)
            zz = helpers.build_zip(mm, ff)
            core.prepare_contribution(self.store, self.blobs, KEYS, f"uid-ip-{i}", make_payload(mm, zz), now=NOW, ip="198.51.100.10")
        mm, ff = helpers.make_batch_parts(key="ip-20", seed=320)
        zz = helpers.build_zip(mm, ff)
        with self.assertRaises(core.CoreError) as ctx:
            core.prepare_contribution(self.store, self.blobs, KEYS, "uid-ip-20", make_payload(mm, zz), now=NOW, ip="198.51.100.10")
        self.assertEqual(ctx.exception.error, "RATE_LIMITED")


class DeleteTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.blobs = FakeBlobStore()
        seed_config(self.store)

    def test_delete_before_snapshot_apaga_audio_anonimiza_e_idempotente(self):
        prepared, manifest, data, token, payload = upload_batch(self.store, self.blobs, uid="u1", key="del")
        bid = manifest["batch_id"]
        complete_ok(self.store, self.blobs, "u1", payload)
        # token errado -> FORBIDDEN
        with self.assertRaises(core.CoreError) as ctx:
            core.delete_contribution(self.store, self.blobs, KEYS, "u1", {"batch_id": bid, "delete_token": token_for("wrong")}, now=NOW)
        self.assertEqual((ctx.exception.https_code, ctx.exception.error), ("permission-denied", "FORBIDDEN"))
        self.assertIsNotNone(self.blobs.head("quarantine", bid))
        res = core.delete_contribution(self.store, self.blobs, KEYS, "u1", {"batch_id": bid, "delete_token": token}, now=NOW + timedelta(seconds=5))
        self.assertEqual(res["state"], "deleted")
        for prefix in core.PREFIXES:
            self.assertIsNone(self.blobs.head(prefix, bid))
        batch = self.store.get("batches", bid)
        self.assertEqual(batch["state"], "deleted")
        self.assertEqual(batch["reason"], "deleted_by_owner")
        self.assertEqual(batch["delete_token_hash"], core.token_hash(token))
        self.assertEqual(batch["zip_sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(len(batch["clip_hashes"]), 18)
        for field in ("owner_hmac", "contributor_id", "install_key", "session_key", "device_model", "android_api", "manifest_sanitized"):
            self.assertFalse(batch.get(field), field)
        self.assertEqual(self.store.get("config", "counters")["active_count"], 0)
        self.assertEqual(self.store.get("zip_hashes", batch["zip_sha256"])["state"], "deleted")
        for h in batch["clip_hashes"]:
            self.assertEqual(self.store.get("clip_hashes", h)["state"], "deleted")
        # idempotente
        again = core.delete_contribution(self.store, self.blobs, KEYS, "u1", {"batch_id": bid, "delete_token": token}, now=NOW + timedelta(seconds=10))
        self.assertEqual(again["state"], "deleted")
        self.assertEqual(self.store.get("config", "counters")["active_count"], 0)
        # not found
        with self.assertRaises(core.CoreError) as ctx:
            core.delete_contribution(self.store, self.blobs, KEYS, "u1", {"batch_id": helpers.det_uuid("nope"), "delete_token": token}, now=NOW)
        self.assertEqual(ctx.exception.error, "NOT_FOUND")

    def test_complete_and_delete_require_token_owner_and_auth(self):
        prepared, manifest, data, token, payload = upload_batch(self.store, self.blobs, uid="u1", key="auth", put=False)
        bid = manifest["batch_id"]
        self.blobs.put("incoming", bid, data)
        with self.assertRaises(core.CoreError) as ctx:
            core.complete_contribution(self.store, self.blobs, KEYS, None, {"batch_id": bid, "delete_token": token}, now=NOW)
        self.assertEqual(ctx.exception.error, "UNAUTHENTICATED")
        with self.assertRaises(core.CoreError) as ctx:
            core.complete_contribution(self.store, self.blobs, KEYS, "u2", {"batch_id": bid, "delete_token": token}, now=NOW)
        self.assertEqual(ctx.exception.error, "DUPLICATE")
        with self.assertRaises(core.CoreError) as ctx:
            core.complete_contribution(self.store, self.blobs, KEYS, "u1", {"batch_id": bid, "delete_token": token_for("bad")}, now=NOW)
        self.assertEqual(ctx.exception.error, "DUPLICATE")
        with self.assertRaises(core.CoreError) as ctx:
            core.delete_contribution(self.store, self.blobs, KEYS, None, {"batch_id": bid, "delete_token": token}, now=NOW)
        self.assertEqual(ctx.exception.error, "UNAUTHENTICATED")

    def test_delete_action_rate_limit(self):
        for i in range(core.DELETE_HOURLY_LIMIT):
            with self.assertRaises(core.CoreError) as ctx:
                core.delete_contribution(
                    self.store,
                    self.blobs,
                    KEYS,
                    "u-rate",
                    {"batch_id": helpers.det_uuid(f"missing-{i}"), "delete_token": token_for(f"t{i}")},
                    now=NOW,
                )
            self.assertEqual(ctx.exception.error, "NOT_FOUND")
        with self.assertRaises(core.CoreError) as ctx:
            core.delete_contribution(
                self.store,
                self.blobs,
                KEYS,
                "u-rate",
                {"batch_id": helpers.det_uuid("missing-x"), "delete_token": token_for("tx")},
                now=NOW,
            )
        self.assertEqual((ctx.exception.https_code, ctx.exception.error), ("resource-exhausted", "RATE_LIMITED"))


if __name__ == "__main__":
    unittest.main()
