"""Preview media, thumbnails, waveform, and face centre."""
import contextlib
import json
import os
import tempfile
import threading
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
    # A private temp file per call: the worker warms the waveform just as the job
    # becomes ready, and the first editor load can build it at the same moment.
    # A shared wave.s16 let one call delete the file the other was about to read
    # or remove, which failed the first editor load with a 500.
    fd, raw = tempfile.mkstemp(prefix=".wave.", suffix=".s16", dir=media_dir(d))
    os.close(fd)
    peaks = []
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", src, "-ac", "1", "-ar", "8000",
             "-f", "s16le", raw],
            capture_output=True,
        )
        if os.path.isfile(raw):
            with open(raw, "rb") as f:
                data = f.read()
            n = len(data) // 2
            if n:
                samples = struct.unpack("<" + "h" * n, data[: n * 2])
                step = max(1, n // buckets)
                for i in range(buckets):
                    chunk = samples[i * step:(i + 1) * step] or (0,)
                    peak = max(abs(x) for x in chunk) / 32768.0
                    peaks.append(round(peak, 4))
    finally:
        with contextlib.suppress(OSError):
            os.remove(raw)
    payload = {"buckets": buckets, "peaks": peaks}
    _write_json(out, payload)
    return payload


def detect_face_center(d, compute=True):
    """Locked face centre for the vertical crop.

    Uses the approved locked-crop tracker (src/chitram/vertical.py): faces are
    sampled across the whole clip with OpenCV Haar cascades and one horizontal
    position, the median of the trusted face positions, is used for the whole
    clip. The result is cached per preview file (path + mtime + size).
    Falls back to the frame centre when no face is found or Haar is unavailable
    (for example OpenCV 5, which has no CascadeClassifier).
    """
    from chitram import vertical
    src = preview_video(d)
    if not src or not os.path.isfile(src):
        return {"x": 0.5, "y": 0.5, "found": False, "locked": True}
    cache = os.path.join(media_dir(d), "locked_face.json")
    stt = os.stat(src)
    key = "%s:%d:%d" % (os.path.abspath(src), int(stt.st_mtime), stt.st_size)
    cached = _read_json(cache, None)
    if isinstance(cached, dict) and cached.get("key") == key:
        return cached["face"]
    face = {"x": 0.5, "y": 0.5, "found": False, "locked": True}
    if not compute:
        # Do not scan the video on this request (for example a failed or still
        # processing job, whose preview is the full uncut source). Not cached,
        # so the real result is computed once the job is ready.
        return dict(face, pending=True)
    try:
        track = vertical.track_faces(src)
        w = float(track.get("width") or 1)
        h = float(track.get("height") or 1)
        found = int(track.get("faces_found") or 0) > 0 and not track.get("fallback")
        cys = []
        for smp in track.get("samples") or []:
            f = smp.get("face")
            if f:
                cys.append(float(f.get("cy") if f.get("cy") is not None else f.get("y", 0) + f.get("h", 0) / 2))
        cx = float(track.get("median_face_cx") if track.get("median_face_cx") is not None else w / 2)
        cy = vertical._median(cys) if cys else h / 2
        face = {
            "x": round(cx / w, 5),
            "y": round(cy / h, 5),
            "found": bool(found),
            "locked": True,
            "median_face_cx": track.get("median_face_cx"),
            "crop_x": track.get("crop_x"),
            "faces_found": track.get("faces_found"),
            "samples": len(track.get("samples") or []),
            "detector": track.get("detector"),
            "fallback": track.get("fallback"),
            "fallback_reason": track.get("fallback_reason"),
        }
    except Exception as e:
        face["fallback"] = "centered"
        face["fallback_reason"] = "face tracking failed: %s" % type(e).__name__
    _write_json(cache, {"key": key, "face": face})
    return face


_face_jobs = set()
_face_jobs_guard = threading.Lock()


def warm_face_center_in_background(d):
    """Compute and cache the locked face centre off the request path."""
    key = os.path.abspath(d)
    with _face_jobs_guard:
        if key in _face_jobs:
            return
        _face_jobs.add(key)

    def run():
        try:
            detect_face_center(d)
        except Exception:
            pass
        finally:
            with _face_jobs_guard:
                _face_jobs.discard(key)

    threading.Thread(target=run, name="face-warm", daemon=True).start()
