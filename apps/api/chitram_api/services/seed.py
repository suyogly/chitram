"""Seed demo projects from approved fixtures and the design still."""
import os
import shutil
import subprocess

from chitram import config, pipeline

from .captions import apply_latin_spellings
from .defaults import VERSIONS
from .jsonio import _read_json, _write_json
from .media import ensure_thumb, ensure_thumbs, ensure_waveform, preview_video, probe_video
from .projects import project_card
from .state import default_state, save_state

def _ffmpeg_still_video(image, dest, duration, landscape=True):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if landscape:
        vf = "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,zoompan=z='min(zoom+0.0004,1.04)':d=1:s=1280x720:fps=30"
        # zoompan with looped image is fiddly; use a simple scale/crop plus slight motion via crop
        vf = "scale=1400:788:force_original_aspect_ratio=increase,crop=1280:720:(in_w-1280)/2+8*sin(n/40):(in_h-720)/2"
    else:
        vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920"
    # speech-like audio: amplitude-modulated tone
    cmd = [
        "ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", image,
        "-f", "lavfi", "-i", "sine=frequency=180:sample_rate=48000",
        "-f", "lavfi", "-i", "sine=frequency=240:sample_rate=48000",
        "-filter_complex",
        "[1]volume='0.15+0.12*sin(2*PI*t*2.2)':eval=frame[a1];"
        "[2]volume='0.08+0.08*sin(2*PI*t*3.1)':eval=frame[a2];"
        "[a1][a2]amix=inputs=2:duration=first,afade=t=in:st=0:d=0.05[a]",
        "-vf", vf, "-t", "%.3f" % duration, "-r", "30",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-shortest", dest,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        # simpler fallback
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", image,
             "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000",
             "-vf", "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720",
             "-t", "%.3f" % duration, "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", dest],
            check=True, capture_output=True,
        )
    return dest


def _copy_fixture_outputs(d, duration_hint=54.967):
    ex = os.path.join(config.REPO_ROOT, "examples", "grok-bot-test")
    exp = os.path.join(ex, "expected", "job1-v2")
    os.makedirs(os.path.join(d, "gemini", "interactions", "transcribe-1"), exist_ok=True)
    src_tr = os.path.join(ex, "inputs", "transcript_gemini-transcribe-1.json")
    if not os.path.isfile(src_tr):
        src_tr = os.path.join(ex, "expected", "gemini", "transcript_gemini-transcribe-1.json")
    shutil.copy2(src_tr, os.path.join(d, "gemini", "interactions", "transcribe-1", "transcript_gemini-transcribe-1.json"))
    for v in VERSIONS:
        os.makedirs(os.path.join(d, "captions", v), exist_ok=True)
        shutil.copy2(os.path.join(ex, "inputs", v, "transcript_%s_corrected.json" % v),
                     os.path.join(d, "captions", v))
        dst = os.path.join(d, "captions-" + v)
        os.makedirs(dst, exist_ok=True)
        for f in ("groups.json", "caption_remap.json", "index.html"):
            p = os.path.join(exp, "captions-" + v, f)
            if os.path.isfile(p):
                shutil.copy2(p, os.path.join(dst, f))
        # apply approved romanized spellings onto groups for the editor
        gp = os.path.join(dst, "groups.json")
        if v == "romanized" and os.path.isfile(gp):
            groups = _read_json(gp)
            for g in groups:
                g["text"] = apply_latin_spellings(g.get("text") or "")
            _write_json(gp, groups)
    for f in ("cut_list.json", "cut_list.txt", "timeline.json", "speech_map.json",
              "words_repaired_for_cut.json", "retake_candidates.json", "probe_and_offset.json"):
        p = os.path.join(exp, f)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(d, f))
    shutil.copy2(os.path.join(ex, "inputs", "decisions.json"), os.path.join(d, "decisions.json"))
    st = pipeline.load_state(d)
    name = os.path.splitext(os.path.basename(st["source"]))[0]
    cut = os.path.join(d, name + "_cut.mp4")
    if not os.path.isfile(cut):
        shutil.copy2(st["source"], cut)
    pipeline._record(d, "seed_demo", {"fixtures": True, "duration_hint": duration_hint})


def seed_demo(tenant="local"):
    """Create demo projects from the approved grok-bot-test fixtures and the design still."""
    image = os.path.join(config.REPO_ROOT, "web", "assets", "creator.jpg")
    if not os.path.isfile(image):
        raise pipeline.ChitramError("design still missing: " + image)
    specs = [
        {"id": "grok_bot_test", "aspect": "9:16", "script": "romanized", "duration": 54.967},
        {"id": "kathmandu_morning", "aspect": "9:16", "script": "devanagari", "duration": 78.0},
        {"id": "creator_setup_2026", "aspect": "4:5", "script": "romanized", "duration": 42.0},
    ]
    created = []
    work = os.path.join(config.jobs_root(), "_seed")
    os.makedirs(work, exist_ok=True)
    for spec in specs:
        jid = spec["id"]
        root = os.path.join(config.jobs_root(), tenant, jid)
        if os.path.isdir(root) and os.path.isfile(os.path.join(root, "job.json")):
            created.append(project_card(jid, tenant))
            continue
        src = os.path.join(work, jid + ".mp4")
        _ffmpeg_still_video(image, src, spec["duration"], landscape=True)
        pipeline.create_job(src, jid, tenant)
        d = pipeline.job_dir(jid, tenant)
        _copy_fixture_outputs(d, spec["duration"])
        state = default_state(d)
        state["name"] = jid
        state["script"] = spec["script"]
        state["format"]["aspect"] = spec["aspect"]
        # stretch clip to actual preview duration
        probe = probe_video(preview_video(d))
        state["clips"] = [{"id": "c0", "start": 0.0, "end": probe.get("duration") or spec["duration"]}]
        save_state(d, state, push=False)
        ensure_thumb(d, t=2.0)
        ensure_thumbs(d)
        ensure_waveform(d)
        created.append(project_card(jid, tenant))
    return {"projects": created}

