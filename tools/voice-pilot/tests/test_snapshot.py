import hashlib
import json
import os
import stat
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import helpers  # noqa: E402
import ingest  # noqa: E402
import snapshot  # noqa: E402
import storage  # noqa: E402
import validate  # noqa: E402


def add_batch(root, *, key, seed, install_id=None, include_ambient=False, device_model=None, token_suffix=None):
    manifest, files = helpers.make_batch_parts(
        key=key,
        seed=seed,
        install_id=install_id,
        include_ambient=include_ambient,
    )
    if device_model is not None:
        manifest["device"]["model"] = device_model
    data = helpers.build_zip(manifest, files)
    light = validate.read_manifest_from_zip(data)
    token = f"token:{token_suffix or key}"
    storage.receive_batch(
        root,
        light,
        hashlib.sha256(data).hexdigest(),
        data,
        storage.token_hash(token),
        received_at="2026-12-26T18:00:00Z",
    )
    return light["batch_id"], data, token


class SnapshotTests(unittest.TestCase):
    def _build_dataset(self, root):
        ids = {}
        # 5 contribuidores; c0 tem duas sessões/aparelhos (mesmo contribuidor).
        ids["c0s1"], _, ids["c0tok"] = add_batch(
            root, key="c0s1", seed=10, install_id=helpers.det_uuid("install:c0")
        )
        ids["c0s2"], _, ids["c0tok2"] = add_batch(
            root,
            key="c0s2",
            seed=11,
            install_id=helpers.det_uuid("install:c0"),
            include_ambient=True,
            device_model="SM-G991B",
        )
        for idx, seed in ((1, 12), (2, 13), (3, 14), (4, 15)):
            key = f"c{idx}"
            ids[key], _, _ = add_batch(
                root, key=key, seed=seed, install_id=helpers.det_uuid(f"install:c{idx}")
            )
        # Lote rejeitado pela moderação
        ids["rejected"], _, _ = add_batch(
            root, key="rejected", seed=16, install_id=helpers.det_uuid("install:rej")
        )
        # Lote validado aguardando moderação
        ids["pending"], _, _ = add_batch(
            root, key="pending", seed=17, install_id=helpers.det_uuid("install:pending")
        )
        # Lote excluído antes do snapshot (tombstone)
        ids["deleted"], deleted_zip, deleted_token = add_batch(
            root, key="deleted", seed=18, install_id=helpers.det_uuid("install:deleted")
        )
        ids["deleted_zip"] = hashlib.sha256(deleted_zip).hexdigest()

        results = {r["batch_id"]: r for r in ingest.run_ingest(root)}
        self.assertTrue(all(r["state"] == "quarantine" for r in results.values()))
        for key in ("c0s1", "c0s2", "c1", "c2", "c3", "c4"):
            ingest.moderate(root, ids[key], "approved")
        ingest.moderate(root, ids["rejected"], "rejected", reason="moderation_third_party")
        self.assertEqual(storage.delete_batch(root, ids["deleted"], deleted_token), "ok")
        return ids

    def test_immutable_versioned_snapshot_splits_and_tombstone(self):
        root = helpers.temp_data_dir(self)
        ids = self._build_dataset(root)
        version = "snapshot-v1-20261226"
        summary = snapshot.create_snapshot(root, version=version, now="2026-12-26T20:00:00Z")
        self.assertEqual(summary["snapshot_id"], version)
        self.assertEqual(summary["counts"]["batches"], 6)
        self.assertEqual(summary["counts"]["clips"], 61)  # 60 + ambiente de c0s2
        self.assertEqual(summary["counts"]["contributors"], 5)
        self.assertGreaterEqual(summary["heldout_contributors"], 2)
        self.assertEqual(summary["heldout_contributors"], 2)

        snap_dir = root / "snapshots" / version
        for name in ("snapshot.json", "index.json", "splits.json", "SHA256SUMS"):
            self.assertTrue((snap_dir / name).is_file(), name)
        self.assertEqual((snap_dir / "batches").is_dir(), True)

        doc = json.loads((snap_dir / "index.json").read_text())
        self.assertEqual(len(doc["batches"]), 6)
        snapshot_ids = {b["batch_id"] for b in doc["batches"]}
        approved_keys = ("c0s1", "c0s2", "c1", "c2", "c3", "c4")
        self.assertEqual(snapshot_ids, {ids[k] for k in approved_keys})
        for excluded in ("rejected", "pending", "deleted"):
            self.assertNotIn(ids[excluded], snapshot_ids)
            self.assertFalse(any(p.name == f"{ids[excluded]}.zip" for p in (snap_dir / "batches").iterdir()))
        self.assertNotIn("install_id", json.dumps(doc))
        self.assertNotIn("delete_token", json.dumps(doc))
        self.assertNotIn(helpers.det_uuid("install:c0"), json.dumps(doc))
        for raw_field in ("session_id", "device", "accepted_at", "raw_audio"):
            self.assertNotIn(f'"{raw_field}"', json.dumps(doc))
        for raw_session in (helpers.det_uuid("session:c0s1"), helpers.det_uuid("session:c0s2")):
            self.assertNotIn(raw_session, json.dumps(doc))
        self.assertNotIn("SM-G991B", json.dumps(doc))

        # O índice usa contributor_id HMAC estável e session_key HMAC com domínio
        # 'session:'; c0s1/c0s2 (sessões/aparelhos distintos) ficam no mesmo split.
        key = (root / "split.key").read_bytes()
        expected_cid = snapshot.contributor_id(key, helpers.det_uuid("install:c0"))
        expected_sess1 = snapshot.session_key(key, helpers.det_uuid("session:c0s1"))
        expected_sess2 = snapshot.session_key(key, helpers.det_uuid("session:c0s2"))
        self.assertNotEqual(expected_sess1, expected_cid)
        by_id = {b["batch_id"]: b for b in doc["batches"]}
        b0s1, b0s2 = by_id[ids["c0s1"]], by_id[ids["c0s2"]]
        self.assertEqual(b0s1["contributor_id"], expected_cid)
        self.assertEqual(b0s2["contributor_id"], expected_cid)
        self.assertEqual(b0s1["split"], b0s2["split"])
        self.assertEqual(b0s1["session_key"], expected_sess1)
        self.assertEqual(b0s2["session_key"], expected_sess2)
        self.assertNotEqual(b0s1["session_key"], b0s2["session_key"])
        self.assertEqual(b0s1["consent"], {"version": "piloto-2026-12-26-v1", "license": "CC0-1.0"})
        self.assertEqual(b0s2["consent"], {"version": "piloto-2026-12-26-v1", "license": "CC0-1.0"})
        self.assertNotIn("device", b0s1)
        self.assertNotIn("session_id", b0s1)
        self.assertIn("zip", b0s1)
        self.assertIn("sha256", b0s1["zip"])
        self.assertIsNotNone(b0s2["ambient"])
        self.assertEqual(b0s2["ambient"]["id"], "ambient")

        splits = json.loads((snap_dir / "splits.json").read_text())
        self.assertNotIn(helpers.det_uuid("session:c0s1"), json.dumps(splits))
        self.assertNotIn(helpers.det_uuid("session:c0s2"), json.dumps(splits))
        self.assertNotIn("SM-G991B", json.dumps(splits))
        self.assertEqual(splits["heldout_partitions"], ["val", "test"])
        self.assertGreaterEqual(splits["heldout_contributors"], 2)
        parts = splits["partitions"]
        self.assertGreaterEqual(len(parts["val"]["contributors"]), 1)
        self.assertGreaterEqual(len(parts["test"]["contributors"]), 1)
        self.assertGreaterEqual(len(parts["train"]["contributors"]), 1)
        all_cids = parts["train"]["contributors"] + parts["val"]["contributors"] + parts["test"]["contributors"]
        self.assertEqual(len(all_cids), len(set(all_cids)))
        self.assertEqual(len(all_cids), 5)
        self.assertEqual(len(parts["val"]["contributors"]) + len(parts["test"]["contributors"]), 2)
        # Nenhum lote/contribuidor em mais de uma partição
        split_of_cid = {c["contributor_id"]: c["split"] for c in splits["contributor_splits"]}
        for batch in doc["batches"]:
            self.assertEqual(split_of_cid[batch["contributor_id"]], batch["split"])
        batch_sets = [set(parts[p]["batches"]) for p in ("train", "val", "test")]
        self.assertFalse(batch_sets[0] & batch_sets[1])
        self.assertFalse(batch_sets[0] & batch_sets[2])
        self.assertFalse(batch_sets[1] & batch_sets[2])
        self.assertEqual(sum(parts[p]["clips"] for p in ("train", "val", "test")), 61)
        self.assertIn(ids["c0s1"], parts[b0s1["split"]]["batches"])
        self.assertIn(ids["c0s2"], parts[b0s2["split"]]["batches"])
        self.assertIn(expected_sess1, parts[b0s1["split"]]["session_keys"])
        self.assertIn(expected_sess2, parts[b0s2["split"]]["session_keys"])
        self.assertNotIn("sessions", parts["train"])

        snap_meta = json.loads((snap_dir / "snapshot.json").read_text())
        self.assertTrue(snap_meta["immutable"])
        self.assertEqual(
            [t["batch_id"] for t in snap_meta["excluded_tombstones"]], [ids["deleted"]]
        )
        self.assertEqual(snap_meta["excluded_tombstones"][0]["zip_sha256"], ids["deleted_zip"])
        # SHA256SUMS cobre todos os arquivos, inclusive snapshot.json
        sums = {}
        for line in (snap_dir / "SHA256SUMS").read_text().splitlines():
            digest, rel = line.split("  ", 1)
            sums[rel] = digest
        self.assertIn("snapshot.json", sums)
        self.assertIn("index.json", sums)
        self.assertIn("splits.json", sums)
        self.assertEqual(len(sums), 3 + 6)
        for rel, digest in sums.items():
            self.assertEqual(hashlib.sha256((snap_dir / rel).read_bytes()).hexdigest(), digest, rel)
        # Diretório congelado somente leitura
        self.assertFalse(os.stat(snap_dir).st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
        self.assertFalse(os.stat(snap_dir / "snapshot.json").st_mode & 0o222)

        conn = storage.connect(root)
        try:
            snap_row = conn.execute("SELECT * FROM snapshots WHERE snapshot_id=?", (version,)).fetchone()
            self.assertEqual(snap_row["batches_count"], 6)
            self.assertEqual(snap_row["clips_count"], 61)
            for key_name in approved_keys:
                row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (ids[key_name],)).fetchone()
                self.assertEqual(row["snapshot_id"], version)
            for pending_key in ("pending", "rejected", "deleted"):
                row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (ids[pending_key],)).fetchone()
                self.assertIsNone(row["snapshot_id"])
        finally:
            conn.close()

        # DELETE depois do snapshot não altera nada.
        self.assertEqual(storage.delete_batch(root, ids["c0s1"], ids["c0tok"]), "snapshotted")
        self.assertTrue((snap_dir / "batches" / f"{ids['c0s1']}.zip").is_file())

        # Versão já existente é imutável
        old_snapshot_sha = hashlib.sha256((snap_dir / "snapshot.json").read_bytes()).hexdigest()
        old_index_sha = hashlib.sha256((snap_dir / "index.json").read_bytes()).hexdigest()
        with self.assertRaises(snapshot.SnapshotError) as ctx:
            snapshot.create_snapshot(root, version=version, now="2026-12-26T21:00:00Z")
        self.assertEqual(ctx.exception.code, "already_exists")
        self.assertEqual(hashlib.sha256((snap_dir / "snapshot.json").read_bytes()).hexdigest(), old_snapshot_sha)
        self.assertEqual(hashlib.sha256((snap_dir / "index.json").read_bytes()).hexdigest(), old_index_sha)

        # Novo snapshot inclui só os novos aprovados; o antigo fica intacto.
        new_batches = []
        for idx, key_name in ((0, "c0"), (1, "c1"), (2, "c2")):
            new_batches.append(
                add_batch(
                    root,
                    key=f"new-{key_name}",
                    seed=30 + idx,
                    install_id=helpers.det_uuid(f"install:{key_name}"),
                )[0]
            )
        for batch_id in new_batches:
            # precisam ser ingeridos/validados antes de aprovar
            pass
        res = {r["batch_id"]: r for r in ingest.run_ingest(root)}
        for batch_id in new_batches:
            self.assertEqual(res[batch_id]["state"], "quarantine")
            ingest.moderate(root, batch_id, "approved")
        version2 = "snapshot-v1-20261227"
        summary2 = snapshot.create_snapshot(root, version=version2, now="2026-12-27T10:00:00Z")
        self.assertEqual(summary2["counts"]["batches"], 3)
        self.assertEqual(summary2["heldout_contributors"], 2)
        doc2 = json.loads((root / "snapshots" / version2 / "index.json").read_text())
        self.assertEqual({b["batch_id"] for b in doc2["batches"]}, set(new_batches))
        # contributor_id estável com o segredo do servidor entre snapshots
        key2 = (root / "split.key").read_bytes()
        c0_cid = snapshot.contributor_id(key2, helpers.det_uuid("install:c0"))
        self.assertIn(c0_cid, {b["contributor_id"] for b in doc2["batches"]})
        self.assertEqual(hashlib.sha256((snap_dir / "snapshot.json").read_bytes()).hexdigest(), old_snapshot_sha)
        self.assertEqual(hashlib.sha256((snap_dir / "index.json").read_bytes()).hexdigest(), old_index_sha)
        self.assertEqual(len(json.loads((snap_dir / "index.json").read_text())["batches"]), 6)

    def test_snapshot_errors_and_default_name(self):
        root = helpers.temp_data_dir(self)
        with self.assertRaises(snapshot.SnapshotError) as ctx:
            snapshot.create_snapshot(root, now="2026-12-26T20:00:00Z")
        self.assertEqual(ctx.exception.code, "no_approved_batches")

        ids = []
        for idx in range(2):
            batch_id, _, _ = add_batch(
                root, key=f"few-{idx}", seed=50 + idx, install_id=helpers.det_uuid(f"install:few-{idx}")
            )
            ids.append(batch_id)
        ingest.run_ingest(root)
        for batch_id in ids:
            ingest.moderate(root, batch_id, "approved")
        with self.assertRaises(snapshot.SnapshotError) as ctx:
            snapshot.create_snapshot(root, now="2026-12-26T20:00:00Z")
        self.assertEqual(ctx.exception.code, "not_enough_contributors")
        self.assertEqual([p for p in (root / "snapshots").iterdir()], [])

        batch3, _, _ = add_batch(
            root, key="few-2", seed=52, install_id=helpers.det_uuid("install:few-2")
        )
        ingest.run_ingest(root)
        ingest.moderate(root, batch3, "approved")
        with self.assertRaises(snapshot.SnapshotError) as ctx:
            snapshot.create_snapshot(root, version="../escape", now="2026-12-26T20:00:00Z")
        self.assertEqual(ctx.exception.code, "invalid_version")
        summary = snapshot.create_snapshot(root, now="2026-12-26T20:00:00Z")
        self.assertEqual(summary["snapshot_id"], "snapshot-v1-20261226")
        self.assertEqual(summary["counts"]["batches"], 3)
        self.assertEqual(summary["heldout_contributors"], 2)
        self.assertEqual(summary["splits"]["train"]["contributors"], 1)
        self.assertEqual(summary["splits"]["val"]["contributors"], 1)
        self.assertEqual(summary["splits"]["test"]["contributors"], 1)


if __name__ == "__main__":
    unittest.main()
