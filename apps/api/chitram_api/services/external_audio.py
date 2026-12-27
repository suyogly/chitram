"""External audio (music or voice) added on the timeline, and caption timing edits.

Both are stored in the editor state. Nothing here runs unless the user added
external audio or moved/trimmed a caption, so an untouched project exports
exactly as before.
"""
import copy
import json
import os
import shutil
import subprocess

from chitram import pipeline

from .locks import locked_job
from .state import load_state, save_state

AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".flac", ".webm", ".mp4")


def audio_dir(d):
    return os.path.join(d, "ui", "external_audio")


def audio_path(d, state=None):
    ext = ((state or {}).get("timeline") or {}).get("external_audio") or {}
    name = ext.get("file")
    if not name:
        return None
    p = os.path.join(audio_dir(d), os.path.basename(name))
    return p if os.path.isfile(p) else None


def probe_duration(path):
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                        "-of", "json", path], capture_output=True, text=True)
    try:
        info = json.loads(p.stdout or "{}")
    except ValueError:
        info = {}
    if not any(s.get("codec_type") == "audio" for s in info.get("streams", [])):
        return None
    try:
        return float(info.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        return None


@locked_job
def save_external_audio(job, filename, data, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in AUDIO_EXTS:
        raise pipeline.ChitramError("unsupported audio file; use MP3, WAV, M4A, AAC, OGG, Opus, FLAC or WebM")
    os.makedirs(audio_dir(d), exist_ok=True)
    tmp = os.path.join(audio_dir(d), "upload" + ext)
    with open(tmp, "wb") as f:
        f.write(data)
    dur = probe_duration(tmp)
    if not dur or dur <= 0:
        os.remove(tmp)
        raise pipeline.ChitramError("that file has no audio that can be read")
    for old in os.listdir(audio_dir(d)):
        if old.startswith("audio."):
            os.remove(os.path.join(audio_dir(d), old))
    name = "audio" + ext
    os.replace(tmp, os.path.join(audio_dir(d), name))
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    tl = dict(state.get("timeline") or {})
    video_dur = float(((state.get("clips") or [{}])[-1]).get("end") or 0) or dur
    tl["external_audio"] = {
        "file": name,
        "name": os.path.basename(filename or name),
        "duration": round(dur, 3),
        "start": 0.0,
        "source_start": 0.0,
        "source_end": round(min(dur, video_dur), 3),
        "volume": 0.5,
        "muted": False,
    }
    state["timeline"] = tl
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


@locked_job
def remove_external_audio(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    tl = dict(state.get("timeline") or {})
    if not tl.get("external_audio"):
        return prev
    tl["external_audio"] = None
    state["timeline"] = tl
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


def active_external_audio(d, state):
    """The external audio clip to mix, or None."""
    ext = ((state.get("timeline") or {}).get("external_audio")) or None
    if not ext or ext.get("muted"):
        return None
    path = audio_path(d, state)
    if not path:
        return None
    try:
        start = max(0.0, float(ext.get("start") or 0))
        ss = max(0.0, float(ext.get("source_start") or 0))
        se = float(ext.get("source_end") or ext.get("duration") or 0)
        vol = float(ext.get("volume") if ext.get("volume") is not None else 0.5)
    except (TypeError, ValueError):
        return None
    if se - ss < 0.05 or vol <= 0:
        return None
    return {"path": path, "start": start, "source_start": ss, "source_end": se, "volume": max(0.0, min(2.0, vol))}


def mix_external_audio(d, state, mp4):
    """Mix the external audio into an exported mp4. The video stream is copied unchanged."""
    ext = active_external_audio(d, state)
    if not ext or not mp4 or not os.path.isfile(mp4):
        return False
    delay_ms = int(round(ext["start"] * 1000))
    tmp = mp4 + ".extaudio.mp4"
    chain = ("[1:a]atrim=start=%.3f:end=%.3f,asetpts=PTS-STARTPTS,volume=%.3f,"
             "adelay=%d:all=1[ext];") % (ext["source_start"], ext["source_end"], ext["volume"], delay_ms)
    has_audio = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                                "stream=index", "-of", "csv=p=0", mp4], capture_output=True, text=True).stdout.strip()
    if has_audio:
        filt = chain + "[0:a][ext]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]"
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", mp4, "-i", ext["path"], "-filter_complex", filt,
               "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
               "-movflags", "+faststart", tmp]
    else:
        filt = chain + "[ext]apad[a]"
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", mp4, "-i", ext["path"], "-filter_complex", filt,
               "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
               "-movflags", "+faststart", tmp]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not os.path.isfile(tmp):
        if os.path.isfile(tmp):
            os.remove(tmp)
        raise pipeline.ChitramError("could not add the external audio\n" + res.stderr[-1500:])
    os.replace(tmp, mp4)
    return True


