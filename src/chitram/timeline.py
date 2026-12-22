"""Editable cut timeline.

The automatic pause and retake cut is the starting point. A person can change
keep-range boundaries, restore a removed section, or remove a section. Caption
times are then mapped through the edited keep ranges.
"""
import json
import os
import shutil
import subprocess

from . import aspect
from .pipeline import ChitramError, cut_output, job_dir, load_state, md5, probe_audio, save_state


EPS = 1e-4


def _load(path):
    return json.load(open(path, encoding="utf-8"))


def _dump(path, data):
    json.dump(data, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)


def automatic_cut_list_path(d):
    return os.path.join(d, "cut_list.automatic.json")


def edits_path(d):
    return os.path.join(d, "timeline_edits.json")


def snapshot_automatic_cut(d):
    src = os.path.join(d, "cut_list.json")
    if os.path.isfile(src) and not os.path.isfile(automatic_cut_list_path(d)):
        shutil.copy2(src, automatic_cut_list_path(d))
    tl = os.path.join(d, "timeline.json")
    auto_tl = os.path.join(d, "timeline.automatic.json")
    if os.path.isfile(tl) and not os.path.isfile(auto_tl):
        shutil.copy2(tl, auto_tl)


def load_keep_ranges(d):
    edits = edits_path(d)
    if os.path.isfile(edits):
        data = _load(edits)
        if data.get("keep_ranges"):
            return data["keep_ranges"]
    cut = os.path.join(d, "cut_list.json")
    if os.path.isfile(cut):
        return _load(cut)["keep_ranges"]
    raise ChitramError("no cut_list.json; run apply_cut first")


def source_duration(d):
    probe = os.path.join(d, "probe_and_offset.json")
    if os.path.isfile(probe):
        return float(_load(probe)["video_duration"])
    st = load_state(d)
    return float(aspect.probe_video(st.get("working_source") or st["source"])["duration"] or 0)


def fps_of(d):
    probe = os.path.join(d, "probe_and_offset.json")
    if os.path.isfile(probe):
        return float(_load(probe)["fps"])
    st = load_state(d)
    return float(aspect.probe_video(st.get("working_source") or st["source"])["fps"] or 30)


def snap_time(t, fps):
    frame = int(round(t * fps))
    return frame, frame / fps


def normalize_keeps(ranges, duration, fps):
    """Sort, snap to frames, drop empty ranges, merge overlaps, rebuild new times."""
    cleaned = []
    for r in ranges:
        s = max(0.0, float(r["source_start"]))
        e = min(duration, float(r["source_end"]))
        sf, s = snap_time(s, fps)
        ef, e = snap_time(e, fps)
        if ef <= sf:
            continue
        cleaned.append({"source_start": s, "source_end": e, "start_frame": sf, "end_frame": ef})
    cleaned.sort(key=lambda r: r["source_start"])
    merged = []
    for r in cleaned:
        if merged and r["start_frame"] <= merged[-1]["end_frame"]:
            if r["end_frame"] > merged[-1]["end_frame"]:
                merged[-1]["end_frame"] = r["end_frame"]
                merged[-1]["source_end"] = r["source_end"]
        else:
            merged.append(dict(r))
    t = 0.0
    out = []
    for r in merged:
        dur = (r["end_frame"] - r["start_frame"]) / fps
        out.append({
            "new_start": round(t, 4),
            "new_end": round(t + dur, 4),
            "source_start": round(r["source_start"], 4),
            "source_end": round(r["source_end"], 4),
            "start_frame": r["start_frame"],
            "end_frame": r["end_frame"],
        })
        t += dur
    if not out:
        raise ChitramError("timeline edits removed every keep range")
    return out, round(t, 4)


