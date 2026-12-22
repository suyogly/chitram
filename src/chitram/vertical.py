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
# A talking head does not jump across the frame in one 0.2 s sample.
MAX_JUMP_FRAC = 0.18
# A profile turn on the approved cut lasts about 1.6 s. Hold through that.
# Accept a far detection only if it stays put for about 2.4 s.
RELOCATE_SAMPLES = 12


# Talking-head footage: prefer the stricter alt2 cascade, then fall back.
# frontalface_default often adds a larger false box on curtains/backgrounds.
HAAR_CASCADES = (
    "haarcascade_frontalface_alt2.xml",
    "haarcascade_frontalface_alt.xml",
    "haarcascade_frontalface_default.xml",
)


def _cv2():
    try:
        import cv2  # noqa: F401
        return cv2
    except Exception:
        return None


def haar_status(cv2=None):
    """Whether Haar face detection can run. OpenCV 5 dropped CascadeClassifier."""
    cv2 = _cv2() if cv2 is None else cv2
    if cv2 is None:
        return {"available": False, "reason": "OpenCV is not installed, so faces cannot be detected"}
    if not hasattr(cv2, "CascadeClassifier"):
        return {"available": False, "reason": "OpenCV has no CascadeClassifier, so faces cannot be detected",
                "version": getattr(cv2, "__version__", None)}
    data = getattr(cv2, "data", None)
    haar_dir = getattr(data, "haarcascades", None) if data is not None else None
    if not haar_dir:
        return {"available": False, "reason": "OpenCV Haar cascade data is missing",
                "version": getattr(cv2, "__version__", None)}
    found = [name for name in HAAR_CASCADES if os.path.isfile(os.path.join(haar_dir, name))]
    if not found:
        return {"available": False, "reason": "OpenCV Haar cascade files are missing",
                "version": getattr(cv2, "__version__", None)}
    return {"available": True, "version": getattr(cv2, "__version__", None), "cascades": found}


def _cascade(cv2, name):
    path = os.path.join(cv2.data.haarcascades, name)
    if not os.path.isfile(path):
        return None
    cascade = cv2.CascadeClassifier(path)
    if cascade.empty():
        return None
    return cascade


def _boxes_to_faces(boxes):
    out = []
    for (x, y, w, h) in boxes:
        out.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h),
                    "cx": float(x) + w / 2.0, "cy": float(y) + h / 2.0})
    return out


def _iou(a, b):
    ax2, ay2 = a["x"] + a["w"], a["y"] + a["h"]
    bx2, by2 = b["x"] + b["w"], b["y"] + b["h"]
    ix1, iy1 = max(a["x"], b["x"]), max(a["y"], b["y"])
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    union = a["w"] * a["h"] + b["w"] * b["h"] - inter
    return inter / union if union else 0.0


def _merge_faces(faces):
    merged = []
    for face in faces:
        if any(_iou(face, kept) >= 0.35 for kept in merged):
            continue
        merged.append(face)
    return merged


def detect_faces_bgr(frame, cascade=None, allow_fallback=True):
    """Return list of {x, y, w, h, cx, cy} in pixel coordinates.

    alt2 is tried first. Weaker cascades run only when `allow_fallback` is
    true. After a trusted track exists, a profile turn can make alt2 miss;
    falling through then often returns the left curtain instead of a miss.
    """
    cv2 = _cv2()
    status = haar_status(cv2)
    if not status["available"]:
        return []
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    if cascade is not None:
        boxes = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(40, 40))
        return _boxes_to_faces(boxes)
    faces = []
    names = HAAR_CASCADES if allow_fallback else HAAR_CASCADES[:1]
    for name in names:
        detector = _cascade(cv2, name)
        if detector is None:
            continue
        boxes = detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(40, 40))
        found = _boxes_to_faces(boxes)
        if found:
            faces = found
            break
    return faces


def largest_face(faces):
    """Kept for callers that still want the biggest box. Tracking uses choose_face."""
    if not faces:
        return None
    return max(faces, key=lambda f: f["w"] * f["h"])


def jump_limit(width):
    return MAX_JUMP_FRAC * float(width)


