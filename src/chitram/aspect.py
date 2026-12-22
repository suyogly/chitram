"""Aspect-ratio detection and the vertical-crop decision.

Vertical stays vertical. Landscape stays landscape unless the user asks to make
it vertical. A landscape file asked to become vertical is cropped to 9:16.
"""
import json
import os
import subprocess

class AspectError(Exception):
    pass


def _ffprobe(path):
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
        capture_output=True, text=True,
    )
    if p.returncode != 0:
        raise AspectError("ffprobe failed for %s: %s" % (path, p.stderr[-500:]))
    return json.loads(p.stdout or "{}")


def _rotation(stream):
    tags = stream.get("tags") or {}
    if "rotate" in tags:
        try:
            return int(float(tags["rotate"]))
        except (TypeError, ValueError):
            pass
    for sd in stream.get("side_data_list") or []:
        if "rotation" in sd:
            try:
                return int(float(sd["rotation"]))
            except (TypeError, ValueError):
                pass
    return 0


def probe_video(path):
    """Return display width, height, fps, duration and orientation for a video file."""
    if not os.path.isfile(path):
        raise AspectError("video not found: " + path)
    info = _ffprobe(path)
    video = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if video is None:
        raise AspectError("no video stream: " + path)
    width = int(video["width"])
    height = int(video["height"])
    rotation = _rotation(video)
    if abs(rotation) % 180 == 90:
        width, height = height, width
    fps = None
    rate = video.get("r_frame_rate") or video.get("avg_frame_rate") or "0/1"
    try:
        num, den = rate.split("/")
        fps = float(num) / float(den) if float(den) else None
    except (ValueError, ZeroDivisionError):
        fps = None
    duration = None
    if video.get("duration"):
        duration = float(video["duration"])
    elif info.get("format", {}).get("duration"):
        duration = float(info["format"]["duration"])
    orientation = classify_orientation(width, height)
    ratio = (width / height) if height else None
    return {
        "path": os.path.abspath(path),
        "width": width,
        "height": height,
        "coded_width": int(video["width"]),
        "coded_height": int(video["height"]),
        "rotation": rotation,
        "fps": fps,
        "duration": duration,
        "ratio": round(ratio, 6) if ratio else None,
        "orientation": orientation,
        "has_audio": any(s.get("codec_type") == "audio" for s in info.get("streams", [])),
    }


def classify_orientation(width, height, square_tol=0.05):
    if not width or not height:
        return "unknown"
    r = width / float(height)
    if abs(r - 1.0) <= square_tol:
        return "square"
    return "landscape" if width > height else "vertical"


def decide_output(probe, make_vertical=False):
    """Decide whether to keep the source orientation or crop to 9:16.

    Vertical stays vertical. Landscape stays landscape unless `make_vertical`.
    Square is treated like landscape: keep unless asked to make vertical.
    """
    orientation = probe["orientation"]
    if orientation == "vertical":
        return {
            "action": "keep",
            "make_vertical": False,
            "reason": "source is already vertical; vertical stays vertical",
            "output_orientation": "vertical",
            "target_ratio": "source",
        }
    if not make_vertical:
        return {
            "action": "keep",
            "make_vertical": False,
            "reason": "landscape stays landscape unless the user asks to make it vertical"
            if orientation == "landscape"
            else "source orientation is kept unless the user asks to make it vertical",
            "output_orientation": orientation,
            "target_ratio": "source",
        }
    return {
        "action": "crop_9_16",
        "make_vertical": True,
        "reason": "user asked to make a landscape (or square) file vertical; crop to 9:16",
        "output_orientation": "vertical",
        "target_ratio": "9:16",
    }


def even(n):
    n = int(round(n))
    return n if n % 2 == 0 else n - 1


def crop_window_size(width, height):
    """Largest 9:16 window that fits inside a landscape (or square) frame."""
    target = 9 / 16
    if width / float(height) > target:
        crop_h = even(height)
        crop_w = even(crop_h * target)
        if crop_w > width:
            crop_w = even(width)
            crop_h = even(crop_w / target)
    else:
        crop_w = even(width)
        crop_h = even(crop_w / target)
        if crop_h > height:
            crop_h = even(height)
            crop_w = even(crop_h * target)
    crop_w = max(2, min(crop_w, even(width)))
    crop_h = max(2, min(crop_h, even(height)))
    return crop_w, crop_h


def output_size_9_16(crop_w, crop_h):
    """Scale the crop to a standard vertical size with even dimensions."""
    # Prefer 1080x1920 when the crop is large enough, otherwise 720x1280.
    if crop_h >= 1080 or crop_w >= 1080:
        return 1080, 1920
    return 720, 1280
