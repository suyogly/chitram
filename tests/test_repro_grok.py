"""Reproduce the approved grok-bot-test job1-v2 cut and captions from the stored inputs.

Needs the source video: CHITRAM_TEST_SOURCE=/path/grok_bot_test.mov (md5 0d1b4b1e86a59854483b6321ab725809).
Set CHITRAM_TEST_RENDER=1 to also render captions with HyperFrames (slow).
"""
import filecmp
import hashlib
import json
import os
import shutil
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from chitram import pipeline  # noqa: E402

EX = os.path.join(ROOT, "examples", "grok-bot-test")
EXP = os.path.join(EX, "expected", "job1-v2")
SOURCE = os.environ.get("CHITRAM_TEST_SOURCE")


def md5(p):
    with open(p, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def load(p):
    with open(p) as f:
        return json.load(f)


class OriginalsUnchanged(unittest.TestCase):
    def test_originals_match_handoff_checksums(self):
        import hashlib as h
        sums = {}
        for line in open(os.path.join(ROOT, "pipeline", "HANDOFF_SHA256SUMS")):
            digest, path = line.rstrip("\n").split("  ", 1)
            sums[path[2:] if path.startswith("./") else path] = digest
        mapping = {"cut/": "cut/", "connectors/": "connectors/", "captions/": "projects/grok-bot-test/captions/",
                   "job1-v2/": "projects/grok-bot-test/job1-v2/"}
        base = os.path.join(ROOT, "pipeline", "original")
        n = 0
        for r, _, fs in os.walk(base):
            for f in fs:
                rel = os.path.relpath(os.path.join(r, f), base)
                src = next(v + rel[len(k):] for k, v in mapping.items() if rel.startswith(k))
                self.assertIn(src, sums, rel)
                self.assertEqual(h.sha256(open(os.path.join(r, f), "rb").read()).hexdigest(), sums[src], rel)
                n += 1
        self.assertEqual(n, 16)


@unittest.skipUnless(SOURCE and os.path.isfile(SOURCE or ""), "set CHITRAM_TEST_SOURCE to the grok_bot_test.mov source")
class ReproGrok(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.jobs = os.path.join(ROOT, "data", "test-jobs")
        os.environ["CHITRAM_JOBS_DIR"] = cls.jobs
        shutil.rmtree(os.path.join(cls.jobs, "local", "repro-test"), ignore_errors=True)
        cls.src_md5 = md5(SOURCE)
        pipeline.create_job(SOURCE, "repro-test")
        d = pipeline.job_dir("repro-test")
        cls.d = d
        os.makedirs(os.path.join(d, "gemini", "interactions", "transcribe-1"), exist_ok=True)
        shutil.copy2(os.path.join(EX, "inputs", "transcript_gemini-transcribe-1.json"), os.path.join(d, "gemini", "interactions", "transcribe-1"))
        for v in ("romanized", "devanagari"):
            os.makedirs(os.path.join(d, "captions", v), exist_ok=True)
            shutil.copy2(os.path.join(EX, "inputs", v, "transcript_%s_corrected.json" % v), os.path.join(d, "captions", v))
        pipeline.analyze_cut("repro-test")
        pipeline.set_cut_decisions("repro-test", os.path.join(EX, "inputs", "decisions.json"))
        cls.cut = pipeline.apply_cut("repro-test")
        cls.caps = pipeline.build_captions("repro-test")

    def test_cut_lists(self):
        for f in ("timeline.json", "speech_map.json", "words_repaired_for_cut.json", "retake_candidates.json"):
            self.assertEqual(load(os.path.join(self.d, f)), load(os.path.join(EXP, f)), f)
        for f in ("cut_list.json", "probe_and_offset.json"):
            a, b = load(os.path.join(self.d, f)), load(os.path.join(EXP, f))
            for k in ("source", "copy", "aligned_working", "aligned_16k"):
                a.pop(k, None); b.pop(k, None)   # recorded paths differ by job location
            self.assertEqual(a, b, f)

    def test_cut_video_identical(self):
        self.assertEqual(md5(os.path.join(self.d, "grok_bot_test_cut.mp4")),
                         "af55ab452fe27e269d8b1461bdfb3260")
        self.assertTrue(self.cut["audio"]["has_audio"])

    def test_captions_identical(self):
        for v in ("romanized", "devanagari"):
            for f in ("index.html", "groups.json", "caption_remap.json"):
                self.assertTrue(filecmp.cmp(os.path.join(self.d, "captions-" + v, f), os.path.join(EXP, "captions-" + v, f), shallow=False), v + "/" + f)

    def test_source_untouched(self):
        self.assertEqual(md5(SOURCE), self.src_md5)
        self.assertEqual(self.src_md5, "0d1b4b1e86a59854483b6321ab725809")

    @unittest.skipUnless(os.environ.get("CHITRAM_TEST_RENDER") == "1", "set CHITRAM_TEST_RENDER=1")
    def test_render_has_audio(self):
        out = pipeline.render_captions("repro-test")
        for v, info in out.items():
            self.assertTrue(info["has_audio"], v)
            self.assertTrue(info["audible"], v)


if __name__ == "__main__":
    unittest.main()
