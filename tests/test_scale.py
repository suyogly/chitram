"""Queue durability, tenant scoping, strict validation, error handling, seed paths, API types."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "apps", "api"))

from fastapi.testclient import TestClient  # noqa: E402

from chitram_api.main import app  # noqa: E402
from chitram_api.queue import SqliteJobQueue  # noqa: E402


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="chitram-queue-")
        self.q = SqliteJobQueue(os.path.join(self.tmp, "q.sqlite3"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_enqueue_is_durable_and_deduplicated(self):
        a = self.q.enqueue("t1", "job-a")
        again = self.q.enqueue("t1", "job-a")
        self.assertEqual(a["id"], again["id"])
        other_tenant = self.q.enqueue("t2", "job-a")
        self.assertNotEqual(a["id"], other_tenant["id"])
        reopened = SqliteJobQueue(self.q.path)
        self.assertEqual(reopened.get(a["id"])["status"], "queued")

    def test_claim_finish_and_stale_recovery(self):
        a = self.q.enqueue("t1", "job-a")
        claimed = self.q.claim("w1", lease_s=0.2)
        self.assertEqual(claimed["id"], a["id"])
        self.assertEqual(claimed["attempts"], 1)
        self.assertIsNone(self.q.claim("w2", lease_s=5))
        time.sleep(0.3)
        self.assertEqual(self.q.recover_stale(max_attempts=3), [(a["id"], "queued")])
        claimed = self.q.claim("w2", lease_s=5)
        self.assertEqual(claimed["attempts"], 2)
        self.assertFalse(self.q.finish(a["id"], "w1", True))  # old owner cannot finish
        self.assertTrue(self.q.finish(a["id"], "w2", True))
        self.assertEqual(self.q.get(a["id"])["status"], "succeeded")

    def test_stale_job_fails_after_max_attempts(self):
        a = self.q.enqueue("t1", "job-b")
        self.q.claim("w1", lease_s=0.05)
        time.sleep(0.1)
        self.assertEqual(self.q.recover_stale(max_attempts=1), [(a["id"], "failed")])


class ApiScaleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="chitram-scale-")
        os.environ["CHITRAM_JOBS_DIR"] = os.path.join(cls.tmp, "jobs")
        cls.client = TestClient(app, raise_server_exceptions=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_seed_demo_from_clean_checkout(self):
        r = self.client.post("/api/seed-demo")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()["projects"]), 3)

    def test_strict_editor_patch(self):
        self.client.post("/api/seed-demo")
        for bad in ({"nope": 1}, {"style": {"size_px": 999}}, {"style": {"spoken_color": "red"}},
                    {"format": {"aspect": "1:1"}}, {"script": "hindi"}, {"history": []}):
            r = self.client.put("/api/projects/grok_bot_test/editor", json=bad)
            self.assertEqual(r.status_code, 422, (bad, r.text))
            self.assertEqual(r.json()["error"]["code"], "validation_error")
        ok = self.client.put("/api/projects/grok_bot_test/editor", json={"style": {"size_px": 26}})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["style"]["size_px"], 26)
        self.assertEqual(ok.json()["style"]["spoken_color"].lower(), "#fcbe11")

    def test_tenant_scoping_and_validation(self):
        self.client.post("/api/seed-demo", headers={"X-Chitram-Tenant": "alice"})
        alice = self.client.get("/api/projects", headers={"X-Chitram-Tenant": "alice"}).json()
        self.assertEqual(alice["tenant"], "alice")
        self.assertEqual(alice["count"], 3)
        bob = self.client.get("/api/projects?tenant=bob").json()
        self.assertEqual((bob["tenant"], bob["count"]), ("bob", 0))
        self.assertEqual(self.client.get("/api/projects/grok_bot_test/editor",
                                         headers={"X-Chitram-Tenant": "bob"}).status_code, 400)
        for bad in ("../etc", "a/b", "..", "x" * 65):
            r = self.client.get("/api/projects", headers={"X-Chitram-Tenant": bad})
            self.assertEqual(r.status_code, 400, bad)
        self.assertIn(self.client.get("/api/projects/..%2Falice/editor").status_code, (400, 404))

    def test_unhandled_error_does_not_leak(self):
        # Pin the tenant: an earlier test selects tenant bob with ?tenant=bob, and the
        # API remembers that in a cookie, so an unpinned request would read bob's
        # intact copy instead of the corrupted local file.
        local = {"X-Chitram-Tenant": "local"}
        self.client.post("/api/seed-demo", headers=local)
        path = os.path.join(os.environ["CHITRAM_JOBS_DIR"], "local", "creator_setup_2026", "editor.json")
        with open(path) as f:
            backup = f.read()
        try:
            with open(path, "w") as f:
                f.write("{broken")
            r = self.client.get("/api/projects/creator_setup_2026/editor", headers=local)
            self.assertEqual(r.status_code, 500)
            body = r.json()["error"]
            self.assertEqual(body["message"], "internal server error")
            self.assertTrue(body["request_id"])
            self.assertNotIn("JSONDecodeError", r.text)
            self.assertEqual(r.headers.get("x-request-id"), body["request_id"])
            # the corrupt file is reported, not silently replaced with defaults
            with open(path) as f:
                self.assertEqual(f.read(), "{broken")
        finally:
            with open(path, "w") as f:
                f.write(backup)

    def test_ready_and_range(self):
        r = self.client.get("/api/ready")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.client.post("/api/seed-demo")
        p = self.client.get("/api/projects/grok_bot_test/media/preview", headers={"Range": "bytes=0-99"})
        self.assertEqual(p.status_code, 206)
        self.assertEqual(len(p.content), 100)

    def test_generated_api_types_are_current(self):
        p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "generate_api_types.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_export_fonts_path_exists(self):
        self.assertTrue(os.path.isdir(os.path.join(ROOT, "apps", "web", "public", "fonts")))
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "apps", "web", "public", "assets", "creator.jpg")))


if __name__ == "__main__":
    unittest.main()
