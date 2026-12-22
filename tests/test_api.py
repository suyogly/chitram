"""FastAPI contract tests: health, projects, editor, range playback, upload, export."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "apps", "api"))

from fastapi.testclient import TestClient  # noqa: E402

from chitram import pipeline  # noqa: E402
from chitram_api.main import app  # noqa: E402
from chitram_api.services import captions, state  # noqa: E402


def make_video(path, seconds=3):
    subprocess.check_call(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=beige:s=640x360:d=%s" % seconds,
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=%s" % seconds,
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", path],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="chitram-api-")
        os.environ["CHITRAM_JOBS_DIR"] = os.path.join(cls.tmp, "jobs")
        cls.src = os.path.join(cls.tmp, "clip.mp4")
        make_video(cls.src, 3)
        pipeline.create_job(cls.src, "api-clip")
        d = pipeline.job_dir("api-clip")
        for version in ("romanized", "devanagari"):
            os.makedirs(os.path.join(d, "captions-" + version), exist_ok=True)
            json.dump([{
                "group": 0, "start": 0.2, "end": 1.6, "text": "kinaki I want to.",
                "word_starts": [0.2, 0.5, 0.8, 1.1],
            }], open(os.path.join(d, "captions-" + version, "groups.json"), "w"))
        state.save_state(d, state.default_state(d), push=False)
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_openapi_and_health(self):
        spec = self.client.get("/openapi.json")
        self.assertEqual(spec.status_code, 200)
        self.assertIn("/api/projects", spec.json()["paths"])
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertTrue(health.json()["ok"])

    def test_projects_editor_undo_split(self):
        listed = self.client.get("/api/projects").json()
        self.assertIn("api-clip", [p["id"] for p in listed["projects"]])
        editor = self.client.get("/api/projects/api-clip/editor")
        self.assertEqual(editor.status_code, 200)
        self.assertTrue(editor.json()["waveform"]["peaks"])
        patched = self.client.put("/api/projects/api-clip/editor", json={"script": "devanagari"})
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["script"], "devanagari")
        undone = self.client.post("/api/projects/api-clip/undo")
        self.assertEqual(undone.json()["script"], "romanized")
        split = self.client.post("/api/projects/api-clip/split", json={"t": 1.2})
        self.assertEqual(len(split.json()["clips"]), 2)

    def test_range_preview_and_srt(self):
        full = self.client.get("/api/projects/api-clip/media/preview")
        self.assertEqual(full.status_code, 200)
        partial = self.client.get("/api/projects/api-clip/media/preview", headers={"Range": "bytes=0-15"})
        self.assertEqual(partial.status_code, 206)
        self.assertEqual(len(partial.content), 16)
        srt = self.client.get("/api/projects/api-clip/srt?script=romanized")
        self.assertEqual(srt.status_code, 200)
        self.assertIn(b"kinaki I want to", srt.content)
        self.assertNotIn(b".", srt.content.split(b"-->")[1])

    def test_streaming_upload_rejects_bad_type_and_accepts_mp4(self):
        bad = self.client.post("/api/projects", files={"file": ("notes.txt", b"hello", "text/plain")})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()["error"]["code"], "chitram_error")
        with open(self.src, "rb") as fh:
            ok = self.client.post("/api/projects", files={"file": ("clip.mp4", fh, "video/mp4")})
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.json()["id"])

    def test_export_srt(self):
        exported = self.client.post("/api/projects/api-clip/export", json={"captions": "srt", "script": "romanized"})
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(exported.json()["kind"], "srt")
        self.assertTrue(exported.json()["download"].endswith(".srt"))

    def test_caption_helpers_keep_approved_spellings(self):
        self.assertEqual(captions.apply_latin_spellings("kinki gardeichu"), "kinaki gardaichhu")
        self.assertEqual(captions.strip_stops("hello."), "hello")


if __name__ == "__main__":
    unittest.main()
