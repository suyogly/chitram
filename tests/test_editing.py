"""Editing features: aspect, vertical crop, timeline, captions, style, transitions."""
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

from chitram import aspect, captions_edit, editor, graphemes, pipeline, style as stylemod, timeline, vertical  # noqa: E402

EX = os.path.join(ROOT, "examples", "grok-bot-test", "expected", "job1-v2")


def ffmpeg_video(path, size, duration=2.0, color="blue"):
    w, h = size
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=c=%s:s=%dx%d:d=%.2f:r=30" % (color, w, h, duration),
        "-f", "lavfi", "-i", "sine=f=440:d=%.2f" % duration,
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path,
    ]
    subprocess.check_call(cmd)
    return path


class GraphemeSplit(unittest.TestCase):
    def test_latin_letters(self):
        self.assertEqual(graphemes.split_graphemes("kinaki"), list("kinaki"))

    def test_devanagari_vowel_sign_stays_with_consonant(self):
        clusters = graphemes.split_graphemes("कि")
        self.assertEqual(clusters, ["कि"])
        self.assertNotEqual(clusters, ["क", "ि"])

    def test_devanagari_conjunct_is_one_cluster(self):
        clusters = graphemes.split_graphemes("क्ष")
        self.assertEqual(len(clusters), 1)
        self.assertEqual(clusters[0], "क्ष")

    def test_namaste_does_not_split_raw_marks(self):
        clusters = graphemes.split_graphemes("नमस्ते")
        joined = "".join(clusters)
        self.assertEqual(joined, "नमस्ते")
        self.assertTrue(all("\u094d" not in c or c.index("\u094d") > 0 for c in clusters))
        self.assertGreaterEqual(len(clusters), 3)
        self.assertLess(len(clusters), len("नमस्ते"))

    def test_raw_character_split_would_break_marks(self):
        raw = list("कि")
        self.assertEqual(len(raw), 2)
        self.assertEqual(graphemes.split_graphemes("कि"), ["कि"])


class AspectDetection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="chitram-aspect-")
        cls.land = ffmpeg_video(os.path.join(cls.tmp, "land.mp4"), (1280, 720))
        cls.vert = ffmpeg_video(os.path.join(cls.tmp, "vert.mp4"), (720, 1280))
        cls.square = ffmpeg_video(os.path.join(cls.tmp, "square.mp4"), (720, 720))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_landscape_ratio(self):
        p = aspect.probe_video(self.land)
        self.assertEqual(p["orientation"], "landscape")
        self.assertEqual(p["width"], 1280)
        self.assertEqual(p["height"], 720)
        d = aspect.decide_output(p, make_vertical=False)
        self.assertEqual(d["action"], "keep")
        self.assertEqual(d["output_orientation"], "landscape")

    def test_vertical_stays_vertical(self):
        p = aspect.probe_video(self.vert)
        self.assertEqual(p["orientation"], "vertical")
        d = aspect.decide_output(p, make_vertical=True)
        self.assertEqual(d["action"], "keep")
        self.assertIn("already vertical", d["reason"])

    def test_landscape_crops_only_when_asked(self):
        p = aspect.probe_video(self.land)
        asked = aspect.decide_output(p, make_vertical=True)
        self.assertEqual(asked["action"], "crop_9_16")
        self.assertEqual(asked["target_ratio"], "9:16")

    def test_square_classified(self):
        p = aspect.probe_video(self.square)
        self.assertEqual(p["orientation"], "square")

    def test_create_job_records_aspect(self):
        jobs = os.path.join(self.tmp, "jobs")
        os.environ["CHITRAM_JOBS_DIR"] = jobs
        shutil.rmtree(os.path.join(jobs, "local", "aspect-job"), ignore_errors=True)
        info = pipeline.create_job(self.land, "aspect-job")
        self.assertEqual(info["aspect"]["orientation"], "landscape")
        self.assertEqual(info["output_decision"]["action"], "keep")
        st = pipeline.load_state(info["job_dir"])
        self.assertEqual(st["aspect"]["width"], 1280)