def is_far_from_track(cx, prev_cx, width):
    return prev_cx is not None and abs(float(cx) - float(prev_cx)) > jump_limit(width)


def choose_face(faces, width, height, prev_cx=None):
    """Pick the speaker, not the largest box.

    A false detection on the background can be slightly larger than the real
    face. Prefer a plausible talking-head box near the previous track and the
    horizontal centre. A lone detection far from the last trusted face is
    treated as a miss so the crop can hold.
    """
    if not faces:
        return None
    if prev_cx is not None:
        near = [f for f in faces if not is_far_from_track(f["cx"], prev_cx, width)]
        if not near:
            return None
        faces = near
    if len(faces) == 1:
        return faces[0]

    def score(face):
        cx = face["cx"]
        cy = face["cy"]
        w = max(face["w"], 1)
        # Typical seated talking-head face is a modest fraction of frame width.
        size_term = 1.0 if 0.06 * width <= w <= 0.42 * width else 0.35
        center_term = 1.0 - min(1.0, abs(cx - width / 2.0) / (width / 2.0))
        # Faces sit in the upper half of a talking-head frame.
        height_term = 1.0 if cy <= height * 0.72 else 0.4
        track_term = 0.0
        if prev_cx is not None:
            track_term = 1.0 - min(1.0, abs(cx - prev_cx) / (width / 2.0))
        return (2.2 * track_term) + (1.6 * center_term) + (0.8 * size_term) + (0.4 * height_term)

    return max(faces, key=score)


def track_faces(path, detector=None, sample_every_s=SAMPLE_EVERY_S):
    """Sample frames and return per-sample detections plus a smoothed centre path.

    `detector(frame_bgr) -> list of face dicts` can be injected by tests.
    """
    probe = aspect.probe_video(path)
    width, height = probe["width"], probe["height"]
    duration = probe["duration"] or 0.0
    fps = probe["fps"] or 30.0
    samples = []
    detector_name = "injected" if detector is not None else "opencv_haar_alt2"
    cv2 = None if detector is not None else _cv2()
    if detector is None:
        status = haar_status(cv2)
        if not status["available"]:
            crop_w, crop_h = aspect.crop_window_size(width, height)
            cx = width / 2.0
            return {
                "detector": "unavailable",
                "faces_found": 0,
                "samples": [],
                "path": [{"t": 0.0, "cx": cx, "x": _clamp_x(cx, width, crop_w)}],
                "width": width,
                "height": height,
                "crop_w": crop_w,
                "crop_h": crop_h,
                "fps": fps,
                "duration": duration,
                "fallback": "centered",
                "fallback_reason": status["reason"],
            }

    cap = None
    if detector is None:
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            raise aspect.AspectError("could not open video for face tracking: " + path)

    t = 0.0
    faces_found = 0
    prev_cx = None
    pending_cx = None
    pending_count = 0
    try:
        while t <= duration + 1e-6:
            frame = None
            if detector is None:
                cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
                ok, frame = cap.read()
                if not ok:
                    t += sample_every_s
                    continue
                # After a trusted face, do not fall back to weaker cascades:
                # a profile turn makes alt2 miss, and default then finds the curtain.
                faces = detect_faces_bgr(frame, allow_fallback=(prev_cx is None))
            else:
                faces = detector(t, width, height) or []
            face = choose_face(faces, width, height, prev_cx=prev_cx)
            if face is None and prev_cx is not None and faces:
                # A far jump may be a real relocation if it persists.
                far = choose_face(faces, width, height, prev_cx=None)
                if far is not None and is_far_from_track(far["cx"], prev_cx, width):
                    if pending_cx is not None and abs(far["cx"] - pending_cx) <= jump_limit(width):
                        pending_count += 1
                    else:
                        pending_cx = far["cx"]
                        pending_count = 1
                    if pending_count >= RELOCATE_SAMPLES:
                        face = far
                        pending_cx = None
                        pending_count = 0
                else:
                    pending_cx = None
                    pending_count = 0
            elif face is not None:
                pending_cx = None
                pending_count = 0
            rec = {"t": round(t, 3), "faces": faces, "face": face}
            samples.append(rec)
            if face:
                faces_found += 1
                prev_cx = face["cx"]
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
