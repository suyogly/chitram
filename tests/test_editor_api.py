"""Editor helpers and HTTP API: projects, SRT, waveform, undo/redo, split, export."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from chitram import pipeline, webui as editor  # noqa: E402
from chitram.webapp import Handler  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402


def make_video(path, seconds=3):
    subprocess.check_call(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=beige:s=1280x720:d=%s" % seconds,
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=%s" % seconds,
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", path],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


class EditorHelpers(unittest.TestCase):
    def test_srt_strips_stops_and_formats_time(self):
        srt = editor.to_srt([
            {"start": 1.2, "end": 2.5, "text": "kinaki I want to.", "visible": True},
            {"start": 2.5, "end": 3.0, "text": "hidden", "visible": False},
        ])
        self.assertIn("00:00:01,200 --> 00:00:02,500", srt)
        self.assertIn("kinaki I want to", srt)
        self.assertNotIn("hidden", srt)
        self.assertNotIn(".", srt.split("-->")[1])
        self.assertNotIn("।", editor.strip_stops("नमस्ते।"))

    def test_latin_spellings(self):
        self.assertEqual(editor.apply_latin_spellings("kinki I want to"), "kinaki I want to")
        self.assertEqual(editor.apply_latin_spellings("ahile edit gardeichu"), "ahile edit gardaichhu")

    def test_crop_filter_aspects(self):
        probe = {"width": 1280, "height": 720}
        vf, w, h = editor.crop_filter(probe, {"aspect": "9:16", "zoom": 100, "pan_x": 0})
        self.assertEqual((w, h), (1080, 1920))
        self.assertIn("crop=", vf)
        vf, w, h = editor.crop_filter(probe, {"aspect": "4:5", "zoom": 110, "pan_x": 20})
        self.assertEqual((w, h), (1080, 1350))
        vf, w, h = editor.crop_filter(probe, {"aspect": "16:9", "zoom": 100, "pan_x": 0})
        self.assertEqual((w, h), (1920, 1080))


class EditorJob(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="chitram-ui-")
        os.environ["CHITRAM_JOBS_DIR"] = os.path.join(cls.tmp, "jobs")
        cls.src = os.path.join(cls.tmp, "clip.mp4")
        make_video(cls.src, 4)
        pipeline.create_job(cls.src, "ui-clip")
        cls.d = pipeline.job_dir("ui-clip")
        # minimal caption fixtures so the editor has something to show
        for v, text in (("romanized", "kinaki I want to"), ("devanagari", "किनकि I want to")):
            os.makedirs(os.path.join(cls.d, "captions-" + v), exist_ok=True)
            json.dump([{
                "group": 0, "start": 0.2, "end": 1.8, "text": text, "displayed_words": 4,
                "token_indices": [0, 1, 2, 3], "word_starts": [0.2, 0.5, 0.9, 1.3],
            }], open(os.path.join(cls.d, "captions-" + v, "groups.json"), "w"))
        json.dump({
            "source_duration": 4.0, "kept_duration_expected": 3.2,
            "keep_ranges": [{"new_start": 0, "new_end": 3.2, "source_start": 0.4, "source_end": 3.6}],
            "removals": [{"id": 0, "source_start": 0.0, "source_end": 0.4, "duration": 0.4,
                          "kinds": ["lead_in"], "reasons": ["lead-in"], "word_indices": [],
                          "words_romanized": ""}],
        }, open(os.path.join(cls.d, "cut_list.json"), "w"))
        editor.save_state(cls.d, editor.default_state(cls.d), push=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_waveform_and_thumbs(self):
        wave = editor.ensure_waveform(self.d, buckets=32)
        self.assertEqual(len(wave["peaks"]), 32)
        self.assertTrue(any(p > 0 for p in wave["peaks"]))
        thumbs = editor.ensure_thumbs(self.d, count=4)
        self.assertGreaterEqual(len(thumbs), 1)
        self.assertTrue(editor.ensure_thumb(self.d))

    def test_undo_redo_and_split(self):
        editor.apply_patch("ui-clip", {"script": "devanagari"})
        st = editor.load_state("ui-clip")
        self.assertEqual(st["script"], "devanagari")
        st = editor.undo("ui-clip")
        self.assertEqual(st["script"], "romanized")
        st = editor.redo("ui-clip")
        self.assertEqual(st["script"], "devanagari")
        st = editor.split_at("ui-clip", 1.5)
        self.assertEqual(len(st["clips"]), 2)

    def test_export_srt_and_mp4(self):
        srt = editor.export_video("ui-clip", {"captions": "srt", "script": "romanized"})
        self.assertTrue(os.path.isfile(srt["path"]))
        body = open(srt["path"], encoding="utf-8").read()
        self.assertIn("kinaki I want to", body)
        self.assertNotIn("।", body)
        mp4 = editor.export_video("ui-clip", {"captions": "burned", "script": "romanized"})
        self.assertTrue(os.path.isfile(mp4["path"]))
        self.assertEqual(mp4["width"], 1080)
        self.assertEqual(mp4["height"], 1920)
        self.assertTrue(mp4["audio"]["has_audio"])

    def test_source_copy_untouched(self):
        st = pipeline.load_state(self.d)
        self.assertEqual(pipeline.md5(st["source"]), st["source_md5"])
        self.assertEqual(pipeline.md5(self.src), st["source_md5_original"])


class HttpApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="chitram-http-")
        os.environ["CHITRAM_JOBS_DIR"] = os.path.join(cls.tmp, "jobs")
        cls.src = os.path.join(cls.tmp, "clip.mp4")
        make_video(cls.src, 3)
        pipeline.create_job(cls.src, "http-clip")
        d = pipeline.job_dir("http-clip")
        os.makedirs(os.path.join(d, "captions-romanized"), exist_ok=True)
        os.makedirs(os.path.join(d, "captions-devanagari"), exist_ok=True)
        groups = [{"group": 0, "start": 0.1, "end": 1.2, "text": "hello there", "word_starts": [0.1, 0.6]}]
        json.dump(groups, open(os.path.join(d, "captions-romanized", "groups.json"), "w"))
        json.dump(groups, open(os.path.join(d, "captions-devanagari", "groups.json"), "w"))
        editor.save_state(d, editor.default_state(d), push=False)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.port, path)

    def get(self, path):
        with urllib.request.urlopen(self.url(path)) as r:
            return r.status, r.read(), r.headers.get_content_type()

    def post(self, path, payload=None):
        data = json.dumps(payload or {}).encode()
        req = urllib.request.Request(self.url(path), data=data, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read().decode())

    def test_index_and_projects(self):
        status, body, _ = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Chitram", body)
        status, body, _ = self.get("/api/projects")
        data = json.loads(body.decode())
        ids = [p["id"] for p in data["projects"]]
        self.assertIn("http-clip", ids)

    def test_editor_and_srt(self):
        status, body, _ = self.get("/api/projects/http-clip/editor")
        data = json.loads(body.decode())
        self.assertTrue(data["waveform"]["peaks"])
        status, body, ctype = self.get("/api/projects/http-clip/srt?script=romanized")
        self.assertIn(b"hello there", body)

    def test_originals_still_locked(self):
        sums = os.path.join(ROOT, "pipeline", "HANDOFF_SHA256SUMS")
        self.assertTrue(os.path.isfile(sums))
        # byte-for-byte check is in test_repro_grok; here we just confirm the originals tree exists
        self.assertTrue(os.path.isdir(os.path.join(ROOT, "pipeline", "original")))


if __name__ == "__main__":
    unittest.main()
