"""Aspect crop and burned-in or SRT export."""
import os
import re
import shutil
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
    result = _export_video(job, options, tenant)
    # External audio is mixed in only when the user added some and it is not muted.
    # Without it the exported file is exactly what _export_video produced.
    if result.get("kind") == "mp4":
        from . import external_audio
        d = pipeline.job_dir(job, tenant)
        if external_audio.mix_external_audio(d, load_state(job, tenant), result.get("path")):
            result["external_audio"] = True
            result["audio"] = pipeline.probe_audio(result["path"])
    return result


def _export_video(job, options=None, tenant="local"):
    options = options or {}
    d = pipeline.job_dir(job, tenant)
    state = load_state(job, tenant)
    version = options.get("script") or state.get("script") or "romanized"
    mode = options.get("captions") or "burned"
    src = preview_video(d)
    if not os.path.isfile(src):
        raise pipeline.ChitramError("preview video not found")
    # Captions moved or trimmed on the timeline: carry those times into the
    # caption project before rendering. Does nothing when no timing was edited.
    from . import external_audio
    for v in ("romanized", "devanagari"):
        external_audio.sync_caption_timing(d, state, v)
    probe = probe_video(src)
    fmt = state.get("format") or DEFAULT_FORMAT
    # The face centre only matters for a 9:16 or 4:5 crop. A 16:9 export and an
    # SRT export do not scan for the face.
    fmt_aspect_now = fmt.get("aspect") or "9:16"
    need_face = bool(fmt.get("keep_face_centered")) and mode != "srt" and fmt_aspect_now in ("9:16", "4:5")
    face = detect_face_center(d) if need_face else None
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
    fmt_aspect = fmt.get("aspect") or "9:16"
    untouched = (int(fmt.get("zoom") or 100) == 100 and int(fmt.get("pan_x") or 0) == 0)
    if _same_aspect(probe, fmt_aspect) and untouched and (state.get("style") or {}).get("preset", "karaoke") == "karaoke":
        rendered = _render_with_pipeline(job, d, state, version, tenant)
        if rendered:
            mp4 = os.path.join(out_dir, "%s_%s_%s.mp4" % (base, version, fmt_aspect.replace(":", "x")))
            shutil.copy2(rendered, mp4)
            rp = probe_video(mp4)
            return {"kind": "mp4", "path": mp4, "filename": os.path.basename(mp4),
                    "srt": srt_path, "width": rp.get("width"), "height": rp.get("height"), "script": version,
                    "aspect": fmt_aspect, "audio": pipeline.probe_audio(mp4), "renderer": "hyperframes",
                    "duration": rp.get("duration")}
    # Cropped output (9:16 / 4:5 from a landscape source, or zoom/pan): crop the
    # picture with ffmpeg, then burn the captions with the approved HyperFrames
    # caption project laid out on the output frame, so the look matches the
    # approved videos instead of the ffmpeg ASS subtitles.
    if (state.get("style") or {}).get("preset", "karaoke") == "karaoke":
        rendered = _render_cropped_with_pipeline(job, d, state, version, tenant, src, vf, tw, th, fmt)
        if rendered:
            mp4 = os.path.join(out_dir, "%s_%s_%s.mp4" % (base, version, fmt_aspect.replace(":", "x")))
            shutil.copy2(rendered, mp4)
            rp = probe_video(mp4)
            return {"kind": "mp4", "path": mp4, "filename": os.path.basename(mp4),
                    "srt": srt_path, "width": rp.get("width"), "height": rp.get("height"), "script": version,
                    "aspect": fmt_aspect, "audio": pipeline.probe_audio(mp4), "renderer": "hyperframes-crop",
                    "duration": rp.get("duration")}
    ass_path = os.path.join(out_dir, "%s_%s.ass" % (base, version))
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(to_ass(groups, state.get("style") or DEFAULT_STYLE, tw, th, version))
    mp4 = os.path.join(out_dir, "%s_%s_%s.mp4" % (base, version, (fmt.get("aspect") or "9:16").replace(":", "x")))
    fonts = os.path.join(config.REPO_ROOT, "apps", "web", "public", "fonts")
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




def _same_aspect(probe, aspect):
    w, h = probe.get("width") or 0, probe.get("height") or 0
    if not w or not h:
        return False
    want = {"9:16": 9 / 16, "4:5": 4 / 5, "16:9": 16 / 9}.get(aspect or "")
    return bool(want) and abs((w / h) / want - 1) < 0.03


def _render_with_pipeline(job, d, state, version, tenant):
    """Burn captions with the approved HyperFrames caption project (same renderer and
    version, 0.10.46, that produced the approved videos). Returns the rendered path."""
    from chitram import captions_edit
    proj = os.path.join(d, "captions-" + version)
    if not os.path.isfile(os.path.join(proj, "index.html")):
        return None
    # make sure the caption project reflects stored edits/styles, then render it
    # Only re-style the approved caption project when something was actually changed;
    # rewriting it with default settings would move the approved caption position.
    from chitram import style as stylemod
    changed = os.path.isfile(captions_edit.edits_path(d)) or (
        os.path.isfile(stylemod.style_path(d)) and not stylemod.is_default_style(stylemod.load_style(d)))
    if changed:
        captions_edit.apply_caption_overrides(d)
    pipeline.render_captions(job, tenant, versions=[version])
    base = os.path.splitext(os.path.basename(pipeline.load_state(d)["source"]))[0]
    out = os.path.join(d, "renders", "%s_captions_%s.mp4" % (base, version))
    return out if os.path.isfile(out) else None


