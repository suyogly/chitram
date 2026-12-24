"""Background pipeline processing and upload job creation."""
import contextlib
import os
import re
import time

from chitram import config, pipeline

from .jsonio import job_lock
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


# Words that can open a restarted take; they belong to the kept take, not the discarded one.
_RESTART_MARKERS = {"well", "so", "okay", "ok", "anyway", "now"}
# Filler words that belong to the discarded take when they come right before it.
_FILLERS = {"like", "um", "uh", "umm", "uhh", "er", "ah"}


def _norm(word):
    return (word or "").strip(",?!.;:\"' ").lower()


def _load_words(d):
    words = _read_json(os.path.join(d, "words_repaired_for_cut.json"), []) or []
    if isinstance(words, dict):
        words = words.get("words") or []
    return words


def auto_decisions(d):
    """Turn retake candidates into cut decisions using the approved retake rules.

    Candidate spans are half-open [start, end); decision ranges are inclusive.
    Rules (skills/chitram/SKILL.md, step 6):
    - a retake is a consecutive repeat of a line; keep the last clean take and
      remove the earlier one, plus a filler right before it ("like");
    - a restart marker between the takes ("Well,") belongs to the kept take;
    - keep intentional repeats: similarity below 0.95, a question repeat
      ("... kina ... ?"), and a short phrase that recurs in a different
      sentence (words in between, not a consecutive restart);
    - if unsure, keep and flag.
    """
    cands = (_read_json(os.path.join(d, "retake_candidates.json"), {}) or {}).get("candidates") or []
    words = _load_words(d)

    def wtext(i):
        if 0 <= i < len(words) and isinstance(words[i], dict):
            return words[i].get("romanized") or words[i].get("word") or ""
        return ""

    remove, kept, flags = [], [], []
    for c in cands:
        sim = ((c.get("best_match") or {}).get("similarity") or 0)
        a = c.get("first_span_words") or [0, 0]
        b = c.get("second_span_words") or [0, 0]
        a0, a1 = int(a[0]), int(a[1])          # half-open
        b0, b1 = int(b[0]), int(b[1])          # half-open
        between = [int(i) for i in (c.get("between_words") or []) if a1 <= int(i) < b0]
        keep_reason = None
        if sim < 0.95:
            keep_reason = "similarity %.2f below 0.95" % sim
        elif any(wtext(i).rstrip().endswith("?") for i in range(a0, min(b1, len(words)))):
            keep_reason = "the repeat ends as a question, a deliberate repeat"
        elif any(_norm(wtext(i)) in ("kina", "kin") for i in between):
            keep_reason = "question word between the repeats, a deliberate repeat"
        else:
            content = [i for i in between if _norm(wtext(i)) not in _RESTART_MARKERS]
            span_len = a1 - a0
            if content and (span_len <= 2 or len(content) >= 3):
                keep_reason = "phrase recurs in a different sentence, not a consecutive retake"
        if keep_reason:
            kept.append({"candidate": c.get("id"), "words": [a0, max(a0, b1 - 1)],
                         "label": "intentional_repeat",
                         "reason": "auto: " + keep_reason + "; kept for review"})
            flags.append({"candidate": c.get("id"), "note": "kept repeat, review if this was a retake"})
            continue
        start, end = a0, a1 - 1
        # trailing filler between the takes belongs to the discarded take; restart markers do not
        for i in between:
            if _norm(wtext(i)) in _FILLERS:
                end = max(end, i)
        # a filler right before the discarded take (for example "like") goes with it,
        # unless it is the very first word of the video
        if start > 1 and _norm(wtext(start - 1)) in _FILLERS:
            start -= 1
        remove.append({"words": [start, end], "label": "retake" if a0 else "false_start",
                       "reason": "auto: repeated '%s' / '%s', last take kept" % (
                           (c.get("best_match") or {}).get("a_text"),
                           (c.get("best_match") or {}).get("b_text"))})
    return {"remove_retakes": remove, "kept_repeats": kept, "protected_pauses": [], "flags": flags}


def process_job(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    os.makedirs(d, exist_ok=True)
    with job_lock(d, ".process.lock"):
        return _process_job_locked(job, tenant, d)


def _process_job_locked(job, tenant, d):
    try:
        _set_processing(d, "transcribe")
        pipeline.transcribe(job, tenant)
        _set_processing(d, "normalize")
        pipeline.normalize(job, tenant)
        from chitram import approved_corrections
        if approved_corrections.apply_if_same_transcript(d).get("matched"):
            pipeline._apply_romanized_spelling(os.path.join(d, "captions", "romanized", "transcript_romanized_corrected.json"))
        _set_processing(d, "analyze_cut")
        pipeline.analyze_cut(job, tenant)
        pipeline.set_cut_decisions(job, auto_decisions(d), tenant)
        _set_processing(d, "apply_cut")
        pipeline.apply_cut(job, tenant)
        try:
            # Warm the locked face centre before captions are built. The job counts
            # as ready once captions-romanized/groups.json exists, so warming later
            # would let the first editor load race the scan (about 50 s).
            from .media import detect_face_center
            detect_face_center(d)
        except Exception:
            pass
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


def start_process(job, tenant="local"):
    """Queue processing. A worker process picks it up; the API never runs it."""
    from chitram_api.queue import get_queue
    q = get_queue().enqueue(tenant, job, "process")
    _set_processing(pipeline.job_dir(job, tenant), "queued")
    return {"started": True, "job": job, "queue_job": q["id"], "queue_status": q["status"]}


def display_name_from_filename(filename):
    base = os.path.splitext(os.path.basename(filename or ""))[0].strip()
    return base or "Untitled video"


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
    try:
        info = pipeline.create_job(path, job_id, tenant)
    finally:
        # the job keeps its own copy of the source; the upload staging file is not needed
        if os.path.dirname(os.path.abspath(path)) == os.path.abspath(uploads_dir(tenant)):
            with contextlib.suppress(OSError):
                os.remove(path)
    d = info["job_dir"]
    state = default_state(d)
    # readable project name: the uploaded file name, not the generated job id
    state["name"] = display_name_from_filename(filename)
    save_state(d, state, push=False)
    ensure_thumb(d)
    start_process(info["job_id"], tenant)
    return project_card(info["job_id"], tenant)


def uploads_dir(tenant="local"):
    return os.path.join(config.jobs_root(), "_uploads", pipeline._slug(tenant))