class VerticalCropDecision(unittest.TestCase):
    def test_face_kept_centered_in_crop_window(self):
        width, height = 1280, 720
        crop_w, crop_h = aspect.crop_window_size(width, height)
        self.assertEqual(crop_h, 720)
        self.assertAlmostEqual(crop_w / crop_h, 9 / 16, places=2)
        # face on the right third
        cx = 1000
        x = vertical._clamp_x(cx, width, crop_w)
        crop_center = x + crop_w / 2.0
        self.assertAlmostEqual(crop_center, cx, delta=2)
        self.assertGreaterEqual(x, 0)
        self.assertLessEqual(x + crop_w, width)

    def test_no_face_falls_back_to_center_and_records_it(self):
        tmp = tempfile.mkdtemp(prefix="chitram-face-")
        try:
            src = ffmpeg_video(os.path.join(tmp, "land.mp4"), (1280, 720), duration=1.0)
            track = vertical.track_faces(src, detector=lambda t, w, h: [])
            self.assertEqual(track["fallback"], "centered")
            self.assertIn("no face", track["fallback_reason"])
            self.assertEqual(track["faces_found"], 0)
            mid = track["path"][0]["x"]
            expected = vertical._clamp_x(640, 1280, track["crop_w"])
            self.assertEqual(mid, expected)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_left_false_face_is_not_chosen_over_center_speaker(self):
        """Largest-box selection would follow the left curtain; the speaker is centred."""
        tmp = tempfile.mkdtemp(prefix="chitram-false-face-")
        try:
            src = ffmpeg_video(os.path.join(tmp, "land.mp4"), (1280, 720), duration=1.0)

            def detector(t, w, h):
                # Matches the approved-cut failure: a larger false box on the left
                # (cx under 350) plus the real face near x 560-660.
                return [
                    {"x": 40, "y": 90, "w": 190, "h": 190, "cx": 135.0, "cy": 185.0},
                    {"x": 545, "y": 150, "w": 150, "h": 150, "cx": 620.0, "cy": 225.0},
                ]

            # Current buggy rule would pick the left box.
            faces = detector(0, 1280, 720)
            largest = vertical.largest_face(faces)
            self.assertLess(largest["cx"], 350)

            chosen = vertical.choose_face(faces, 1280, 720)
            self.assertGreater(chosen["cx"], 560)
            self.assertLess(chosen["cx"], 660)

            track = vertical.track_faces(src, detector=detector)
            self.assertIsNone(track["fallback"])
            cxs = [s["face"]["cx"] for s in track["samples"] if s["face"]]
            self.assertTrue(cxs)
            self.assertTrue(all(560 <= cx <= 660 for cx in cxs), cxs)
            xs = sorted(p["x"] for p in track["path"])
            median_x = xs[len(xs) // 2]
            self.assertGreater(median_x, 0)
            # 9:16 crop of 1280x720 is 404px wide; centre crop x is about 438.
            self.assertGreater(median_x, 300)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_profile_turn_does_not_follow_left_curtain(self):
        """While the speaker turns, a lone left detection must not drag crop x to 0."""
        tmp = tempfile.mkdtemp(prefix="chitram-profile-")
        try:
            src = ffmpeg_video(os.path.join(tmp, "land.mp4"), (1280, 720), duration=11.0)

            def detector(t, w, h):
                # Real cut: face stays near cx 620, then from ~8.2s to 9.8s the
                # speaker turns and the tracker reports one face on the left curtain.
                if 8.2 <= t <= 9.8:
                    return [{"x": 95, "y": 140, "w": 150, "h": 150, "cx": 170.0, "cy": 215.0}]
                return [{"x": 545, "y": 150, "w": 150, "h": 150, "cx": 620.0, "cy": 225.0}]

            track = vertical.track_faces(src, detector=detector)
            self.assertIsNone(track["fallback"])
            self.assertTrue(track["locked"])
            self.assertEqual(len(set(p["x"] for p in track["path"])), 1)
            by_t = {p["t"]: p for p in track["path"]}

            def at(t):
                # samples are every 0.2 s
                key = min(by_t, key=lambda x: abs(x - t))
                return by_t[key]

            mid = at(5.0)
            self.assertGreater(mid["x"], 300)
            for t in (8.2, 9.0, 9.6, 9.8, 10.0):
                p = at(t)
                self.assertGreater(p["x"], 300, "t=%s crop x=%s cx=%s" % (t, p["x"], p["cx"]))
                self.assertGreater(p["cx"], 500, "t=%s held cx=%s" % (t, p["cx"]))
            # the left curtain must not become the tracked face during the turn
            turned = [s for s in track["samples"] if 8.2 <= s["t"] <= 9.8]
            self.assertTrue(turned)
            for s in turned:
                if s["face"]:
                    self.assertGreater(s["face"]["cx"], 500)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_opencv_without_cascade_falls_back_instead_of_raising(self):
        tmp = tempfile.mkdtemp(prefix="chitram-cv5-")
        try:
            src = ffmpeg_video(os.path.join(tmp, "land.mp4"), (1280, 720), duration=0.6)

            class FakeCv2:
                __version__ = "5.1.0"

            real = vertical._cv2
            vertical._cv2 = lambda: FakeCv2()
            try:
                status = vertical.haar_status()
                self.assertFalse(status["available"])
                self.assertIn("CascadeClassifier", status["reason"])
                track = vertical.track_faces(src)
            finally:
                vertical._cv2 = real
            self.assertEqual(track["fallback"], "centered")
            self.assertIn("CascadeClassifier", track["fallback_reason"])
            self.assertEqual(track["faces_found"], 0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_locked_crop_position_does_not_change_over_time(self):
        tmp = tempfile.mkdtemp(prefix="chitram-locked-")
        try:
            src = ffmpeg_video(os.path.join(tmp, "land.mp4"), (1280, 720), duration=2.0)

            def detector(t, w, h):
                # Face drifts a little; a following crop would change x.
                cx = 610.0 + (12.0 if int(round(t * 5)) % 2 == 0 else -12.0)
                return [{"x": cx - 70, "y": 150, "w": 140, "h": 140, "cx": cx, "cy": 220.0}]

            track = vertical.track_faces(src, detector=detector)
            self.assertTrue(track["locked"])
            self.assertIsNone(track["fallback"])
            xs = [p["x"] for p in track["path"]]
            self.assertTrue(xs)
            self.assertEqual(len(set(xs)), 1, xs)
            self.assertEqual(track["crop_x"], xs[0])
            # median face cx is near 610; crop x should sit near that centre
            expected = vertical._clamp_x(track["median_face_cx"], 1280, track["crop_w"])
            self.assertEqual(track["crop_x"], expected)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_injected_face_moves_crop(self):
        tmp = tempfile.mkdtemp(prefix="chitram-face2-")
        try:
            src = ffmpeg_video(os.path.join(tmp, "land.mp4"), (1280, 720), duration=1.0)

            def detector(t, w, h):
                return [{"x": 900, "y": 200, "w": 120, "h": 120, "cx": 960, "cy": 260}]

            track = vertical.track_faces(src, detector=detector)
            self.assertIsNone(track["fallback"])
            self.assertGreater(track["faces_found"], 0)
            # crop should sit toward the face, not the geometric centre
            center_x = vertical._clamp_x(640, 1280, track["crop_w"])
            self.assertGreater(track["path"][0]["x"], center_x)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_make_vertical_renders_9_16_with_audio(self):
        tmp = tempfile.mkdtemp(prefix="chitram-vert-")
        jobs = os.path.join(tmp, "jobs")
        os.environ["CHITRAM_JOBS_DIR"] = jobs
        try:
            src = ffmpeg_video(os.path.join(tmp, "land.mp4"), (1280, 720), duration=1.0)
            pipeline.create_job(src, "vert-job")
            out = pipeline.make_vertical("vert-job", detector=lambda t, w, h: [])
            self.assertTrue(out["applied"])
            self.assertEqual(out["fallback"], "centered")
            probed = aspect.probe_video(out["output"])
            self.assertEqual(probed["orientation"], "vertical")
            self.assertAlmostEqual(probed["width"] / probed["height"], 9 / 16, places=2)
            self.assertTrue(out["audio"]["has_audio"])
            rec = json.load(open(os.path.join(pipeline.job_dir("vert-job"), "vertical_crop.json")))
            self.assertEqual(rec["fallback"], "centered")
            self.assertTrue(rec["locked"])
            self.assertIsNotNone(rec["crop_x"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_vertical_source_is_not_cropped(self):
        tmp = tempfile.mkdtemp(prefix="chitram-already-")
        jobs = os.path.join(tmp, "jobs")
        os.environ["CHITRAM_JOBS_DIR"] = jobs
        try:
            src = ffmpeg_video(os.path.join(tmp, "vert.mp4"), (720, 1280), duration=1.0)
            pipeline.create_job(src, "already-vert")
            out = pipeline.make_vertical("already-vert")
            self.assertFalse(out["applied"])
            self.assertIn("already vertical", out["reason"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TimelineEdits(unittest.TestCase):
    def test_change_restore_remove_and_retime(self):
        keeps = [
            {"source_start": 1.0, "source_end": 3.0, "start_frame": 30, "end_frame": 90,
             "new_start": 0.0, "new_end": 2.0},
            {"source_start": 5.0, "source_end": 8.0, "start_frame": 150, "end_frame": 240,
             "new_start": 2.0, "new_end": 5.0},
        ]
        changed = timeline.change_boundary(keeps, 0, "end", 3.5)
        self.assertEqual(changed[0]["source_end"], 3.5)
        restored = timeline.restore_section(changed, 3.5, 5.0)
        self.assertEqual(len(restored), 3)
        removed = timeline.remove_section(restored, 6.0, 7.0)
        # second original keep 5-8 becomes 5-6 and 7-8
        spans = [(k["source_start"], k["source_end"]) for k in removed]
        self.assertIn((5.0, 6.0), spans)
        self.assertIn((7.0, 8.0), spans)
        norm, dur = timeline.normalize_keeps(removed, duration=10.0, fps=30)
        self.assertGreater(dur, 0)
        groups = [{
            "group": 0, "start": 0.1, "end": 1.0, "text": "hello there",
            "word_starts": [0.2, 0.6],
            "word_starts_source_video": [1.2, 5.4],
            "first_word_start": 0.2, "last_word_end": 0.8,
        }, {
            "group": 1, "start": 2.1, "end": 3.0, "text": "gone",
            "word_starts": [2.2],
            "word_starts_source_video": [6.5],  # inside the manual removal 6-7
            "first_word_start": 2.2, "last_word_end": 2.5,
        }]
        retimed, dropped = timeline.retime_groups(groups, norm)
        self.assertEqual(dropped, [1])
        self.assertEqual(len(retimed), 1)
        mapped = timeline.map_source_time(1.2, norm)
        self.assertIsNotNone(mapped)
        self.assertAlmostEqual(retimed[0]["word_starts"][0], round(mapped, 3), places=3)

    def test_manual_recut_writes_audio_and_updates_cut_list(self):
        tmp = tempfile.mkdtemp(prefix="chitram-tl-")
        jobs = os.path.join(tmp, "jobs")
        os.environ["CHITRAM_JOBS_DIR"] = jobs
        try:
            src = ffmpeg_video(os.path.join(tmp, "land.mp4"), (640, 360), duration=4.0)
            info = pipeline.create_job(src, "tl-job")
            d = info["job_dir"]
            fps = 30.0
            keeps, dur = timeline.normalize_keeps(
                [{"source_start": 0.0, "source_end": 1.5}, {"source_start": 2.5, "source_end": 4.0}],
                duration=4.0, fps=fps)
            json.dump({"fps": fps, "source_duration": 4.0, "keep_ranges": keeps,
                       "kept_duration_expected": dur, "decisions": {"remove_retakes": []},
                       "params": {"pause_threshold": 1.5, "pad_after": 0.4, "pad_before": 0.1},
                       "removals": [], "joins_new_time": [keeps[1]["new_start"]]},
                      open(os.path.join(d, "cut_list.json"), "w"))
            json.dump({"video_duration": 4.0, "fps": fps, "transcript_time_shift_s": 0},
                      open(os.path.join(d, "probe_and_offset.json"), "w"))
            json.dump({"mapping": keeps, "joins_new_time": []}, open(os.path.join(d, "timeline.json"), "w"))
            # fake a cut output name
            timeline.snapshot_automatic_cut(d)
            result = timeline.edit_timeline(
                "tl-job",
                ops=[{"op": "restore", "source_start": 1.5, "source_end": 2.5}],
                recut=True, rebuild_captions=False)
            self.assertTrue(os.path.isfile(result["cut_video"]))
            self.assertTrue(result["audio"]["has_audio"])
            self.assertGreater(result["kept_duration"], dur - 0.05)
            edited = json.load(open(os.path.join(d, "cut_list.json")))
            self.assertTrue(edited.get("manual_timeline"))
            self.assertEqual(len(edited["keep_ranges"]), 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def _install_caption_fixture(job_dir, version="romanized"):
    proj = os.path.join(job_dir, "captions-" + version)
    src = os.path.join(EX, "captions-" + version)
    shutil.copytree(os.path.join(ROOT, "examples", "grok-bot-test", "hyperframes-template",
                                 "preview-25-fcbe11-3to4-" + version), proj)
    for name in ("index.html", "groups.json", "caption_remap.json"):
        shutil.copy2(os.path.join(src, name), os.path.join(proj, name))
    os.makedirs(os.path.join(proj, "assets", "media"), exist_ok=True)
    return proj


class CaptionEdits(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="chitram-cap-")
        self.jobs = os.path.join(self.tmp, "jobs")
        os.environ["CHITRAM_JOBS_DIR"] = self.jobs
        self.src = ffmpeg_video(os.path.join(self.tmp, "land.mp4"), (1280, 720), duration=1.0)
        pipeline.create_job(self.src, "cap-job")
        self.d = pipeline.job_dir("cap-job")
        _install_caption_fixture(self.d, "romanized")
        _install_caption_fixture(self.d, "devanagari")
        for v in ("romanized", "devanagari"):
            os.makedirs(os.path.join(self.d, "captions", v), exist_ok=True)
            shutil.copy2(os.path.join(ROOT, "examples", "grok-bot-test", "inputs", v,
                                      "transcript_%s_corrected.json" % v),
                         os.path.join(self.d, "captions", v))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_caption_text_edit_survives_in_edited_version_only(self):
        captions_edit.edit_caption_text("cap-job", "romanized", "kinaki", group=11, word=0)
        rom = json.load(open(os.path.join(self.d, "captions-romanized", "groups.json")))
        dev = json.load(open(os.path.join(self.d, "captions-devanagari", "groups.json")))
        self.assertTrue(rom[11]["text"].startswith("kinaki"))
        self.assertNotIn("kinaki", dev[11]["text"])
        html = open(os.path.join(self.d, "captions-romanized", "index.html"), encoding="utf-8").read()
        self.assertIn("kinaki", html)
        self.assertNotIn("kinki", html.split("grp11")[1][:400])

    def test_caption_position_stored_and_written_into_html(self):
        captions_edit.set_caption_position("cap-job", 0.42, 0.61)
        stored = stylemod.load_style(self.d)
        self.assertEqual(stored["global"]["position"]["mode"], "dragged")
        self.assertAlmostEqual(stored["global"]["position"]["x"], 0.42)
        html = open(os.path.join(self.d, "captions-romanized", "index.html"), encoding="utf-8").read()
        self.assertIn("translate(-50%", html)
        self.assertIn("left:537.6px", html)  # 0.42 * 1280

    def test_default_position_stays_lower_center_until_dragged(self):
        st = stylemod.default_style()
        self.assertEqual(st["position"]["mode"], "lower_center")
        self.assertEqual(st["position"]["top_px_720"], 540)
        self.assertEqual(st["size_px"], 25)
        self.assertEqual(st["color_spoken"], "#fcbe11")
        self.assertEqual(st["color_unspoken"], "#A6A6A6")

    def test_per_caption_style_does_not_change_other_groups(self):
        captions_edit.set_caption_style("cap-job", {"size_px": 40, "color_spoken": "#ff0000"}, groups=[2])
        doc = stylemod.load_style(self.d)
        self.assertEqual(doc["global"]["size_px"], 25)
        self.assertEqual(stylemod.style_for_group(doc, 2)["size_px"], 40)
        self.assertEqual(stylemod.style_for_group(doc, 1)["size_px"], 25)
        html = open(os.path.join(self.d, "captions-romanized", "index.html"), encoding="utf-8").read()
        self.assertIn("font-size: 25px", html)  # global default remains in CSS
        # group 2 karaoke uses its own spoken colour
        self.assertIn("#ff0000", html)

    def test_typography_overrides_stored_on_job(self):
        captions_edit.set_caption_style("cap-job", {
            "size_px": 32,
            "font_latin": "Inter",
            "letter_spacing_latin": "-0.01em",
            "word_spacing_em": 0.4,
            "color_spoken": "#fcbe11",
            "color_unspoken": "#A6A6A6",
        })
        path = stylemod.style_path(self.d)
        self.assertTrue(os.path.isfile(path))
        saved = json.load(open(path))
        self.assertEqual(saved["global"]["size_px"], 32)
        html = open(os.path.join(self.d, "captions-romanized", "index.html"), encoding="utf-8").read()
        self.assertIn("font-size: 32px", html)
        self.assertIn("letter-spacing: -0.01em", html)

    def test_custom_font_upload_rejected(self):
        with self.assertRaises(pipeline.ChitramError):
            captions_edit.set_caption_style("cap-job", {"font_latin": "Comic Sans MS"})

    def test_transition_presets_and_letter_split(self):
        captions_edit.set_caption_style("cap-job", {
            "animation": "fade",
            "transition": {"preset": "fade", "unit": "letter", "effect": "fade", "in_s": 0.2, "out_s": 0.2},
        })
        html_rom = open(os.path.join(self.d, "captions-romanized", "index.html"), encoding="utf-8").read()
        self.assertIn("caption-letter", html_rom)
        self.assertIn("gsap.timeline", html_rom)
        self.assertIn("fromTo", html_rom)
        self.assertNotIn("particle", html_rom.lower())
        html_dev = open(os.path.join(self.d, "captions-devanagari", "index.html"), encoding="utf-8").read()
        self.assertIn("caption-letter", html_dev)
        # a Devanagari vowel sign must not appear as its own letter span
        self.assertNotIn('caption-letter" id=', html_dev.split("कि")[0][-20:] if "कि" in html_dev else "ok")
        # clusters: ि should not be a standalone escaped letter if the word कि is present
        if "कि" in html_dev:
            self.assertIn(">कि<", html_dev)

    def test_karaoke_stays_default_animation(self):
        st = stylemod.default_style()
        self.assertEqual(st["animation"], "karaoke")
        self.assertEqual(st["transition"]["preset"], "karaoke")

    def test_particle_burst_rejected(self):
        with self.assertRaises(pipeline.ChitramError):
            captions_edit.set_caption_style("cap-job", {"transition": {"preset": "particle_burst"}})


class EditorApi(unittest.TestCase):
    def test_editor_state_and_position_roundtrip(self):
        tmp = tempfile.mkdtemp(prefix="chitram-ed-")
        jobs = os.path.join(tmp, "jobs")
        os.environ["CHITRAM_JOBS_DIR"] = jobs
        try:
            src = ffmpeg_video(os.path.join(tmp, "land.mp4"), (1280, 720), duration=1.0)
            pipeline.create_job(src, "ed-job")
            d = pipeline.job_dir("ed-job")
            _install_caption_fixture(d, "romanized")
            httpd = editor.serve("ed-job", port=8766)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            time.sleep(0.1)
            try:
                state = json.load(urllib.request.urlopen("http://127.0.0.1:8766/api/state"))
                self.assertEqual(state["job"], "ed-job")
                req = urllib.request.Request(
                    "http://127.0.0.1:8766/api/caption-position",
                    data=json.dumps({"x": 0.5, "y": 0.7}).encode(),
                    headers={"Content-Type": "application/json"}, method="POST")
                out = json.load(urllib.request.urlopen(req))
                self.assertEqual(out["position"]["mode"], "dragged")
            finally:
                httpd.shutdown()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class OriginalsStillUntouched(unittest.TestCase):
    def test_original_tree_matches_handoff(self):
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
                self.assertEqual(h.sha256(open(os.path.join(r, f), "rb").read()).hexdigest(), sums[src], rel)
                n += 1
        self.assertEqual(n, 16)


if __name__ == "__main__":
    unittest.main()