# ---------------------------------------------------------------- caption timing
def _baseline_path(d, v):
    return os.path.join(d, "captions-" + v, "groups.timing-baseline.json")


def _timing_changed(groups, caps):
    by_group = {c.get("group"): c for c in caps if c.get("group") is not None}
    for i, g in enumerate(groups):
        c = by_group.get(g.get("group", i))
        if not c:
            continue
        if abs(float(c.get("start") or 0) - float(g.get("start") or 0)) > 0.002:
            return True
        if abs(float(c.get("end") or 0) - float(g.get("end") or 0)) > 0.002:
            return True
    return False


def _apply_timing(groups, caps):
    by_group = {c.get("group"): c for c in caps if c.get("group") is not None}
    out = []
    for i, g in enumerate(groups):
        g = dict(g)
        c = by_group.get(g.get("group", i))
        if c:
            old_start = float(g.get("start") or 0)
            new_start = float(c.get("start") or 0)
            new_end = float(c.get("end") or 0)
            delta = new_start - old_start
            g["start"] = round(new_start, 3)
            g["end"] = round(new_end, 3)
            if g.get("word_starts"):
                g["word_starts"] = [round(min(max(float(w) + delta, new_start), new_end), 3) for w in g["word_starts"]]
            for k in ("first_word_start", "last_word_end"):
                if g.get(k) is not None:
                    g[k] = round(min(max(float(g[k]) + delta, new_start), new_end), 3)
        out.append(g)
    return out


def sync_caption_timing(d, state, version):
    """Make the caption project follow caption start/end edits saved in the editor.

    Returns True when the caption project was rewritten. When no caption timing
    differs from the baseline, nothing is written.
    """
    from chitram import captions_edit, style as stylemod
    proj = os.path.join(d, "captions-" + version)
    groups_path = os.path.join(proj, "groups.json")
    html_path = os.path.join(proj, "index.html")
    if not (os.path.isfile(groups_path) and os.path.isfile(html_path)):
        return False
    base_path = _baseline_path(d, version)
    base_html = base_path.replace("groups.", "index.")
    caps = ((state.get("captions") or {}).get(version)) or []
    current = json.load(open(groups_path, encoding="utf-8"))
    has_base = os.path.isfile(base_path)
    baseline = json.load(open(base_path, encoding="utf-8")) if has_base else current
    changed = _timing_changed(baseline, caps)
    if not changed and not has_base:
        return False
    if changed and not has_base:
        shutil.copy2(groups_path, base_path)
        shutil.copy2(html_path, base_html)
    if changed:
        groups = _apply_timing(baseline, caps)
        edits = captions_edit.load_edits(d)
        groups = captions_edit._apply_text_edits(groups, edits.get(version) or [], version)
        json.dump(groups, open(groups_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        style_doc = stylemod.load_style(d)
        frame = captions_edit._frame_size(d)
        src_html = open(base_html, encoding="utf-8").read() if os.path.isfile(base_html) else open(html_path, encoding="utf-8").read()
        new_html = captions_edit.rebuild_html(src_html, groups, style_doc, frame, version)
        open(html_path, "w", encoding="utf-8").write(new_html)
        return True
    # timing is back to the original: restore the saved groups and HTML exactly
    shutil.copy2(base_path, groups_path)
    if os.path.isfile(base_html):
        shutil.copy2(base_html, html_path)
        os.remove(base_html)
    os.remove(base_path)
    return True