def removals_from_keeps(keeps, duration, fps):
    removals = []
    cursor_f = 0
    end_f, _ = snap_time(duration, fps)
    idx = 0
    for k in keeps:
        if k["start_frame"] > cursor_f:
            removals.append({
                "id": idx,
                "source_start": round(cursor_f / fps, 4),
                "source_end": round(k["start_frame"] / fps, 4),
                "duration": round((k["start_frame"] - cursor_f) / fps, 3),
                "start_frame": cursor_f,
                "end_frame": k["start_frame"],
                "kinds": ["manual"],
                "reasons": ["removed or left out by a manual timeline edit"],
                "word_indices": [],
                "review": False,
            })
            idx += 1
        cursor_f = k["end_frame"]
    if cursor_f < end_f:
        removals.append({
            "id": idx,
            "source_start": round(cursor_f / fps, 4),
            "source_end": round(end_f / fps, 4),
            "duration": round((end_f - cursor_f) / fps, 3),
            "start_frame": cursor_f,
            "end_frame": end_f,
            "kinds": ["manual"],
            "reasons": ["removed or left out by a manual timeline edit"],
            "word_indices": [],
            "review": False,
        })
    return removals


def change_boundary(keeps, index, edge, time_s):
    keeps = [dict(k) for k in keeps]
    if index < 0 or index >= len(keeps):
        raise ChitramError("keep range index out of range: %s" % index)
    if edge not in ("start", "end", "source_start", "source_end"):
        raise ChitramError("edge must be start or end")
    key = "source_start" if edge in ("start", "source_start") else "source_end"
    keeps[index][key] = float(time_s)
    return keeps


def restore_section(keeps, source_start, source_end):
    keeps = [dict(k) for k in keeps]
    keeps.append({"source_start": float(source_start), "source_end": float(source_end)})
    return keeps


def remove_section(keeps, source_start, source_end):
    a, b = float(source_start), float(source_end)
    if b <= a:
        raise ChitramError("remove_section needs source_end > source_start")
    out = []
    for k in keeps:
        s, e = float(k["source_start"]), float(k["source_end"])
        if e <= a + EPS or s >= b - EPS:
            out.append(dict(k))
            continue
        if s < a:
            out.append({"source_start": s, "source_end": a})
        if e > b:
            out.append({"source_start": b, "source_end": e})
    return out


def apply_ops(keeps, ops):
    for op in ops:
        kind = op.get("op") or op.get("action")
        if kind in ("change_boundary", "set_boundary"):
            keeps = change_boundary(keeps, int(op["index"]), op.get("edge", "end"), op["time"])
        elif kind in ("restore", "restore_section"):
            keeps = restore_section(keeps, op["source_start"], op["source_end"])
        elif kind in ("remove", "remove_section"):
            keeps = remove_section(keeps, op["source_start"], op["source_end"])
        elif kind in ("set_keep_ranges", "replace"):
            keeps = op["keep_ranges"]
        else:
            raise ChitramError("unknown timeline op: %s" % kind)
    return keeps


def map_source_time(t, keeps):
    """Map a kept source time onto the edited cut timeline. None if removed."""
    for k in keeps:
        if k["source_start"] - EPS <= t <= k["source_end"] + EPS:
            return k["new_start"] + (t - k["source_start"])
    return None


def map_source_end(t, keeps):
    mapped = map_source_time(t, keeps)
    if mapped is not None:
        return mapped
    prev = [k for k in keeps if k["source_end"] <= t]
    return prev[-1]["new_end"] if prev else 0.0


def retime_groups(groups, keeps):
    """Retime caption groups so they follow an edited cut.

    Uses `word_starts_source_video` when present. Groups whose words all fall in
    removed ranges are dropped. Returns (kept_groups, dropped_group_indices).
    """
    kept, dropped = [], []
    for g in groups:
        src_starts = g.get("word_starts_source_video") or []
        new_starts = []
        for t in src_starts:
            m = map_source_time(float(t), keeps)
            if m is not None:
                new_starts.append(m)
        if src_starts and not new_starts:
            dropped.append(g.get("group"))
            continue
        ng = dict(g)
        if new_starts:
            first = new_starts[0]
            last_src = None
            # last word end is not always stored; hold 0.3s after last start as a floor
            ng["word_starts"] = [round(x, 3) for x in new_starts]
            ng["first_word_start"] = round(first, 3)
            ng["start"] = round(max(0.0, first - 0.04), 3)
            last = new_starts[-1]
            ng["last_word_end"] = round(last + 0.25, 3)
            ng["end"] = round(ng["last_word_end"] + 0.3, 3)
        kept.append(ng)
    # previous group holds until the next group appears
    for i, g in enumerate(kept):
        if i + 1 < len(kept):
            nxt = kept[i + 1]["start"]
            g["end"] = round(min(g["end"], nxt), 3)
        if g["end"] <= g["start"] + 0.05:
            g["end"] = round(g["start"] + 0.05, 3)
        g["group"] = i
    return kept, dropped


