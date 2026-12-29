"""Background pipeline processing and upload job creation."""
import contextlib
import difflib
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
# Words that join two deliberate copies of a phrase: alternatives and parallels.
_LIST_JOINERS = {"athawa", "or", "wa", "ya", "ki", "either", "neither"}
# Self-correction markers: the speaker says the line again to fix it.
_CORRECTIONS = {"haina", "hoina", "sorry", "matlab", "mean"}
# A gap at least this long before the second copy, or before a restart of the opening
# words, sounds like the speaker stopped and started the line again.
_RESTART_GAP_S = 0.6


def _norm(word):
    return (word or "").strip(",?!.;:\"' ").lower()


def _load_words(d):
    words = _read_json(os.path.join(d, "words_repaired_for_cut.json"), []) or []
    if isinstance(words, dict):
        words = words.get("words") or []
    return words


def _similar(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def _broken_word(bt, B):
    """Index in bt of a word that is an unfinished start of a word in B ("hudai" / "hudaina")."""
    for k, t in enumerate(bt):
        for u in B:
            if len(t) >= 3 and len(u) > len(t) and u.startswith(t):
                return k
    return None


def auto_decisions(d):
    """Turn retake candidates into cut decisions using the approved retake rules.

    Candidate spans are half-open [start, end); decision ranges are inclusive.
    Rules (skills/chitram/SKILL.md, step 6):
    - a retake is a repeat of a line; keep the last clean take and remove the
      earlier one, plus a filler right before it ("like");
    - a restart marker between the takes ("Well,") belongs to the kept take;
    - words between two copies are not proof of a deliberate repeat: a pause and
      restart, a restart of the same opening words, or a self-correction marker
      ("haina") between the copies marks a retake;
    - keep intentional repeats: similarity below 0.95, a question repeat
      ("... kina ... ?"), list/alternative joins ("athawa", "ki ta ... ki ta"),
      a contrast ("ek pali ... dherai pali ..."), a name said and then its
      domain ("... Suyog Lee bhanera domain pani lieko ho Suyog Lee dot com"),
      and a short phrase that recurs in a different sentence;
    - earlier attempts at the opening, even reworded ones, are removed up to the
      take where the speaker starts the opening line again after a pause and
      carries on;
    - if unsure, keep and flag.
    """
    cands = (_read_json(os.path.join(d, "retake_candidates.json"), {}) or {}).get("candidates") or []
    words = _load_words(d)
    n = len(words)

    def wtext(i):
        if 0 <= i < n and isinstance(words[i], dict):
            return words[i].get("romanized") or words[i].get("word") or ""
        return ""

    def tok(i):
        return _norm(wtext(i))

    def gap_before(i):
        if i <= 0 or i >= n:
            return 0.0
        return float(words[i].get("cut_start", words[i].get("start", 0))) - float(words[i - 1].get("cut_end", 0))

    remove, kept, flags = [], [], []

    def keep(c, a0, b1, why):
        kept.append({"candidate": c.get("id"), "words": [a0, max(a0, b1 - 1)],
                     "label": "intentional_repeat",
                     "reason": "auto: " + why + "; kept for review"})
        flags.append({"candidate": c.get("id"), "note": "kept repeat, review if this was a retake"})

    for c in cands:
        sim = ((c.get("best_match") or {}).get("similarity") or 0)
        a = c.get("first_span_words") or [0, 0]
        b = c.get("second_span_words") or [0, 0]
        a0, a1 = int(a[0]), int(a[1])          # half-open
        b0, b1 = int(b[0]), int(b[1])          # half-open
        between = [int(i) for i in (c.get("between_words") or []) if a1 <= int(i) < b0]
        A = [tok(i) for i in range(a0, a1)]
        B = [tok(i) for i in range(b0, b1)]
        bt = [tok(i) for i in between]
        keep_reason = None
        retake_reason = None
        if sim < 0.95:
            keep_reason = "similarity %.2f below 0.95" % sim
        elif any(wtext(i).rstrip().endswith("?") for i in range(a0, min(b1, n))):
            keep_reason = "the repeat ends as a question, a deliberate repeat"
        elif any(t in ("kina", "kin") for t in bt):
            keep_reason = "question word between the repeats, a deliberate repeat"
        content = [i for i in between if tok(i) not in _RESTART_MARKERS]
        if keep_reason is None and content:
            prev_a = tok(a0 - 1) if a0 > 0 else ""
            prev_b = tok(b0 - 1)
            if any(t in _LIST_JOINERS for t in bt) or ("ta" in A and "ta" in B):
                keep_reason = "joined by '%s', a list or parallel, a deliberate repeat" % (
                    next((t for t in bt if t in _LIST_JOINERS), "ta"))
            else:
                # restart evidence: the speaker stopped and began the line again
                ks = [k for k in range(2, len(B) + 1)
                      if len(bt) >= k and _similar(" ".join(bt[-k:]), " ".join(B[:k])) >= 0.70
                      and bt[-k] == B[0]]
                corr = [i for i in between if tok(i) in _CORRECTIONS]
                pauses = [gap_before(i) for i in between] + [gap_before(b0)]
                longest = max(pauses) if pauses else 0.0
                if ks:
                    k = max(ks)
                    restart_at = between[len(bt) - k]
                    retake_reason = "restarted with the same opening words '%s' (word %d) before the last take" % (
                        " ".join(wtext(i) for i in range(restart_at, restart_at + k)), restart_at)
                elif corr:
                    retake_reason = "self-correction '%s' between the copies, the line was said again" % wtext(corr[0])
                elif _broken_word(bt, B) is not None:
                    retake_reason = "a broken word '%s' between the copies, the line was started again" % bt[_broken_word(bt, B)]
                elif longest > 1.5 and len(content) <= 2:
                    retake_reason = "pause of %.2fs before the second copy, a restart" % longest
        if keep_reason is None and retake_reason is None and content:
                if prev_a and prev_b and prev_a != prev_b and _similar(A, B) >= 0.95 and \
                        _similar(prev_a, prev_b) < 0.5 and not any(t in _CORRECTIONS for t in bt):
                    keep_reason = "same phrase after different words ('%s' / '%s'), a contrast or list" % (prev_a, prev_b)
                elif any(tok(i) == "dot" for i in range(b1, min(n, b1 + 2))) or \
                        any(tok(i) in ("domain",) for i in between):
                    keep_reason = "the name is said, then its domain, a deliberate repeat"
        if keep_reason is None and retake_reason is None and content:
            span_len = a1 - a0
            if span_len <= 2 or len(content) >= 3:
                keep_reason = "phrase recurs in a different sentence, not a consecutive retake"
        if keep_reason:
            keep(c, a0, b1, keep_reason)
            continue
        start, end = a0, a1 - 1
        # a broken first copy that starts mid-phrase: drop the stumble, keep the words
        # of the first copy that the second copy does not repeat ("hudaina yasari hudai")
        if retake_reason and "broken word" in retake_reason:
            # remove the stumble itself and a false start of the phrase right before it
            # ("yasari hudai" in "hudaina yasari hudai hudaina yasari")
            bi = _broken_word(bt, B)
            bw = between[bi]
            start, end = bw, bw
            if bi == 0 and bw - 1 > a0 and tok(bw - 1) in B:
                start = bw - 1
        # trailing filler between the takes belongs to the discarded take; restart markers do not
        for i in between:
            if tok(i) in _FILLERS:
                end = max(end, i)
        if retake_reason and "broken word" not in retake_reason:
            # the words between belong to the abandoned attempt
            end = max(end, b0 - 1)
            # a correction marker opens the kept take: keep it
            for i in between:
                if tok(i) in _CORRECTIONS:
                    end = min(end, i - 1)
                    break
            # opening words restarted between the copies belong to the kept take
            if "restarted with the same opening words" in retake_reason:
                k = max(ks)
                end = min(end, between[len(bt) - k] - 1)
            if end < start:
                end = start
        # a filler right before the discarded take (for example "like") goes with it,
        # unless it is the very first word of the video
        if start > 1 and tok(start - 1) in _FILLERS:
            start -= 1
        reason = "auto: repeated '%s' / '%s', last take kept" % (
            (c.get("best_match") or {}).get("a_text"),
            (c.get("best_match") or {}).get("b_text"))
        if retake_reason:
            reason += "; " + retake_reason
        remove.append({"words": [start, end], "label": "retake" if a0 else "false_start",
                       "reason": reason, "candidate": c.get("id")})

    opening = _opening_attempts(words, tok, gap_before)
    if opening:
        remove.insert(0, opening)
    return {"remove_retakes": remove, "kept_repeats": kept, "protected_pauses": [], "flags": flags}


def _opening_attempts(words, tok, gap_before, window_s=90.0, pause_s=1.5):
    """Earlier attempts at the opening line, including reworded ones.

    Looks for a phrase of 3+ words from the first seconds that the speaker starts
    again after a pause longer than 1.5 s. The kept opening is the last such
    restart that is not itself abandoned (the words right after it do not start
    the same phrase once more). Everything before it is an earlier attempt.
    """
    n = len(words)
    if n < 8:
        return None
    t0 = float(words[0].get("cut_start", 0))
    limit = max(i for i in range(n) if float(words[i].get("cut_start", 0)) - t0 <= window_s) if n else 0
    best = None
    for i in range(1, limit):
        if gap_before(i) <= pause_s:
            continue
        # phrase starting at i, compared with an earlier phrase in the opening
        for L in range(3, 6):
            if i + L > n:
                break
            B = " ".join(tok(k) for k in range(i, i + L))
            for j in range(0, i - L + 1):
                A = " ".join(tok(k) for k in range(j, j + L))
                if _similar(A, B) >= 0.85:
                    best = (i, L, j)
                    break
            if best and best[0] == i:
                break
    if not best:
        return None
    i, L, j = best
    # if the kept restart is immediately restarted again (same opening words within
    # the next few words, without new content), keep the later one? No: a short
    # stumble inside the kept take ("so for the past, so the past four years") stays.
    return {"words": [0, i - 1], "label": "false_start",
            "reason": "auto: earlier attempts at the opening; the opening line '%s' is started again at word %d after a %.2fs pause, last take kept"
                      % (" ".join(tok(k) for k in range(i, i + L)), i, gap_before(i))}



def _needs_face_now(d):
    """True when the job's current output format is not landscape 16:9.

    Reads editor.json directly (no side effects). A missing or unreadable
    editor state falls back to the source aspect; if that is unknown too, the
    scan runs as before.
    """
    aspect = None
    try:
        ed = _read_json(os.path.join(d, "editor.json"), None)
        if isinstance(ed, dict):
            aspect = (ed.get("format") or {}).get("aspect")
    except Exception:
        aspect = None
    if not aspect:
        try:
            from .media import preview_video, probe_video
            aspect = probe_video(preview_video(d)).get("source_aspect")
        except Exception:
            aspect = None
    return aspect != "16:9"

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
        if _needs_face_now(d):
            # Vertical output (9:16 / 4:5): warm the locked face centre before
            # captions are built. The job counts as ready once
            # captions-romanized/groups.json exists, so warming later would let
            # the first editor load race the scan.
            # Landscape 16:9 output does not crop to the face, so the scan
            # (about 3 minutes on a 7 minute video) is skipped here. If the
            # project is later switched to 9:16 or 4:5, the editor payload
            # computes it in the background, and a vertical export computes it.
            _set_processing(d, "finding_face_position")
            try:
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
