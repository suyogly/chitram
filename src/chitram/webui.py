"""Editor state, media helpers, SRT/ASS export, and demo seeding for the web UI.

Processing still goes through pipeline.py and the unmodified original scripts.
This module stores UI edits in editor.json, never touching the source video.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import shutil
import struct
import subprocess
import threading
import time
import wave

from . import captions_edit, config, pipeline, style as stylemod, timeline

VERSIONS = pipeline.VERSIONS
HISTORY_LIMIT = 80
PROCESS_LOCKS = {}
PROCESS_LOCK = threading.Lock()

DEFAULT_STYLE = {
    "preset": "karaoke",
    "scope": "all",
    "supporting_font": "Inter",
    "supporting_color": "#A6A6A6",
    "spoken_font": "Cormorant Garamond Italic",
    "spoken_color": "#FCBE11",
    "size_px": 25,
    "spacing_em": -0.03,
    "transition_phase": "in",
    "transition_unit": "word",
    "words_per_caption": "3-4",
    "position": "bottom-center",
    "caption_x": 0.5,
    "caption_y": 0.62,
}

DEFAULT_FORMAT = {
    "aspect": "9:16",
    "keep_face_centered": True,
    "pan_x": 0,
    "zoom": 100,
}

DEFAULT_PACING = {
    "max_pause": 0.5,
    "remove_retakes": True,
    "pause_threshold": 1.5,
}

ASPECT_SIZE = {
    "9:16": (1080, 1920),
    "4:5": (1080, 1350),
    "16:9": (1920, 1080),
}

SPELLING_LATIN = {
    "kinki": "kinaki",
    "gardeichu": "gardaichhu",
}

EMPH = {
    "want", "chiya", "desk", "grok", "video", "bot", "potential", "fantastically",
}


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def editor_path(d):
    return os.path.join(d, "editor.json")


def media_dir(d):
    p = os.path.join(d, "ui")
    os.makedirs(p, exist_ok=True)
    return p


def _read_json(path, default=None):
    if not os.path.isfile(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def probe_video(path):
    if not path or not os.path.isfile(path):
        return {}
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,duration,avg_frame_rate:format=duration",
         "-of", "json", path],
        capture_output=True, text=True,
    )
    info = json.loads(p.stdout or "{}")
    st = (info.get("streams") or [{}])[0]
    dur = st.get("duration") or (info.get("format") or {}).get("duration")
    w, h = int(st.get("width") or 0), int(st.get("height") or 0)
    aspect = "16:9"
    if w and h:
        r = w / h
        if r < 0.7:
            aspect = "9:16"
        elif r < 0.9:
            aspect = "4:5"
    return {"width": w, "height": h, "duration": float(dur or 0), "source_aspect": aspect}


def preview_video(d):
    cut = pipeline.cut_output(d)
    if os.path.isfile(cut):
        return cut
    st = pipeline.load_state(d)
    return st["source"]


def apply_latin_spellings(text):
    if not isinstance(text, str):
        return text

    def repl(m):
        w = m.group(0)
        low = w.lower()
        fixed = SPELLING_LATIN.get(low)
        if not fixed:
            return w
        if w[:1].isupper():
            return fixed[:1].upper() + fixed[1:]
        return fixed

    return re.sub(r"[A-Za-z]+", repl, text)


def strip_stops(text):
    return (text or "").replace(".", "").replace("।", "")


def load_groups(d, version):
    path = os.path.join(d, "captions-" + version, "groups.json")
    groups = _read_json(path, []) or []
    out = []
    for i, g in enumerate(groups):
        words = [strip_stops(apply_latin_spellings(w) if version == "romanized" else w)
                 for w in (g.get("text") or "").split()]
        text = " ".join(words)
        starts = list(g.get("word_starts") or [])
        item = {
            "id": "g%d" % g.get("group", i),
            "group": g.get("group", i),
            "start": float(g.get("start") or 0),
            "end": float(g.get("end") or 0),
            "text": text,
            "words": words,
            "word_starts": starts,
            "visible": True,
            "token_indices": g.get("token_indices") or [],
        }
        out.append(item)
    return out


def default_state(d):
    st = pipeline.load_state(d)
    video = preview_video(d)
    probe = probe_video(video)
    duration = probe.get("duration") or 0
    captions = {v: load_groups(d, v) for v in VERSIONS}
    clips = [{"id": "c0", "start": 0.0, "end": duration or 0.0}]
    return {
        "job_id": st["job_id"],
        "name": st["job_id"],
        "script": "romanized",
        "style": copy.deepcopy(DEFAULT_STYLE),
        "caption_overrides": {},
        "format": copy.deepcopy(DEFAULT_FORMAT),
        "pacing": copy.deepcopy(DEFAULT_PACING),
        "captions": captions,
        "clips": clips,
        "splits": [],
        "hidden_cuts": [],
        "selected_cut": None,
        "playhead": 0.0,
        "updated_at": _now(),
        "history": [],
        "future": [],
        "status": job_progress(d),
    }


def snapshot(state):
    keep = ("script", "style", "caption_overrides", "format", "pacing", "captions",
            "clips", "splits", "hidden_cuts", "selected_cut")
    return {k: copy.deepcopy(state.get(k)) for k in keep}


def load_state(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    path = editor_path(d)
    if os.path.isfile(path):
        state = _read_json(path)
        # refresh captions from disk if the editor has none yet
        if not (state.get("captions") or {}).get("romanized") and os.path.isfile(
                os.path.join(d, "captions-romanized", "groups.json")):
            state["captions"] = {v: load_groups(d, v) for v in VERSIONS}
            save_state(d, state, push=False)
        state["status"] = job_progress(d)
        return state
    state = default_state(d)
    save_state(d, state, push=False)
    return state


def save_state(d, state, push=True, previous=None):
    state = copy.deepcopy(state)
    if push and previous is not None:
        hist = list(previous.get("history") or [])
        hist.append(snapshot(previous))
        state["history"] = hist[-HISTORY_LIMIT:]
        state["future"] = []
    elif "history" not in state:
        state["history"] = []
        state["future"] = []
    state["updated_at"] = _now()
    state.pop("status", None)
    _write_json(editor_path(d), state)
    return state


def apply_patch(job, patch, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    for k, v in (patch or {}).items():
        if k in ("history", "future", "status"):
            continue
        state[k] = v
    # Persist caption text/style/position through the existing editing layer.
    try:
        style = state.get("style") or {}
        captions_edit.set_caption_style(job, {
            "size_px": style.get("size_px") or 25,
            "color_spoken": style.get("spoken_color") or "#fcbe11",
            "color_unspoken": style.get("supporting_color") or "#A6A6A6",
            "letter_spacing_latin": "%sem" % (style.get("spacing_em") if style.get("spacing_em") is not None else -0.03),
            "animation": style.get("preset") or "karaoke",
            "transition": {
                "preset": "karaoke" if (style.get("preset") or "karaoke") == "karaoke" else "fade",
                "unit": style.get("transition_unit") or "word",
            },
            "position": {"mode": "dragged", "x": style.get("caption_x") or 0.5, "y": style.get("caption_y") or 0.62},
        }, tenant=tenant)
        version = state.get("script") or "romanized"
        old_caps = ((prev.get("captions") or {}).get(version) or [])
        new_caps = ((state.get("captions") or {}).get(version) or [])
        old_by_id = {c.get("id"): c for c in old_caps}
        for cap in new_caps:
            before = old_by_id.get(cap.get("id"))
            if before and before.get("text") != cap.get("text") and cap.get("group") is not None:
                captions_edit.edit_caption_text(job, version, cap.get("text") or "", tenant, group=cap.get("group"))
    except Exception:
        pass
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


def undo(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    state = load_state(job, tenant)
    hist = list(state.get("history") or [])
    if not hist:
        return state
    future = list(state.get("future") or [])
    future.append(snapshot(state))
    prev = hist.pop()
    for k, v in prev.items():
        state[k] = v
    state["history"] = hist
    state["future"] = future[-HISTORY_LIMIT:]
    save_state(d, state, push=False)
    return load_state(job, tenant)


def redo(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    state = load_state(job, tenant)
    future = list(state.get("future") or [])
    if not future:
        return state
    hist = list(state.get("history") or [])
    hist.append(snapshot(state))
    nxt = future.pop()
    for k, v in nxt.items():
        state[k] = v
    state["history"] = hist[-HISTORY_LIMIT:]
    state["future"] = future
    save_state(d, state, push=False)
    return load_state(job, tenant)


def cuts_for_job(d, state=None):
    edl = _read_json(os.path.join(d, "cut_list.json"), {}) or {}
    hidden = set((state or {}).get("hidden_cuts") or [])
    items = []
    for rem in edl.get("removals") or []:
        kinds = rem.get("kinds") or []
        kind = "retake" if "retake" in kinds or "false_start" in kinds else "pause"
        label = "Retake removed" if kind == "retake" else "Pause shortened"
        if "false_start" in kinds:
            label = "False start removed"
        kept = 0.5 if kind == "pause" else 0.0
        items.append({
            "id": rem.get("id"),
            "kind": kind,
            "label": label,
            "source_start": rem.get("source_start"),
            "source_end": rem.get("source_end"),
            "duration": rem.get("duration"),
            "kept_air": kept,
            "words": rem.get("words_romanized") or rem.get("words_original") or "",
            "reasons": rem.get("reasons") or [],
            "word_indices": rem.get("word_indices") or [],
            "active": rem.get("id") not in hidden,
        })
    src = float(edl.get("source_duration") or 0)
    kept = float(edl.get("kept_duration_expected") or 0)
    saved = round(max(0.0, src - kept), 1) if src and kept else 0.0
    return {"cuts": items, "saved_time": saved, "source_duration": src, "kept_duration": kept,
            "keep_ranges": edl.get("keep_ranges") or [], "pause_log": edl.get("pause_log") or []}


def job_progress(d):
    st = pipeline.load_state(d)
    steps = st.get("steps") or {}
    ready = os.path.isfile(os.path.join(d, "captions-romanized", "groups.json"))
    err = st.get("error")
    stage = "ready" if ready else (st.get("processing") or "uploaded")
    if err:
        stage = "error"
    return {
        "stage": stage,
        "ready": ready,
        "error": err,
        "steps": list(steps.keys()),
        "processing": bool(st.get("processing")),
    }


def relative_edited(ts):
    if not ts:
        return "Just now"
    try:
        # 2026-12-22T07:49:00+0000
        t = time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")
        delta = max(0, time.time() - time.mktime(t))
    except Exception:
        return ts
    if delta < 90:
        return "Edited just now"
    if delta < 3600:
        return "Edited %dm ago" % int(delta // 60)
    if delta < 86400:
        return "Edited %dh ago" % int(delta // 3600)
    if delta < 172800:
        return "Yesterday"
    return "%d days ago" % int(delta // 86400)


def project_card(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    st = pipeline.load_state(d)
    ed = _read_json(editor_path(d), {}) or {}
    video = preview_video(d)
    probe = probe_video(video) if os.path.isfile(video) else {}
    aspect = (ed.get("format") or {}).get("aspect") or "9:16"
    script = ed.get("script") or "romanized"
    script_label = "Romanized" if script == "romanized" else "Devanagari + English"
    groups = ((ed.get("captions") or {}).get(script) or load_groups(d, script) or [])
    preview_caption = ""
    spoken = ""
    if groups:
        g = groups[min(len(groups) - 1, max(0, len(groups) // 2))]
        words = g.get("words") or (g.get("text") or "").split()
        if words:
            spoken = words[min(1, len(words) - 1)]
            preview_caption = " ".join(words)
    thumb = os.path.join(media_dir(d), "thumb.jpg")
    return {
        "id": st["job_id"],
        "name": ed.get("name") or st["job_id"],
        "duration": probe.get("duration") or 0,
        "aspect": aspect,
        "script": script,
        "script_label": script_label,
        "edited": relative_edited(ed.get("updated_at") or st.get("updated_at") or st.get("created_at")),
        "updated_at": ed.get("updated_at") or st.get("updated_at") or st.get("created_at"),
        "ready": os.path.isfile(os.path.join(d, "captions-romanized", "groups.json")),
        "status": job_progress(d),
        "preview_caption": preview_caption,
        "spoken_word": spoken,
        "has_thumb": os.path.isfile(thumb),
        "source_aspect": probe.get("source_aspect"),
    }


def list_projects(tenant="local"):
    jobs = pipeline.list_jobs(tenant).get("jobs") or []
    cards = [project_card(j, tenant) for j in jobs]
    cards.sort(key=lambda c: c.get("updated_at") or "", reverse=True)
    return {"tenant": tenant, "projects": cards, "count": len(cards)}


def ensure_thumb(d, t=1.0):
    out = os.path.join(media_dir(d), "thumb.jpg")
    src = preview_video(d)
    if os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(src):
        return out
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", str(max(0.1, t)), "-i", src,
         "-frames:v", "1", "-q:v", "3", out],
        capture_output=True,
    )
    if not os.path.isfile(out):
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", src, "-frames:v", "1", "-q:v", "3", out],
            capture_output=True,
        )
    return out if os.path.isfile(out) else None


def ensure_thumbs(d, count=16):
    folder = os.path.join(media_dir(d), "thumbs")
    os.makedirs(folder, exist_ok=True)
    src = preview_video(d)
    probe = probe_video(src)
    dur = probe.get("duration") or 1
    paths = []
    for i in range(count):
        t = (i + 0.5) * dur / count
        out = os.path.join(folder, "%02d.jpg" % i)
        if not os.path.isfile(out):
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-ss", "%.3f" % t, "-i", src,
                 "-frames:v", "1", "-vf", "scale=80:-1", "-q:v", "5", out],
                capture_output=True,
            )
        if os.path.isfile(out):
            paths.append({"t": t, "file": "thumbs/%02d.jpg" % i})
    return paths


def ensure_waveform(d, buckets=240):
    out = os.path.join(media_dir(d), "waveform.json")
    src = preview_video(d)
    if os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(src):
        return _read_json(out)
    raw = os.path.join(media_dir(d), "wave.s16")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", src, "-ac", "1", "-ar", "8000",
         "-f", "s16le", raw],
        capture_output=True,
    )
    peaks = []
    if os.path.isfile(raw):
        data = open(raw, "rb").read()
        n = len(data) // 2
        if n:
            samples = struct.unpack("<" + "h" * n, data[: n * 2])
            step = max(1, n // buckets)
            for i in range(buckets):
                chunk = samples[i * step:(i + 1) * step] or (0,)
                peak = max(abs(x) for x in chunk) / 32768.0
                peaks.append(round(peak, 4))
        os.remove(raw)
    payload = {"buckets": buckets, "peaks": peaks}
    _write_json(out, payload)
    return payload


def detect_face_center(d):
    """Return normalized face center (x, y) using OpenCV if a face is found, else frame center."""
    src = preview_video(d)
    frame = os.path.join(media_dir(d), "face.jpg")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", "1", "-i", src, "-frames:v", "1", frame],
        capture_output=True,
    )
    try:
        from . import vertical
        img = None
        try:
            import cv2
            img = cv2.imread(frame)
        except Exception:
            img = None
        if img is None:
            return {"x": 0.5, "y": 0.38, "found": False}
        h, w = img.shape[:2]
        faces = vertical.detect_faces_bgr(img)
        if faces:
            face = vertical.choose_face(faces, w, h) or faces[0]
            cx = face.get("cx") or (face.get("x", 0) + face.get("w", 0) / 2)
            cy = face.get("cy") or (face.get("y", 0) + face.get("h", 0) / 2)
            return {"x": float(cx) / w, "y": float(cy) / h, "found": True}
        # Fallback: skin-tone centroid in the upper 70% of the frame.
        b, g, r = img[:, :, 0].astype("int16"), img[:, :, 1].astype("int16"), img[:, :, 2].astype("int16")
        skin = (r > 95) & (g > 40) & (b > 20) & (r > g) & (r > b) & ((r - g) > 15)
        skin[int(h * 0.7):, :] = False
        ys, xs = skin.nonzero()
        if len(xs) > 80:
            return {"x": float(xs.mean()) / w, "y": float(ys.mean()) / h, "found": True}
    except Exception:
        pass
    return {"x": 0.5, "y": 0.38, "found": False}


def srt_timestamp(t):
    t = max(0.0, float(t))
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    ms = int(round((t - math.floor(t)) * 1000))
    if ms == 1000:
        s += 1
        ms = 0
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def groups_for_export(state, version=None):
    version = version or state.get("script") or "romanized"
    groups = copy.deepcopy((state.get("captions") or {}).get(version) or [])
    return [g for g in groups if g.get("visible", True) and strip_stops(g.get("text") or "").strip()]


def to_srt(groups):
    lines = []
    n = 1
    for g in groups:
        if g.get("visible") is False:
            continue
        text = strip_stops(g.get("text") or "").strip()
        if not text:
            continue
        lines.append(str(n))
        lines.append("%s --> %s" % (srt_timestamp(g["start"]), srt_timestamp(g["end"])))
        lines.append(text)
        lines.append("")
        n += 1
    return "\n".join(lines)


def _ass_color(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return "&H00%s%s%s" % (b.upper(), g.upper(), r.upper())


def to_ass(groups, style, width, height):
    spoken = _ass_color(style.get("spoken_color") or "#FCBE11")
    supporting = _ass_color(style.get("supporting_color") or "#A6A6A6")
    size = int(style.get("size_px") or 25)
    # scale 25px on a ~330px-wide preview to export height
    export_size = max(28, int(round(size * (height / 585.0))))
    spacing = float(style.get("spacing_em") or -0.03)
    pos = style.get("position") or "bottom-center"
    align = {"bottom-center": 2, "bottom-left": 1, "bottom-right": 3,
             "middle-center": 5, "middle-left": 4, "middle-right": 6,
             "top-center": 8, "top-left": 7, "top-right": 9}.get(pos, 2)
    margin_v = int(height * (0.28 if "bottom" in pos else 0.08))
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: %d
PlayResY: %d
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Inter,%d,%s,%s,&H8C1C1A17,&H00000000,0,0,0,0,100,100,%.2f,0,1,1.2,0,%d,40,40,%d,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % (width, height, export_size, spoken, supporting, spacing * export_size, align, margin_v)

    def ts(t):
        t = max(0.0, float(t))
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t % 60
        return "%d:%02d:%05.2f" % (h, m, s)

    events = []
    preset = style.get("preset") or "karaoke"
    for g in groups:
        words = g.get("words") or (g.get("text") or "").split()
        starts = list(g.get("word_starts") or [])
        if preset == "plain":
            text = "{\\c%s}%s" % (supporting, strip_stops(g.get("text") or ""))
        elif preset == "word":
            # highlight only the active word by emitting one event per word
            for i, w in enumerate(words):
                ws = starts[i] if i < len(starts) else g["start"]
                we = starts[i + 1] if i + 1 < len(starts) else g["end"]
                chunk = []
                for j, ww in enumerate(words):
                    if j == i:
                        chunk.append("{\\c%s\\i1}%s{\\i0}" % (spoken, ww))
                    else:
                        chunk.append("{\\c%s}%s" % (supporting, ww))
                events.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (ts(ws), ts(we), " ".join(chunk)))
            continue
        else:
            parts = []
            for i, w in enumerate(words):
                ws = starts[i] if i < len(starts) else g["start"]
                we = starts[i + 1] if i + 1 < len(starts) else g["end"]
                dur_cs = max(1, int(round((we - ws) * 100)))
                italic = "\\i1" if w.lower().strip(",?!") in EMPH or True else ""
                # karaoke: unspoken secondary, spoken primary; emphasize with italic
                parts.append("{\\k%d\\c%s\\2c%s\\i1}%s{\\i0}" % (dur_cs, spoken, supporting, w))
            text = "".join(parts) if parts else strip_stops(g.get("text") or "")
        events.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (ts(g["start"]), ts(g["end"]), text))
    return header + "\n".join(events) + "\n"


def crop_filter(probe, fmt, face=None):
    w, h = probe.get("width") or 1280, probe.get("height") or 720
    aspect = fmt.get("aspect") or "9:16"
    tw, th = ASPECT_SIZE.get(aspect, (1080, 1920))
    zoom = max(50, min(200, int(fmt.get("zoom") or 100))) / 100.0
    pan = int(fmt.get("pan_x") or 0)
    target_ratio = tw / th
    src_ratio = w / max(1, h)
    if src_ratio > target_ratio:
        crop_h = h / zoom
        crop_w = crop_h * target_ratio
    else:
        crop_w = w / zoom
        crop_h = crop_w / target_ratio
    crop_w = min(w, crop_w)
    crop_h = min(h, crop_h)
    cx = w / 2.0
    cy = h / 2.0
    if fmt.get("keep_face_centered") and face and face.get("found"):
        cx = face["x"] * w
        cy = face["y"] * h
    cx += pan
    x = int(round(cx - crop_w / 2.0))
    y = int(round(cy - crop_h / 2.0))
    x = max(0, min(w - int(crop_w), x))
    y = max(0, min(h - int(crop_h), y))
    return "crop=%d:%d:%d:%d,scale=%d:%d" % (int(crop_w), int(crop_h), x, y, tw, th), tw, th


def export_video(job, options=None, tenant="local"):
    options = options or {}
    d = pipeline.job_dir(job, tenant)
    state = load_state(job, tenant)
    version = options.get("script") or state.get("script") or "romanized"
    mode = options.get("captions") or "burned"
    src = preview_video(d)
    if not os.path.isfile(src):
        raise pipeline.ChitramError("preview video not found")
    probe = probe_video(src)
    fmt = state.get("format") or DEFAULT_FORMAT
    face = detect_face_center(d) if fmt.get("keep_face_centered") else None
    vf, tw, th = crop_filter(probe, fmt, face)
    groups = groups_for_export(state, version)
    out_dir = os.path.join(d, "exports")
    os.makedirs(out_dir, exist_ok=True)
    base = state.get("name") or pipeline.load_state(d)["job_id"]
    srt_path = os.path.join(out_dir, "%s_%s.srt" % (base, version))
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write(to_srt(groups))
    if mode == "srt":
        return {"kind": "srt", "path": srt_path, "filename": os.path.basename(srt_path),
                "script": version, "groups": len(groups)}
    ass_path = os.path.join(out_dir, "%s_%s.ass" % (base, version))
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(to_ass(groups, state.get("style") or DEFAULT_STYLE, tw, th))
    mp4 = os.path.join(out_dir, "%s_%s_%s.mp4" % (base, version, (fmt.get("aspect") or "9:16").replace(":", "x")))
    fonts = os.path.join(config.REPO_ROOT, "web", "fonts")
    # escape ass path for filter
    ass_esc = ass_path.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    fonts_esc = fonts.replace("\\", "/").replace(":", "\\:")
    vf_full = "%s,ass='%s':fontsdir='%s'" % (vf, ass_esc, fonts_esc)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", src, "-vf", vf_full,
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", mp4]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise pipeline.ChitramError("export failed\n" + res.stderr[-2000:])
    audio = pipeline.probe_audio(mp4)
    return {"kind": "mp4", "path": mp4, "filename": os.path.basename(mp4),
            "srt": srt_path, "width": tw, "height": th, "script": version,
            "aspect": fmt.get("aspect"), "audio": audio}


def split_at(job, t, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    clips = list(state.get("clips") or [])
    t = float(t)
    new_clips = []
    split = False
    for c in clips:
        if (not split) and c["start"] + 0.05 < t < c["end"] - 0.05:
            new_clips.append({"id": c["id"] + "a", "start": c["start"], "end": t})
            new_clips.append({"id": c["id"] + "b", "start": t, "end": c["end"]})
            split = True
        else:
            new_clips.append(c)
    if not split:
        raise pipeline.ChitramError("playhead is not inside a clip")
    state["clips"] = new_clips
    splits = list(state.get("splits") or [])
    splits.append(t)
    state["splits"] = splits
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


def delete_selected(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    # hide selected caption if one is selected via playhead
    t = float(state.get("playhead") or 0)
    version = state.get("script") or "romanized"
    caps = (state.get("captions") or {}).get(version) or []
    changed = False
    for g in caps:
        if g["start"] <= t <= g["end"]:
            g["visible"] = False
            changed = True
            break
    if not changed:
        clips = state.get("clips") or []
        if len(clips) > 1:
            state["clips"] = [c for c in clips if not (c["start"] <= t <= c["end"])] or clips
            changed = True
    if not changed:
        raise pipeline.ChitramError("nothing selected to delete")
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


def restore_cut(job, cut_id, tenant="local"):
    """Restore a removed range by dropping it from decisions and re-applying the cut when possible."""
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    hidden = set(state.get("hidden_cuts") or [])
    hidden.discard(int(cut_id))
    # mark restored
    restored = set(state.get("restored_cuts") or [])
    restored.add(int(cut_id))
    state["restored_cuts"] = sorted(restored)
    cuts = cuts_for_job(d, state)
    target = next((c for c in cuts["cuts"] if c["id"] == int(cut_id)), None)
    if target and os.path.isfile(os.path.join(d, "cut_list.json")):
        try:
            timeline.edit_timeline(job, ops=[{
                "op": "restore",
                "source_start": target["source_start"],
                "source_end": target["source_end"],
            }], tenant=tenant, recut=True, rebuild_captions=True)
            state["captions"] = {v: load_groups(d, v) for v in VERSIONS}
            probe = probe_video(preview_video(d))
            state["clips"] = [{"id": "c0", "start": 0.0, "end": probe.get("duration") or 0}]
        except Exception as e:
            state["rebuild_error"] = str(e)
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


def keep_cut(job, cut_id, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    restored = set(state.get("restored_cuts") or [])
    restored.discard(int(cut_id))
    state["restored_cuts"] = sorted(restored)
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


def _rebuild_cut(d, state):
    """Re-run apply_cut + build_captions with current decisions and pacing, if transcripts exist."""
    job = pipeline.load_state(d)["job_id"]
    pacing = state.get("pacing") or DEFAULT_PACING
    if not os.path.isfile(os.path.join(d, "captions", "romanized", "transcript_romanized_corrected.json")):
        return
    if not os.path.isfile(os.path.join(d, "gemini", "interactions", "transcribe-1", "transcript_gemini-transcribe-1.json")):
        # fixture-seeded jobs may still have transcripts copied in
        pass
    try:
        max_pause = float(pacing.get("max_pause") or 0.5)
        pad_after = round(max_pause * 0.8, 3)
        pad_before = round(max_pause * 0.2, 3)
        # temporarily wrap apply by calling cut script through pipeline internals
        r, dv = pipeline._caption_inputs(d)
        dec = os.path.join(d, "decisions.json")
        if not pacing.get("remove_retakes", True) and os.path.isfile(dec):
            data = _read_json(dec)
            data["_saved_remove_retakes"] = data.get("remove_retakes")
            data["remove_retakes"] = []
            _write_json(dec, data)
        cmd = pipeline._cut_cmd(d, pipeline._transcript(d), r, dv, dec if os.path.isfile(dec) else None, True)
        cmd += ["--pause-threshold", str(pacing.get("pause_threshold") or 1.5),
                "--pad-after", str(pad_after), "--pad-before", str(pad_before)]
        pipeline._check(pipeline._run(cmd, timeout=3600), "apply cut")
        if os.path.isfile(pipeline.cut_output(d)):
            pipeline.build_captions(job)
            state["captions"] = {v: load_groups(d, v) for v in VERSIONS}
            probe = probe_video(pipeline.cut_output(d))
            state["clips"] = [{"id": "c0", "start": 0.0, "end": probe.get("duration") or 0}]
    except Exception as e:
        state["rebuild_error"] = str(e)


def apply_pacing(job, pacing, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    state["pacing"] = dict(DEFAULT_PACING, **(pacing or {}))
    _rebuild_cut(d, state)
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


def add_caption(job, text, start, end, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    version = state.get("script") or "romanized"
    caps = list((state.get("captions") or {}).get(version) or [])
    text = strip_stops(text or "new caption")
    words = text.split()
    item = {
        "id": "n%d" % int(time.time() * 1000),
        "group": len(caps),
        "start": float(start),
        "end": float(end),
        "text": text,
        "words": words,
        "word_starts": [float(start)] * len(words),
        "visible": True,
        "token_indices": [],
    }
    caps.append(item)
    caps.sort(key=lambda g: g["start"])
    state.setdefault("captions", {})[version] = caps
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


def editor_payload(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    state = load_state(job, tenant)
    video = preview_video(d)
    probe = probe_video(video)
    ensure_thumb(d)
    thumbs = ensure_thumbs(d)
    wave = ensure_waveform(d)
    cuts = cuts_for_job(d, state)
    face = detect_face_center(d)
    return {
        "project": project_card(job, tenant),
        "state": state,
        "probe": probe,
        "cuts": cuts,
        "thumbs": thumbs,
        "waveform": wave,
        "face": face,
        "media": {
            "preview": "/api/projects/%s/media/preview" % job,
            "thumb": "/api/projects/%s/media/thumb" % job,
        },
        "defaults": {"style": DEFAULT_STYLE, "format": DEFAULT_FORMAT, "pacing": DEFAULT_PACING},
        "status": job_progress(d),
    }


def _set_processing(d, stage, error=None):
    st = pipeline.load_state(d)
    st["processing"] = stage
    if error:
        st["error"] = error
    elif "error" in st and stage != "error":
        st.pop("error", None)
    pipeline.save_state(d, st)


def auto_decisions(d):
    cands = (_read_json(os.path.join(d, "retake_candidates.json"), {}) or {}).get("candidates") or []
    remove, kept, flags = [], [], []
    for c in cands:
        sim = ((c.get("best_match") or {}).get("similarity") or 0)
        a = c.get("first_span_words") or [0, 0]
        b = c.get("second_span_words") or [0, 0]
        # keep last clean take: drop the earlier span, including a filler immediately before it
        if sim >= 0.95 and a and b and a[1] < b[0]:
            start = a[0]
            end = a[1]
            between = c.get("between_words") or []
            if between:
                end = max(end, max(between))
            remove.append({"words": [start, end], "label": "retake" if start else "false_start",
                           "reason": "auto: repeated '%s' / '%s', last take kept" % (
                               (c.get("best_match") or {}).get("a_text"),
                               (c.get("best_match") or {}).get("b_text"))})
        else:
            kept.append({"candidate": c.get("id"), "words": [a[0], b[-1] if b else a[-1]],
                         "label": "intentional_repeat",
                         "reason": "auto: similarity %.2f kept for review" % sim})
            flags.append({"candidate": c.get("id"), "note": "kept repeat, review if this was a retake"})
    return {"remove_retakes": remove, "kept_repeats": kept, "protected_pauses": [], "flags": flags}


def process_job(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    with PROCESS_LOCK:
        lock = PROCESS_LOCKS.setdefault(d, threading.Lock())
    if not lock.acquire(blocking=False):
        return job_progress(d)
    try:
        _set_processing(d, "transcribe")
        pipeline.transcribe(job, tenant)
        _set_processing(d, "normalize")
        pipeline.normalize(job, tenant)
        _set_processing(d, "analyze_cut")
        pipeline.analyze_cut(job, tenant)
        pipeline.set_cut_decisions(job, auto_decisions(d), tenant)
        _set_processing(d, "apply_cut")
        pipeline.apply_cut(job, tenant)
        _set_processing(d, "build_captions")
        pipeline.build_captions(job, tenant)
        _set_processing(d, "ready")
        st = pipeline.load_state(d)
        st["processing"] = None
        pipeline.save_state(d, st)
        # refresh editor captions
        state = default_state(d)
        save_state(d, state, push=False)
        ensure_thumb(d)
        ensure_thumbs(d)
        ensure_waveform(d)
        return job_progress(d)
    except Exception as e:
        _set_processing(d, "error", str(e))
        raise
    finally:
        lock.release()


def start_process(job, tenant="local"):
    def run():
        try:
            process_job(job, tenant)
        except Exception:
            pass
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return {"started": True, "job": job}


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


def create_from_upload(filename, data, tenant="local", job_id=None):
    ext = os.path.splitext(filename)[1].lower()
    if ext not in (".mp4", ".mov"):
        raise pipeline.ChitramError("only MP4 or MOV videos are supported")
    uploads = os.path.join(config.jobs_root(), "_uploads")
    os.makedirs(uploads, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", os.path.basename(filename))
    path = os.path.join(uploads, "%d-%s" % (int(time.time() * 1000), safe))
    with open(path, "wb") as f:
        f.write(data)
    info = pipeline.create_job(path, job_id, tenant)
    d = info["job_dir"]
    state = default_state(d)
    save_state(d, state, push=False)
    ensure_thumb(d)
    card = project_card(info["job_id"], tenant)
    start_process(info["job_id"], tenant)
    return card
