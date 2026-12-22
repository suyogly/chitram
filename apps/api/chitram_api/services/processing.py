"""Background pipeline processing and upload job creation."""
import json
import os
import re
import threading
import time

from chitram import config, pipeline

from .defaults import PROCESS_LOCK, PROCESS_LOCKS
from .jsonio import _read_json
from .media import ensure_thumb, ensure_thumbs, ensure_waveform
from .projects import job_progress, project_card
from .state import default_state, save_state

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


def create_from_upload(filename, data=None, tenant="local", job_id=None, path=None):
    """Create a job from an uploaded video.

    Prefer `path` so the API can stream the file to disk. `data` remains for
    tests that already have the bytes.
    """
    ext = os.path.splitext(filename)[1].lower()
    if ext not in (".mp4", ".mov"):
        raise pipeline.ChitramError("only MP4 or MOV videos are supported")
    if path is None:
        uploads = os.path.join(config.jobs_root(), "_uploads")
        os.makedirs(uploads, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", os.path.basename(filename))
        path = os.path.join(uploads, "%d-%s" % (int(time.time() * 1000), safe))
        with open(path, "wb") as f:
            f.write(data or b"")
    info = pipeline.create_job(path, job_id, tenant)
    d = info["job_dir"]
    state = default_state(d)
    save_state(d, state, push=False)
    ensure_thumb(d)
    card = project_card(info["job_id"], tenant)
    start_process(info["job_id"], tenant)
    return card

