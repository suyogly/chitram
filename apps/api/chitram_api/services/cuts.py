"""Cuts, pacing, split, and caption add/delete against the job timeline."""
import copy
import os
import time

from chitram import pipeline, timeline

from .captions import load_groups, strip_stops
from .defaults import DEFAULT_PACING, VERSIONS
from .jsonio import _read_json, _write_json
from .locks import locked_job
from .media import preview_video, probe_video
from .state import load_state, save_state

def cuts_for_job(d, state=None):
    edl = _read_json(os.path.join(d, "cut_list.json"), {}) or {}
    hidden = set((state or {}).get("hidden_cuts") or [])
    items = []
    for rem in edl.get("removals") or []:
        kinds = rem.get("kinds") or []
        kind = "retake" if "retake" in kinds or "false_start" in kinds else "pause"
        label = "Retake removed" if kind == "retake" else "Pause shortened"
        if "false_start" in kinds:
            label = "False start removed"
        kept = 0.5 if kind == "pause" else 0.0
        items.append({
            "id": rem.get("id"),
            "kind": kind,
            "label": label,
            "source_start": rem.get("source_start"),
            "source_end": rem.get("source_end"),
            "duration": rem.get("duration"),
            "kept_air": kept,
            "words": rem.get("words_romanized") or rem.get("words_original") or "",
            "reasons": rem.get("reasons") or [],
            "word_indices": rem.get("word_indices") or [],
            "active": rem.get("id") not in hidden,
        })
    src = float(edl.get("source_duration") or 0)
    kept = float(edl.get("kept_duration_expected") or 0)
    saved = round(max(0.0, src - kept), 1) if src and kept else 0.0
    return {"cuts": items, "saved_time": saved, "source_duration": src, "kept_duration": kept,
            "keep_ranges": edl.get("keep_ranges") or [], "pause_log": edl.get("pause_log") or []}


@locked_job
def split_at(job, t, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    clips = list(state.get("clips") or [])
    t = float(t)
    new_clips = []
    split = False
    for c in clips:
        if (not split) and c["start"] + 0.05 < t < c["end"] - 0.05:
            new_clips.append({"id": c["id"] + "a", "start": c["start"], "end": t})
            new_clips.append({"id": c["id"] + "b", "start": t, "end": c["end"]})
            split = True
        else:
            new_clips.append(c)
    if not split:
        raise pipeline.ChitramError("playhead is not inside a clip")
    state["clips"] = new_clips
    splits = list(state.get("splits") or [])
    splits.append(t)
    state["splits"] = splits
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


@locked_job
def delete_selected(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    # hide selected caption if one is selected via playhead
    t = float(state.get("playhead") or 0)
    version = state.get("script") or "romanized"
    caps = (state.get("captions") or {}).get(version) or []
    changed = False
    for g in caps:
        if g["start"] <= t <= g["end"]:
            g["visible"] = False
            changed = True
            break
    if not changed:
        clips = state.get("clips") or []
        if len(clips) > 1:
            state["clips"] = [c for c in clips if not (c["start"] <= t <= c["end"])] or clips
            changed = True
    if not changed:
        raise pipeline.ChitramError("nothing selected to delete")
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


@locked_job
def restore_cut(job, cut_id, tenant="local"):
    """Restore a removed range by dropping it from decisions and re-applying the cut when possible."""
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    hidden = set(state.get("hidden_cuts") or [])
    hidden.discard(int(cut_id))
    # mark restored
    restored = set(state.get("restored_cuts") or [])
    restored.add(int(cut_id))
    state["restored_cuts"] = sorted(restored)
    cuts = cuts_for_job(d, state)
    target = next((c for c in cuts["cuts"] if c["id"] == int(cut_id)), None)
    if target and os.path.isfile(os.path.join(d, "cut_list.json")):
        try:
            timeline.edit_timeline(job, ops=[{
                "op": "restore",
                "source_start": target["source_start"],
                "source_end": target["source_end"],
            }], tenant=tenant, recut=True, rebuild_captions=True)
            state["captions"] = {v: load_groups(d, v) for v in VERSIONS}
            probe = probe_video(preview_video(d))
            state["clips"] = [{"id": "c0", "start": 0.0, "end": probe.get("duration") or 0}]
        except Exception as e:
            state["rebuild_error"] = str(e)
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


@locked_job
def keep_cut(job, cut_id, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    restored = set(state.get("restored_cuts") or [])
    restored.discard(int(cut_id))
    state["restored_cuts"] = sorted(restored)
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


def _rebuild_cut(d, state):
    """Re-run apply_cut + build_captions with current decisions and pacing, if transcripts exist."""
    job = pipeline.load_state(d)["job_id"]
    pacing = state.get("pacing") or DEFAULT_PACING
    if not os.path.isfile(os.path.join(d, "captions", "romanized", "transcript_romanized_corrected.json")):
        return
    if not os.path.isfile(os.path.join(d, "gemini", "interactions", "transcribe-1", "transcript_gemini-transcribe-1.json")):
        # fixture-seeded jobs may still have transcripts copied in
        pass
    try:
        max_pause = float(pacing.get("max_pause") or 0.5)
        pad_after = round(max_pause * 0.8, 3)
        pad_before = round(max_pause * 0.2, 3)
        # temporarily wrap apply by calling cut script through pipeline internals
        r, dv = pipeline._caption_inputs(d)
        dec = os.path.join(d, "decisions.json")
        if not pacing.get("remove_retakes", True) and os.path.isfile(dec):
            data = _read_json(dec)
            data["_saved_remove_retakes"] = data.get("remove_retakes")
            data["remove_retakes"] = []
            _write_json(dec, data)
        cmd = pipeline._cut_cmd(d, pipeline._transcript(d), r, dv, dec if os.path.isfile(dec) else None, True)
        cmd += ["--pause-threshold", str(pacing.get("pause_threshold") or 1.5),
                "--pad-after", str(pad_after), "--pad-before", str(pad_before)]
        pipeline._check(pipeline._run(cmd, timeout=3600), "apply cut")
        if os.path.isfile(pipeline.cut_output(d)):
            pipeline.build_captions(job)
            state["captions"] = {v: load_groups(d, v) for v in VERSIONS}
            probe = probe_video(pipeline.cut_output(d))
            state["clips"] = [{"id": "c0", "start": 0.0, "end": probe.get("duration") or 0}]
    except Exception as e:
        state["rebuild_error"] = str(e)


@locked_job
def apply_pacing(job, pacing, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    state["pacing"] = dict(DEFAULT_PACING, **(pacing or {}))
    _rebuild_cut(d, state)
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


@locked_job
def add_caption(job, text, start, end, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    version = state.get("script") or "romanized"
    caps = list((state.get("captions") or {}).get(version) or [])
    text = strip_stops(text or "new caption")
    words = text.split()
    item = {
        "id": "n%d" % int(time.time() * 1000),
        "group": len(caps),
        "start": float(start),
        "end": float(end),
        "text": text,
        "words": words,
        "word_starts": [float(start)] * len(words),
        "visible": True,
        "token_indices": [],
    }
    caps.append(item)
    caps.sort(key=lambda g: g["start"])
    state.setdefault("captions", {})[version] = caps
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


