"""Preview media, thumbnails, waveform, and face centre."""
import json
import os
import struct
import subprocess

from chitram import pipeline

from .jsonio import _read_json, _write_json, media_dir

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