def aligned_source(d):
    aligned = os.path.join(d, "work", "aligned_working.mov")
    if os.path.isfile(aligned):
        return aligned
    st = load_state(d)
    return st.get("working_source") or st["source"]


def render_keeps(src, keeps, fps, out, fade=0.03):
    parts = []
    n = len(keeps)
    for i, k in enumerate(keeps):
        f0, f1 = int(k["start_frame"]), int(k["end_frame"])
        s, e = f0 / fps, f1 / fps
        dur = e - s
        parts.append("[0:v]trim=start_frame=%d:end_frame=%d,setpts=PTS-STARTPTS[v%d]" % (f0, f1, i))
        af = "[0:a]atrim=start=%.6f:end=%.6f,asetpts=PTS-STARTPTS" % (s, e)
        fd = min(fade, dur / 3) if dur > 0 else 0
        if i > 0 and fd > 0:
            af += ",afade=t=in:st=0:d=%.3f" % fd
        if i < n - 1 and fd > 0:
            af += ",afade=t=out:st=%.3f:d=%.3f" % (max(0.0, dur - fd), fd)
        parts.append(af + "[a%d]" % i)
    cc = "".join("[v%d][a%d]" % (i, i) for i in range(n)) + "concat=n=%d:v=1:a=1[v][a]" % n
    fc = ";".join(parts + [cc])
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", src, "-filter_complex", fc,
           "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "18", "-preset", "medium",
           "-pix_fmt", "yuv420p", "-r", "%g" % fps, "-c:a", "aac", "-profile:a", "aac_low",
           "-b:a", "192k", "-ar", "48000", "-ac", "2", "-disposition:a:0", "default",
           "-movflags", "+faststart", out]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise ChitramError("timeline recut failed\n%s\n%s" % (p.stdout[-2000:], p.stderr[-2000:]))
    return out


def save_edits(d, keeps, ops, duration_kept):
    record = {
        "keep_ranges": keeps,
        "kept_duration": duration_kept,
        "ops": ops,
        "note": "Manual timeline edits. Automatic cut remains in cut_list.automatic.json.",
    }
    _dump(edits_path(d), record)
    return record


def get_timeline(job, tenant="local"):
    d = job_dir(job, tenant)
    auto = None
    if os.path.isfile(automatic_cut_list_path(d)):
        auto = _load(automatic_cut_list_path(d)).get("keep_ranges")
    elif os.path.isfile(os.path.join(d, "cut_list.json")):
        auto = _load(os.path.join(d, "cut_list.json")).get("keep_ranges")
    current = None
    if os.path.isfile(os.path.join(d, "cut_list.json")):
        current = _load(os.path.join(d, "cut_list.json")).get("keep_ranges")
    edits = _load(edits_path(d)) if os.path.isfile(edits_path(d)) else None
    return {"automatic_keep_ranges": auto, "current_keep_ranges": current, "edits": edits}


