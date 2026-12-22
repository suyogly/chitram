"""Face-tracked 9:16 crop for landscape (or square) talking-head video.

The face is kept near the horizontal centre of the crop. If no face is found,
the crop is centred and that fallback is recorded.
"""
import json
import os
import subprocess

from . import aspect

SAMPLE_EVERY_S = 0.20
SMOOTH = 0.35  # exponential smoothing of the tracked centre


def _cv2():
    try:
        import cv2  # noqa: F401
        return cv2
    except Exception:
        return None


def detect_faces_bgr(frame, cascade=None):
    """Return list of {x, y, w, h, cx, cy} in pixel coordinates."""
    cv2 = _cv2()
    if cv2 is None:
        return []
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    if cascade is None:
        path = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
        cascade = cv2.CascadeClassifier(path)
    faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(40, 40))
    out = []
    for (x, y, w, h) in faces:
        out.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h),
                    "cx": float(x) + w / 2.0, "cy": float(y) + h / 2.0})
    return out


def largest_face(faces):
    if not faces:
        return None
    return max(faces, key=lambda f: f["w"] * f["h"])


def track_faces(path, detector=None, sample_every_s=SAMPLE_EVERY_S):
    """Sample frames and return per-sample detections plus a smoothed centre path.

    `detector(frame_bgr) -> list of face dicts` can be injected by tests.
    """
    probe = aspect.probe_video(path)
    width, height = probe["width"], probe["height"]
    duration = probe["duration"] or 0.0
    fps = probe["fps"] or 30.0
    samples = []
    detector_name = "injected" if detector is not None else "opencv_haar"
    cv2 = None if detector is not None else _cv2()
    if detector is None and cv2 is None:
        return {
            "detector": "unavailable",
            "faces_found": 0,
            "samples": [],
            "path": [],
            "width": width,
            "height": height,
            "fallback": "centered",
            "fallback_reason": "OpenCV is not installed, so faces cannot be detected",
        }

    cap = None
    if detector is None:
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            raise aspect.AspectError("could not open video for face tracking: " + path)

    t = 0.0
    faces_found = 0
    try:
        while t <= duration + 1e-6:
            frame = None
            if detector is None:
                cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
                ok, frame = cap.read()
                if not ok:
                    t += sample_every_s
                    continue
                faces = detect_faces_bgr(frame)
            else:
                faces = detector(t, width, height) or []
            face = largest_face(faces)
            rec = {"t": round(t, 3), "faces": faces, "face": face}
            samples.append(rec)
            if face:
                faces_found += 1
            t += sample_every_s
    finally:
        if cap is not None:
            cap.release()

    crop_w, crop_h = aspect.crop_window_size(width, height)
    path_xy = _smooth_centres(samples, width, crop_w)
    fallback = None
    reason = None
    if faces_found == 0:
        fallback = "centered"
        reason = "no face found; using a centered 9:16 crop"
        cx = width / 2.0
        path_xy = [{"t": s["t"], "cx": cx, "x": _clamp_x(cx, width, crop_w)} for s in samples] or [
            {"t": 0.0, "cx": cx, "x": _clamp_x(cx, width, crop_w)}
        ]
    return {
        "detector": detector_name,
        "faces_found": faces_found,
        "samples": [{"t": s["t"], "face": s["face"], "n_faces": len(s["faces"])} for s in samples],
        "path": path_xy,
        "width": width,
        "height": height,
        "crop_w": crop_w,
        "crop_h": crop_h,
        "fps": fps,
        "duration": duration,
        "fallback": fallback,
        "fallback_reason": reason,
    }


def _clamp_x(cx, width, crop_w):
    x = cx - crop_w / 2.0
    if x < 0:
        x = 0
    if x + crop_w > width:
        x = width - crop_w
    return int(round(x))


def _smooth_centres(samples, width, crop_w):
    path = []
    prev = None
    last_cx = width / 2.0
    for s in samples:
        if s["face"]:
            last_cx = s["face"]["cx"]
        cx = last_cx if prev is None else (SMOOTH * last_cx + (1 - SMOOTH) * prev)
        prev = cx
        path.append({"t": s["t"], "cx": round(cx, 2), "x": _clamp_x(cx, width, crop_w)})
    return path


def _x_at(path, t, default_x):
    if not path:
        return default_x
    chosen = path[0]["x"]
    for p in path:
        if p["t"] <= t + 1e-6:
            chosen = p["x"]
        else:
            break
    return chosen


def render_crop(src, dst, track, out_w=None, out_h=None):
    """Write a 9:16 crop of `src` to `dst`, following the tracked x path, keeping audio."""
    probe = aspect.probe_video(src)
    crop_w = track["crop_w"]
    crop_h = track["crop_h"]
    if out_w is None or out_h is None:
        out_w, out_h = aspect.output_size_9_16(crop_w, crop_h)
    fps = probe["fps"] or 30.0
    default_x = aspect.even((probe["width"] - crop_w) / 2.0)
    # Build a piecewise-constant crop x via sendcmd so ffmpeg follows the face.
    cmd_path = dst + ".crop.cmd"
    lines = []
    last_x = None
    for p in track.get("path") or [{"t": 0.0, "x": default_x}]:
        x = int(p["x"])
        if x != last_x:
            lines.append("%.3f crop x %d;" % (p["t"], x))
            last_x = x
    if not lines:
        lines.append("0.0 crop x %d;" % default_x)
    open(cmd_path, "w").write("\n".join(lines) + "\n")
    y = max(0, (probe["height"] - crop_h) // 2)
    vf = "sendcmd=f=%s,crop=%d:%d:%d:%d,scale=%d:%d" % (cmd_path, crop_w, crop_h, default_x, y, out_w, out_h)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", src,
           "-vf", vf, "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
           "-r", "%g" % fps]
    if probe["has_audio"]:
        cmd += ["-c:a", "aac", "-profile:a", "aac_low", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-disposition:a:0", "default"]
    else:
        cmd += ["-an"]
    cmd += ["-movflags", "+faststart", dst]
    p = subprocess.run(cmd, capture_output=True, text=True)
    try:
        os.remove(cmd_path)
    except OSError:
        pass
    if p.returncode != 0:
        # sendcmd can fail on some ffmpeg builds; fall back to a static crop at the median x.
        xs = [pt["x"] for pt in (track.get("path") or [])] or [default_x]
        xs_sorted = sorted(xs)
        static_x = xs_sorted[len(xs_sorted) // 2]
        vf = "crop=%d:%d:%d:%d,scale=%d:%d" % (crop_w, crop_h, static_x, y, out_w, out_h)
        cmd[cmd.index("-vf") + 1] = vf
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            raise aspect.AspectError("vertical crop failed\n%s\n%s" % (p.stdout[-2000:], p.stderr[-2000:]))
        track = dict(track, render_mode="static_median_x", static_x=static_x)
    else:
        track = dict(track, render_mode="sendcmd_tracked_x")
    return {"path": dst, "width": out_w, "height": out_h, "track": track}


def plan_vertical_crop(path, detector=None):
    """Detect faces and return the crop plan without writing a video."""
    probe = aspect.probe_video(path)
    decision = aspect.decide_output(probe, make_vertical=True)
    if decision["action"] != "crop_9_16":
        return {"probe": probe, "decision": decision, "track": None}
    track = track_faces(path, detector=detector)
    return {"probe": probe, "decision": decision, "track": track}


def write_record(path, record):
    json.dump(record, open(path, "w"), indent=1, ensure_ascii=False)
    return path
