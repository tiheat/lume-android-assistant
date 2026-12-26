import contextlib
import hashlib
import http.client
import json
import logging
import sqlite3
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import helpers  # noqa: E402
import ingest  # noqa: E402
import server  # noqa: E402
import snapshot  # noqa: E402
import storage  # noqa: E402


@contextlib.contextmanager
def serve(data_dir, **kwargs):
    cfg = server.ServerConfig(data_dir=data_dir, **kwargs)
    srv = server.create_server(cfg, "127.0.0.1", 0)
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield srv.server_address[1]
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(3)


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, resp.headers, raw
    finally:
        conn.close()


def post_zip(port, data, *, invite=None, content_type="application/zip"):
    headers = {"Content-Type": content_type}
    if invite is not None:
        headers["X-Pilot-Invite"] = invite
    return request(port, "POST", "/v1/voice-contributions", data, headers)


class ServerTests(unittest.TestCase):
    def test_health_headers_and_no_cors_server(self):
        root = helpers.temp_data_dir(self)
        with serve(root) as port:
            status, headers, raw = request(port, "GET", "/healthz")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(raw), {"status": "ok"})
            self.assertEqual(headers.get("Cache-Control"), "no-store")
            self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
            self.assertIsNone(headers.get("Server"))
            self.assertIsNone(headers.get("Access-Control-Allow-Origin"))

            status, headers, raw = request(port, "GET", "/nada")
            self.assertEqual(status, 404)
            self.assertEqual(json.loads(raw), {"error": "NOT_FOUND"})
            self.assertIsNone(headers.get("Server"))

            status, headers, _ = request(port, "OPTIONS", "/v1/voice-contributions")
            self.assertEqual(status, 405)
            self.assertIsNone(headers.get("Access-Control-Allow-Origin"))
            self.assertIsNone(headers.get("Server"))
            self.assertIn("GET", headers.get("Allow", ""))

    def test_post_valid_201_atomic_storage_metadata_without_ip_or_plain_token(self):
        root = helpers.temp_data_dir(self)
        # Fixture no formato exato do app (IDs/condições canônicos, VAD 20 ms,
        # métricas arredondadas e SHA-256 do PCM): POST sem convite (desligado por padrão).
        data = helpers.make_valid_batch(key="srv-ok")
        with serve(root) as port:
            status, headers, raw = post_zip(port, data)
            self.assertEqual(status, 201, raw)
            payload = json.loads(raw)
            self.assertEqual(set(payload.keys()), {"batch_id", "delete_token"})
            self.assertEqual(payload["batch_id"], helpers.det_uuid("batch:srv-ok"))
            self.assertGreaterEqual(len(payload["delete_token"]), 32)
            self.assertEqual(headers.get("Cache-Control"), "no-store")
            self.assertIsNone(headers.get("Server"))
            self.assertIsNone(headers.get("Access-Control-Allow-Origin"))

            # incoming drenado, arquivo em quarentena, nome próprio do servidor
            self.assertEqual(list((root / "incoming").iterdir()), [])
            quarantine = list((root / "quarantine").glob("*.zip"))
            self.assertEqual(len(quarantine), 1)
            self.assertNotIn(payload["batch_id"], quarantine[0].name)
            self.assertEqual(quarantine[0].read_bytes(), data)

        conn = storage.connect(root)
        try:
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(batches)")]
            self.assertFalse(any("ip" == c.lower() or "address" in c.lower() for c in cols))
            row = conn.execute("SELECT * FROM batches").fetchone()
            self.assertEqual(row["state"], "quarantine")
            self.assertEqual(row["validated"], 0)
            self.assertEqual(row["batch_id"], payload["batch_id"])
            self.assertEqual(row["zip_sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(row["delete_token_hash"], storage.token_hash(payload["delete_token"]))
            self.assertNotEqual(row["delete_token_hash"], payload["delete_token"])
            self.assertEqual(row["install_id"], helpers.det_uuid("install:srv-ok"))
        finally:
            conn.close()

    def test_invite_optional_configured_and_logs_without_secrets(self):
        root = helpers.temp_data_dir(self)
        records = []
        handler = logging.Handler()
        handler.emit = lambda record: records.append(record.getMessage())
        log = logging.getLogger("lume_voice_pilot")
        old_level = log.level
        log.setLevel(logging.INFO)
        log.addHandler(handler)
        self.addCleanup(lambda: (log.removeHandler(handler), log.setLevel(old_level)))
        invite = "convite-piloto-nao-logar"
        with serve(root, invite=invite) as port:
            data = helpers.make_valid_batch(key="invite")
            status, _, raw = post_zip(port, data)
            self.assertEqual(status, 403)
            self.assertEqual(json.loads(raw), {"error": "INVITE_REQUIRED"})
            status, _, raw = post_zip(port, data, invite="errado")
            self.assertEqual(status, 403)
            status, _, raw = post_zip(port, data, invite=invite)
            self.assertEqual(status, 201, raw)
            token = json.loads(raw)["delete_token"]
            self.assertEqual(len(list((root / "quarantine").glob("*.zip"))), 1)
        joined = "\n".join(records)
        self.assertIn("POST /v1/voice-contributions 201", joined)
        self.assertNotIn(invite, joined)
        self.assertNotIn(token, joined)
        self.assertNotIn("127.0.0.1", joined)

    def test_post_rejects_bad_requests_limits_and_duplicates(self):
        root = helpers.temp_data_dir(self)
        good = helpers.make_valid_batch(key="req-ok")
        with serve(root) as port:
            status, _, raw = post_zip(port, good, content_type="text/plain")
            self.assertEqual(status, 415)
            self.assertEqual(json.loads(raw), {"error": "UNSUPPORTED_MEDIA_TYPE"})

            status, _, raw = post_zip(port, b"nao e zip")
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(raw), {"error": "BAD_ZIP"})

            # Content-Length ausente
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.putrequest("POST", "/v1/voice-contributions")
            conn.putheader("Content-Type", "application/zip")
            conn.endheaders()
            resp = conn.getresponse()
            self.assertEqual(resp.status, 411)
            self.assertEqual(json.loads(resp.read()), {"error": "LENGTH_REQUIRED"})
            conn.close()

            # Content-Length acima de 8 MiB é recusado sem ler o corpo
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.putrequest("POST", "/v1/voice-contributions")
            conn.putheader("Content-Type", "application/zip")
            conn.putheader("Content-Length", str(8 * 1024 * 1024 + 1))
            conn.endheaders()
            resp = conn.getresponse()
            self.assertEqual(resp.status, 413)
            self.assertEqual(json.loads(resp.read()), {"error": "TOO_LARGE"})
            conn.close()

            bad_consent_manifest, files = helpers.make_batch_parts(key="req-consent")
            bad_consent_manifest["consent"]["version"] = "antiga"
            bad_consent = helpers.build_zip(bad_consent_manifest, files)
            status, _, raw = post_zip(port, bad_consent)
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(raw), {"error": "CONSENT_VERSION"})

            extra = helpers.build_zip(*helpers.make_batch_parts(key="req-extra"), extra_entries={"x.txt": b"x"})
            status, _, raw = post_zip(port, extra)
            self.assertEqual(status, 400)
            self.assertEqual(json.loads(raw), {"error": "BAD_ZIP"})

            status, _, raw = post_zip(port, good)
            self.assertEqual(status, 201)
            status, _, raw = post_zip(port, good)
            self.assertEqual(status, 409)
            self.assertEqual(json.loads(raw), {"error": "DUPLICATE"})
            self.assertEqual(len(list((root / "quarantine").glob("*.zip"))), 1)

    def test_rate_limits_install_ip_global_cap(self):
        root = helpers.temp_data_dir(self)
        with serve(root, install_day_limit=1, ip_hour_limit=50, ip_day_limit=50, global_cap=50) as port:
            self.assertEqual(post_zip(port, helpers.make_valid_batch(key="rl-i1-a"))[0], 201)
            s2, _, raw = post_zip(
                port,
                helpers.make_valid_batch(key="rl-i1-b", install_id=helpers.det_uuid("install:rl-i1-a")),
            )
            self.assertEqual(s2, 429)
            self.assertEqual(json.loads(raw), {"error": "RATE_LIMITED"})
            self.assertEqual(post_zip(port, helpers.make_valid_batch(key="rl-i2"))[0], 201)

        root2 = helpers.temp_data_dir(self)
        with serve(root2, ip_hour_limit=1, install_day_limit=50, global_cap=50) as port:
            self.assertEqual(post_zip(port, helpers.make_valid_batch(key="rl-ip-a"))[0], 201)
            status, _, raw = post_zip(port, helpers.make_valid_batch(key="rl-ip-b"))
            self.assertEqual(status, 429)
            self.assertEqual(json.loads(raw), {"error": "RATE_LIMITED"})

        root3 = helpers.temp_data_dir(self)
        with serve(root3, global_cap=1) as port:
            self.assertEqual(post_zip(port, helpers.make_valid_batch(key="cap-a"))[0], 201)
            status, _, raw = post_zip(port, helpers.make_valid_batch(key="cap-b"))
            self.assertEqual(status, 503)
            self.assertEqual(json.loads(raw), {"error": "UNAVAILABLE"})

    def test_rate_limiter_windows_in_memory(self):
        now = [1000.0]
        limiter = server.RateLimiter(
            install_day_limit=2,
            ip_hour_limit=1,
            ip_day_limit=2,
            clock=lambda: now[0],
        )
        self.assertTrue(limiter.reserve("i1", "1.2.3.4"))
        self.assertFalse(limiter.reserve("i2", "1.2.3.4"))
        now[0] += 3601.0
        self.assertTrue(limiter.ip_allowed("1.2.3.4"))
        self.assertTrue(limiter.reserve("i2", "1.2.3.4"))
        self.assertFalse(limiter.reserve("i3", "1.2.3.4"))  # 2/dia por IP
        now[0] += 86_401.0
        self.assertTrue(limiter.reserve("i2", "1.2.3.4"))
        self.assertTrue(limiter.reserve("i2", "1.2.3.9"))
        self.assertFalse(limiter.reserve("i2", "1.2.3.10"))  # 2/dia por install_id

    def test_delete_token_tombstone_and_snapshot_conflict(self):
        root = helpers.temp_data_dir(self)
        with serve(root) as port:
            data = helpers.make_valid_batch(key="del-ok")
            status, _, raw = post_zip(port, data)
            self.assertEqual(status, 201)
            payload = json.loads(raw)
            batch_id = payload["batch_id"]
            token = payload["delete_token"]
            status, _, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{batch_id}",
                headers={"Authorization": "Bearer errado"},
            )
            self.assertEqual(status, 403)
            self.assertEqual(json.loads(raw), {"error": "FORBIDDEN"})
            status, _, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{helpers.det_uuid('nao-existe')}",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(status, 404)
            self.assertEqual(json.loads(raw), {"error": "NOT_FOUND"})

            status, headers, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{batch_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(status, 204)
            self.assertEqual(raw, b"")
            self.assertIsNone(headers.get("Server"))
            self.assertEqual(list((root / "quarantine").glob("*.zip")), [])
            tomb = json.loads((root / "deleted" / f"{batch_id}.json").read_text())
            self.assertEqual(tomb["batch_id"], batch_id)
            self.assertEqual(tomb["zip_sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(len(tomb["clip_sha256"]), 10)
            self.assertNotIn(token, json.dumps(tomb))

            # idempotente com o mesmo token
            status, _, _ = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{batch_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(status, 204)

        conn = storage.connect(root)
        try:
            row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
            self.assertEqual(row["state"], "deleted")
            self.assertEqual(row["reason"], "deleted_by_owner")
            self.assertIsNone(row["snapshot_id"])
            # Anonimização/limpeza dos dados pessoais/identificadores da linha
            self.assertEqual(row["install_id"], "")
            self.assertEqual(row["session_id"], "")
            self.assertIsNone(row["device_model"])
            self.assertIsNone(row["android_api"])
            # Metadados técnicos/hashes/token/timestamps permanecem para tombstone/dedupe
            self.assertEqual(row["batch_id"], batch_id)
            self.assertEqual(row["zip_sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(row["zip_size"], len(data))
            self.assertEqual(row["delete_token_hash"], storage.token_hash(token))
            self.assertIsNotNone(row["received_at"])
            self.assertIsNotNone(row["deleted_at"])
            self.assertEqual(row["updated_at"], row["deleted_at"])
        finally:
            conn.close()

        # Fluxo completo com 3 contribuidores -> snapshot -> DELETE 409
        root2 = helpers.temp_data_dir(self)
        batches = []
        with serve(root2) as port:
            for idx in range(3):
                key = f"snap-{idx}"
                status, _, raw = post_zip(port, helpers.make_valid_batch(key=key, seed=idx + 1))
                self.assertEqual(status, 201)
                payload = json.loads(raw)
                batches.append((payload["batch_id"], payload["delete_token"], key))
            results = ingest.run_ingest(root2)
            self.assertTrue(all(r["state"] == "quarantine" for r in results), results)
            for batch_id, _, _ in batches:
                ingest.moderate(root2, batch_id, "approved")
            summary = snapshot.create_snapshot(
                root2, version="snapshot-v1-20261226", now="2026-12-26T19:00:00Z"
            )
            self.assertEqual(summary["counts"]["batches"], 3)
            self.assertGreaterEqual(summary["heldout_contributors"], 2)
            batch_id, token, key = batches[0]
            status, _, raw = request(
                port,
                "DELETE",
                f"/v1/voice-contributions/{batch_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(status, 409)
            self.assertEqual(json.loads(raw), {"error": "SNAPSHOTTED"})
            conn = storage.connect(root2)
            try:
                row = conn.execute("SELECT * FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
                self.assertEqual(row["state"], "approved")
                self.assertEqual(row["snapshot_id"], "snapshot-v1-20261226")
            finally:
                conn.close()
            self.assertTrue(any((root2 / "approved").glob("*.zip")))


if __name__ == "__main__":
    unittest.main()
