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
sys.path.insert(0, os.path.join(ROOT, "apps", "api"))

from chitram import pipeline  # noqa: E402
from chitram_api.services import captions as captionmod  # noqa: E402
from chitram_api.services import cuts, exporting, media, projects, state  # noqa: E402


class editor:
    to_srt = staticmethod(captionmod.to_srt)
    strip_stops = staticmethod(captionmod.strip_stops)
    apply_latin_spellings = staticmethod(captionmod.apply_latin_spellings)
    crop_filter = staticmethod(exporting.crop_filter)
    ensure_waveform = staticmethod(media.ensure_waveform)
    ensure_thumbs = staticmethod(media.ensure_thumbs)
    ensure_thumb = staticmethod(media.ensure_thumb)
    save_state = staticmethod(state.save_state)
    default_state = staticmethod(state.default_state)
    apply_patch = staticmethod(state.apply_patch)
    load_state = staticmethod(state.load_state)
    undo = staticmethod(state.undo)
    redo = staticmethod(state.redo)
    split_at = staticmethod(cuts.split_at)
    export_video = staticmethod(exporting.export_video)
    media_dir = staticmethod(media.media_dir)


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
        # new projects keep the source aspect: this 1280x720 clip defaults to 16:9,
        # exported at the 16:9 output size 1920x1080
        self.assertEqual(editor.load_state("ui-clip")["format"]["aspect"], "16:9")
        mp4 = editor.export_video("ui-clip", {"captions": "burned", "script": "romanized"})
        self.assertTrue(os.path.isfile(mp4["path"]))
        self.assertEqual(mp4["aspect"], "16:9")
        self.assertEqual((mp4["width"], mp4["height"]), (1920, 1080))
        self.assertTrue(mp4["audio"]["has_audio"])
        # choosing 9:16 still crops to the vertical 1080x1920 output
        editor.apply_patch("ui-clip", {"format": {"aspect": "9:16"}})
        try:
            vertical = editor.export_video("ui-clip", {"captions": "burned", "script": "romanized"})
            self.assertTrue(os.path.isfile(vertical["path"]))
            self.assertEqual(vertical["aspect"], "9:16")
            self.assertEqual((vertical["width"], vertical["height"]), (1080, 1920))
            self.assertTrue(vertical["audio"]["has_audio"])
        finally:
            editor.apply_patch("ui-clip", {"format": {"aspect": "16:9"}})

    def test_source_copy_untouched(self):
        st = pipeline.load_state(self.d)
        self.assertEqual(pipeline.md5(st["source"]), st["source_md5"])
        self.assertEqual(pipeline.md5(self.src), st["source_md5_original"])



class OriginalsLocked(unittest.TestCase):
    def test_originals_still_locked(self):
        self.assertTrue(os.path.isdir(os.path.join(ROOT, "pipeline", "original")))


if __name__ == "__main__":
    unittest.main()
