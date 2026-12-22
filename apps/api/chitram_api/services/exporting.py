"""Aspect crop and burned-in or SRT export."""
import os
import subprocess

from chitram import config, pipeline

from .captions import groups_for_export, to_ass, to_srt
from .defaults import ASPECT_SIZE, DEFAULT_FORMAT, DEFAULT_STYLE
from .media import detect_face_center, preview_video, probe_video
from .state import load_state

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