def edit_timeline(job, ops=None, keep_ranges=None, tenant="local", recut=True, rebuild_captions=True):
    """Apply manual timeline operations and optionally recut + rebuild captions."""
    d = job_dir(job, tenant)
    snapshot_automatic_cut(d)
    fps = fps_of(d)
    duration = source_duration(d)
    if keep_ranges is not None:
        keeps = keep_ranges
        ops = list(ops or []) + [{"op": "set_keep_ranges", "keep_ranges": keep_ranges}]
    else:
        keeps = load_keep_ranges(d)
        keeps = apply_ops(keeps, ops or [])
    keeps, kept_dur = normalize_keeps(keeps, duration, fps)
    save_edits(d, keeps, ops or [], kept_dur)

    cut_list = _load(os.path.join(d, "cut_list.json")) if os.path.isfile(os.path.join(d, "cut_list.json")) else {
        "fps": fps, "source_duration": duration, "decisions": {"remove_retakes": []}, "params": {},
    }
    cut_list["keep_ranges"] = keeps
    cut_list["kept_duration_expected"] = kept_dur
    cut_list["joins_new_time"] = [round(k["new_start"], 3) for k in keeps[1:]]
    cut_list["removals"] = removals_from_keeps(keeps, duration, fps)
    cut_list["manual_timeline"] = True
    # If a restored range covers a previously removed retake, stop dropping those words.
    _relax_retakes_for_restored(d, cut_list, keeps)
    _dump(os.path.join(d, "cut_list.json"), cut_list)
    _dump(os.path.join(d, "timeline.json"), {
        "mapping": keeps,
        "joins_new_time": cut_list["joins_new_time"],
        "note": "new_time mapped through the edited keep ranges; source times are video/presentation time",
        "manual_timeline": True,
    })

    result = {"keep_ranges": keeps, "kept_duration": kept_dur, "ops": ops or []}
    if recut:
        src = aligned_source(d)
        out = cut_output(d)
        before = md5(load_state(d)["source"])
        render_keeps(src, keeps, fps, out)
        # keep the legacy hard-link name in sync when present
        legacy_cut = os.path.join(d, "grok_bot_test_cut.mp4")
        if os.path.lexists(legacy_cut) and os.path.abspath(legacy_cut) != os.path.abspath(out):
            os.remove(legacy_cut)
            try:
                os.link(out, legacy_cut)
            except OSError:
                shutil.copy2(out, legacy_cut)
        result["cut_video"] = out
        result["audio"] = probe_audio(out)
        result["source_copy_unchanged"] = md5(load_state(d)["source"]) == before
    if rebuild_captions and recut:
        from . import pipeline
        try:
            result["captions"] = pipeline.build_captions(job, tenant)
        except ChitramError as e:
            # Captions may not exist yet; retiming stored groups is still useful.
            result["captions_rebuild_error"] = str(e)
            result["retimed_groups"] = _retime_existing_groups(d, keeps)
    elif not rebuild_captions:
        result["retimed_groups"] = _retime_existing_groups(d, keeps)
    st = load_state(d)
    st.setdefault("steps", {})["timeline_edit"] = {"kept_duration": kept_dur, "ranges": len(keeps)}
    save_state(d, st)
    return result


def _relax_retakes_for_restored(d, cut_list, keeps):
    decisions = cut_list.get("decisions") or {}
    repaired_path = os.path.join(d, "words_repaired_for_cut.json")
    if not os.path.isfile(repaired_path):
        return
    repaired = _load(repaired_path)
    kept_retakes = []
    still = []
    for r in decisions.get("remove_retakes", []):
        a, b = r["words"]
        starts = [repaired[i]["start"] for i in range(a, b + 1) if i < len(repaired)]
        if starts and all(map_source_time(t, keeps) is not None for t in starts):
            kept_retakes.append(r)
        else:
            still.append(r)
    if kept_retakes:
        decisions["remove_retakes"] = still
        decisions.setdefault("kept_repeats", [])
        for r in kept_retakes:
            decisions["kept_repeats"].append({
                "words": r["words"], "label": "restored_by_timeline",
                "reason": "manual timeline restore brought this section back",
            })
        cut_list["decisions"] = decisions
        dec_path = os.path.join(d, "decisions.json")
        if os.path.isfile(dec_path):
            _dump(dec_path, decisions)


def _retime_existing_groups(d, keeps):
    out = {}
    for v in ("romanized", "devanagari"):
        p = os.path.join(d, "captions-" + v, "groups.json")
        if not os.path.isfile(p):
            continue
        groups = _load(p)
        kept, dropped = retime_groups(groups, keeps)
        _dump(p, kept)
        out[v] = {"groups": len(kept), "dropped": dropped}
    return out