def _reframe_caption_html(html, tw, th, fmt, style):
    """Lay the approved caption composition out on a tw x th frame.

    Keeps the approved caption markup, fonts, colours and karaoke timeline.
    Only the frame size changes; the caption band keeps the approved relative
    position (centre of the band at 600/720 of the height, lower centre over
    the chest) unless the caption was dragged somewhere else in the editor.
    """
    import re
    m = re.search(r'data-width="(\d+)" data-height="(\d+)"', html)
    if not m:
        return None
    ow, oh = int(m.group(1)), int(m.group(2))
    html = html.replace('content="width=%d, height=%d"' % (ow, oh), 'content="width=%d, height=%d"' % (tw, th))
    html = html.replace('data-width="%d" data-height="%d"' % (ow, oh), 'data-width="%d" data-height="%d"' % (tw, th))
    html = re.sub(r"width: %dpx; height: %dpx" % (ow, oh), "width: %dpx; height: %dpx" % (tw, th), html)
    html = html.replace('data-resolution="%s"' % ("portrait" if oh > ow else "landscape"),
                        'data-resolution="%s"' % ("portrait" if th > tw else "landscape"))
    # caption band: approved .grp is top 540px, height 120px on a 720px-high frame
    band_h = 120.0 * th / 720.0
    tops = [int(round(float(x) * th / oh)) for x in re.findall(r"\.grp \{[^}]*?top: (\d+(?:\.\d+)?)px", html)]
    base_top = tops[0] if tops else int(round(540.0 * th / 720.0))
    html = re.sub(r"(\.grp \{[^}]*?top: )(\d+(?:\.\d+)?)px",
                  lambda mm: "%s%dpx" % (mm.group(1), int(round(float(mm.group(2)) * th / oh))), html)
    html = re.sub(r"(\.grp \{[^}]*?height: )(\d+(?:\.\d+)?)px",
                  lambda mm: "%s%dpx" % (mm.group(1), int(round(band_h))), html)
    html = re.sub(r"(\.caption-pill \{[^}]*?max-width: )\d+px",
                  lambda mm: "%s%dpx" % (mm.group(1), int(tw * 0.9)), html)

    def fix_inline(mm):
        css = mm.group(0)
        tm = re.search(r"top:\s*([\d.]+)px", css)
        if not tm:
            return css
        top = float(tm.group(1))
        if "translate(-50%" in css:
            # dragged: top is the caption centre as a fraction of the frame height
            new_top = top * th / oh
        else:
            new_top = top * th / oh
        css = css.replace(tm.group(0), "top:%dpx" % int(round(new_top)))
        # dragged: left is the caption centre in the 1280-wide source frame
        lm = re.search(r"left:\s*([\d.]+)px", css)
        if lm and "translate(-50%" in css:
            css = css.replace(lm.group(0), "left:%.1fpx" % (float(lm.group(1)) * tw / ow), 1)
        return css

    html = re.sub(r'class="clip grp caption-group"[^>]*style="[^"]*"', fix_inline, html)
    return html


def _render_cropped_with_pipeline(job, d, state, version, tenant, src, vf, tw, th, fmt):
    from chitram import captions_edit, style as stylemod
    proj = os.path.join(d, "captions-" + version)
    if not os.path.isfile(os.path.join(proj, "index.html")):
        return None
    changed = os.path.isfile(captions_edit.edits_path(d)) or (
        os.path.isfile(stylemod.style_path(d)) and not stylemod.is_default_style(stylemod.load_style(d)))
    if changed:
        captions_edit.apply_caption_overrides(d)
    work = os.path.join(d, "exports", "_hf_crop_%s_%s" % (version, (fmt.get("aspect") or "9:16").replace(":", "x")))
    if os.path.isdir(work):
        shutil.rmtree(work)
    shutil.copytree(proj, work)
    media = os.path.join(work, "assets", "media", "source.mp4")
    os.makedirs(os.path.dirname(media), exist_ok=True)
    res = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vf", vf,
                          "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "14", "-preset", "medium",
                          "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", media],
                         capture_output=True, text=True)
    if res.returncode != 0:
        raise pipeline.ChitramError("crop failed\n" + res.stderr[-2000:])
    html_path = os.path.join(work, "index.html")
    html = open(html_path, encoding="utf-8").read()
    new_html = _reframe_caption_html(html, tw, th, fmt, state.get("style") or {})
    if not new_html:
        return None
    open(html_path, "w", encoding="utf-8").write(new_html)
    out = os.path.join(work, "render.mp4")
    res = subprocess.run(config.hyperframes_cmd() + ["render", ".", "-o", out, "-f", "30"],
                         cwd=work, capture_output=True, text=True, timeout=3600)
    open(os.path.join(work, "render.log"), "w").write(res.stdout + "\n" + res.stderr)
    if res.returncode != 0 or not os.path.isfile(out):
        return None
    return out
