#!/usr/bin/env python3
"""Job 1 cut mechanism: pauses + repetitive takes (Tier 1).

Run with the faster-whisper venv python (numpy + onnxruntime + silero_vad_v6.onnx):
  /workspace/video-editor/venvs/whisperx/bin/python /workspace/video-editor/cut/cut_video.py \
      --source VIDEO --transcript GEMINI.json [--romanized R.json] [--devanagari D.json] \
      --out OUTDIR [--decisions decisions.json]

Stages
  1. probe container, detect audio/video start offset (edit list), make an aligned working copy
  2. speech map: Silero VAD (min_silence 250 ms so 0.5 s gaps are visible) + 10 ms RMS edge refinement
  3. repair word boundaries for cutting only (word starts kept, ends clipped to speech)
  4. retake candidates: consecutive span similarity on romanized/normalized words
  5. apply decisions (retakes to remove, intentional repeats kept, flags)
  6. plan pauses on what remains, build EDL, snap to frames, render
All times written by this tool are on the aligned (presentation) timeline, i.e. video time.
"""
import argparse, json, os, shutil, subprocess, hashlib, wave, difflib, re
import numpy as np

SR = 16000
HOP = 160  # 10 ms


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("command failed: %s\n%s" % (" ".join(cmd), p.stderr[-3000:]))
    return p


def ffprobe_json(path):
    return json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path]).stdout)


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_wav(path):
    with wave.open(path) as w:
        sr, ch = w.getframerate(), w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != SR:
        raise SystemExit("expected %d Hz wav, got %d" % (SR, sr))
    return a


def rms_db(a):
    n = len(a) // HOP
    x = a[: n * HOP].reshape(n, HOP)
    return 20 * np.log10(np.sqrt((x ** 2).mean(axis=1)) + 1e-9)


# ---------------------------------------------------------------- stage 1
def probe_and_align(src, work):
    info = ffprobe_json(src)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    au = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    if au is None:
        raise SystemExit("no audio stream")
    vstart = float(v.get("start_time", 0) or 0)
    astart = float(au.get("start_time", 0) or 0)
    num, den = (int(x) for x in v["r_frame_rate"].split("/"))
    fps = num / den
    offset = astart - vstart  # >0: audio presentation starts later than video
    copy = os.path.join(work, "source_copy" + os.path.splitext(src)[1])
    if not os.path.exists(copy) or md5(copy) != md5(src):
        shutil.copy2(src, copy)
    aligned = os.path.join(work, "aligned_working.mov")
    # first_pts=0 makes the decoder honour a positive audio start offset by inserting leading silence
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", copy,
         "-af", "aresample=async=1:first_pts=0", "-c:v", "copy", "-c:a", "pcm_s24le", aligned])
    wav = os.path.join(work, "aligned_16k.wav")
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", aligned, "-vn", "-ac", "1", "-ar", str(SR), wav])
    raw_wav = os.path.join(work, "sample_timeline_16k.wav")
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", copy, "-vn", "-ac", "1", "-ar", str(SR), raw_wav])
    # measure the shift actually applied, by cross-correlation
    A, B = load_wav(wav), load_wav(raw_wav)
    best = (0, -2.0)
    maxlag = int(0.6 * SR)
    seg_b = B[SR * 2: SR * 20] if len(B) > SR * 20 else B[SR: len(B) // 2]
    base = SR * 2 if len(B) > SR * 20 else SR
    for lag in range(-maxlag, maxlag + 1, 4):
        s = base + lag
        if s < 0 or s + len(seg_b) > len(A):
            continue
        c = float(np.corrcoef(A[s: s + len(seg_b)], seg_b)[0, 1])
        if c > best[1]:
            best = (lag, c)
    measured = best[0] / SR
    ai = ffprobe_json(aligned)
    a_st = next(s for s in ai["streams"] if s["codec_type"] == "audio")
    return {
        "source": src, "source_md5": md5(src), "copy": copy,
        "video_start": vstart, "audio_start": astart, "audio_offset_vs_video_s": round(offset, 6),
        "measured_shift_applied_s": round(measured, 4), "measured_shift_corr": round(best[1], 5),
        "fps": fps, "width": v["width"], "height": v["height"],
        "video_duration": float(v.get("duration", info["format"]["duration"])),
        "container_duration": float(info["format"]["duration"]),
        "aligned_working": aligned, "aligned_audio_start": float(a_st.get("start_time", 0) or 0),
        "aligned_16k": wav,
        "transcript_time_shift_s": round(offset, 6),
        "note": "A transcript made from audio extracted without the container offset is on the audio sample timeline; "
                "adding audio_offset_vs_video_s puts it on the video/presentation timeline.",
    }


# ---------------------------------------------------------------- stage 2
def speech_map(wav, min_silence_ms=250, threshold=0.5):
    from faster_whisper.vad import get_speech_timestamps, VadOptions
    a = load_wav(wav)
    dur = len(a) / SR
    opts = VadOptions(threshold=threshold, min_silence_duration_ms=min_silence_ms, speech_pad_ms=0,
                      min_speech_duration_ms=0)
    ts = get_speech_timestamps(a, opts)
    raw = [(t["start"] / SR, t["end"] / SR) for t in ts]
    db = rms_db(a)
    floor = float(np.percentile(db, 10))
    speech_level = float(np.percentile(db, 90))
    edge_thr = min(floor + 0.35 * (speech_level - floor), floor + 15.0)
    act = db > edge_thr

    def refine_start(s):
        lo = max(0, int((s - 0.12) * 100)); hi = min(len(db) - 1, int((s + 0.12) * 100))
        for i in range(lo, hi + 1):
            if act[i] and (i == 0 or not act[i - 1]):
                return i / 100.0
        return s

    def refine_end(e):
        # VAD end lags the true end (it waits for min silence); walk back to the last active frame
        lo = max(0, int((e - 0.40) * 100)); hi = min(len(db) - 1, int((e + 0.06) * 100))
        last = None
        for i in range(lo, hi + 1):
            if act[i]:
                last = i
        return (last + 1) / 100.0 if last is not None else e

    segs = []
    for s, e in raw:
        rs, re_ = refine_start(s), refine_end(e)
        if re_ <= rs:
            rs, re_ = s, e
        segs.append({"vad_start": round(s, 3), "vad_end": round(e, 3), "start": round(rs, 3), "end": round(re_, 3)})
    merged = []
    for sg in segs:
        if merged and sg["start"] - merged[-1]["end"] < 0.06:
            merged[-1]["end"] = max(merged[-1]["end"], sg["end"])
            merged[-1]["vad_end"] = sg["vad_end"]
        else:
            merged.append(dict(sg))
    gaps = []
    prev = 0.0
    for i, sg in enumerate(merged):
        gaps.append({"start": round(prev, 3), "end": sg["start"], "dur": round(sg["start"] - prev, 3),
                     "kind": "lead_in" if i == 0 else "internal"})
        prev = sg["end"]
    gaps.append({"start": round(prev, 3), "end": round(dur, 3), "dur": round(dur - prev, 3), "kind": "tail"})
    big = [g for g in gaps if g["dur"] >= 0.5]
    return {
        "duration": round(dur, 3),
        "vad": {"threshold": threshold, "min_silence_duration_ms": min_silence_ms, "speech_pad_ms": 0},
        "rms": {"noise_floor_db": round(floor, 1), "speech_level_p90_db": round(speech_level, 1),
                "edge_threshold_db": round(edge_thr, 1)},
        "speech_segments": merged, "gaps": gaps,
        "gaps_ge_0_5": {"count": len(big), "total_s": round(sum(g["dur"] for g in big), 3),
                        "internal_count": len([g for g in big if g["kind"] == "internal"]),
                        "internal_total_s": round(sum(g["dur"] for g in big if g["kind"] == "internal"), 3)},
    }, db


# ---------------------------------------------------------------- stage 3
def repair_words(words, shift, segs):
    out = []
    S = [(s["start"], s["end"]) for s in segs]
    for i, w in enumerate(words):
        st = float(w["start"]) + shift
        en = float(w["end"]) + shift
        seg_idx = None
        for k, (a, b) in enumerate(S):
            if a - 0.15 <= st <= b + 0.05:
                seg_idx = k
                break
        if seg_idx is None:
            nxt = [k for k, (a, b) in enumerate(S) if a > st]
            seg_idx = nxt[0] if nxt else len(S) - 1
        a, b = S[seg_idx]
        rst = st if st >= a - 0.15 else a
        nxt_start = float(words[i + 1]["start"]) + shift if i + 1 < len(words) else None
        rend = min(en, b + 0.05)
        if nxt_start is not None:
            rend = min(rend, max(nxt_start, rst + 0.05))
        rend = max(rend, rst + 0.05)
        out.append({"index": i, "start": round(st, 3), "end_gemini": round(en, 3),
                    "cut_start": round(rst, 3), "cut_end": round(rend, 3), "speech_seg": seg_idx})
    return out


# ---------------------------------------------------------------- stage 4
def norm_tok(w):
    return re.sub(r"[^\w']", "", w.lower()).strip()


def retake_candidates(tokens, repaired, lookahead_phrases=3):
    n = len(tokens)
    seg_of = [r["speech_seg"] for r in repaired]
    hits = []
    for i in range(n):
        for L in range(2, 10):
            if i + L > n:
                break
            A = tokens[i:i + L]
            for j in range(i + L, min(n, i + L + 14)):
                if seg_of[j] - seg_of[i + L - 1] > lookahead_phrases:
                    break
                for L2 in range(max(2, L - 2), L + 3):
                    if j + L2 > n:
                        continue
                    B = tokens[j:j + L2]
                    sm = difflib.SequenceMatcher(None, " ".join(A), " ".join(B)).ratio()
                    if sm >= 0.8 and len(set(A) & set(B)) >= 2:
                        hits.append({"similarity": round(sm, 3), "a": [i, i + L], "b": [j, j + L2],
                                     "a_text": " ".join(A), "b_text": " ".join(B)})
    hits.sort(key=lambda h: (h["a"][0], h["b"][0]))
    groups = []
    for h in hits:
        placed = False
        for g in groups:
            if h["a"][0] < g["span_end"] and h["b"][0] <= g["span_end"] + 2:
                g["hits"].append(h)
                g["span_end"] = max(g["span_end"], h["b"][1])
                placed = True
                break
        if not placed:
            groups.append({"span_start": h["a"][0], "span_end": h["b"][1], "hits": [h]})
    cands = []
    for k, g in enumerate(groups):
        exact = [h for h in g["hits"] if h["similarity"] >= 0.95]
        pool = exact if exact else g["hits"]
        best = max(pool, key=lambda h: (h["a"][1] - h["a"][0], h["similarity"]))
        a0, a1 = best["a"]
        b0, b1 = best["b"]
        # extend the first span backwards over a filler/restart word that directly precedes it
        # if the second span is preceded by the same words shifted (e.g. "like I am..." vs "I am...")
        cands.append({
            "id": k, "best_match": best, "n_hits": len(g["hits"]),
            "first_span_words": [a0, a1], "second_span_words": [b0, b1],
            "between_words": list(range(a1, b0)),
            "first_span_time": [repaired[a0]["cut_start"], repaired[a1 - 1]["cut_end"]],
            "second_span_time": [repaired[b0]["cut_start"], repaired[b1 - 1]["cut_end"]],
            "context": " ".join(tokens[max(0, a0 - 4):min(n, b1 + 4)]),
        })
    stut = [{"index": i, "word": tokens[i], "time": repaired[i]["cut_start"]}
            for i in range(1, n) if tokens[i] and tokens[i] == tokens[i - 1]]
    return cands, stut


# ---------------------------------------------------------------- stage 5/6
def build_edl(args, probe, smap, words, repaired, decisions, db):
    fps = probe["fps"]
    dur = probe["video_duration"]
    segs = smap["speech_segments"]
    pad_after, pad_before = args.pad_after, args.pad_before
    removals = []

    def quiet_near(lo, hi):
        lo_i = max(0, int(lo * 100)); hi_i = min(len(db) - 1, int(hi * 100))
        if hi_i <= lo_i:
            return max(lo, 0.0)
        k = lo_i + int(np.argmin(db[lo_i:hi_i + 1]))
        return k / 100.0

    # v2: retakes are removed tightly (only the discarded take plus a small margin inside the
    # neighbouring silence). The silence that surrounded the retake is then judged by the normal
    # pause rule on the silence that really remains in the output.
    margin = args.retake_margin
    retaken_words = set()
    for r in decisions.get("remove_retakes", []):
        w0, w1 = r["words"]
        on0 = repaired[w0]["cut_start"]
        if w0 == 0:
            st = 0.0
        else:
            prev_seg_end = max([sg["end"] for sg in segs if sg["end"] <= on0 + 0.01] or [0.0])
            st = max(on0 - margin, prev_seg_end + 0.02)
            st = min(st, on0 - 0.02)
        off1 = repaired[w1]["cut_end"]
        seg_end = max([sg["end"] for sg in segs if sg["start"] - 0.05 <= repaired[w1]["start"] <= sg["end"] + 0.05] or [off1])
        # Only carry the removal on to the end of the speech segment when no later word
        # starts inside that segment. When the discarded take ends mid-segment (the
        # speaker kept talking), extending to the segment end deleted the kept words
        # that followed it.
        nxt_word_start = repaired[w1 + 1]["cut_start"] if w1 + 1 < len(repaired) else None
        if nxt_word_start is None or nxt_word_start >= seg_end - 0.05:
            off1 = max(off1, seg_end)
        if w1 + 1 < len(words):
            nxt = repaired[w1 + 1]["cut_start"]
            nxt_seg = min([sg["start"] for sg in segs if sg["start"] >= off1 - 0.01] or [nxt])
            limit = min(nxt, nxt_seg)
            en = min(off1 + margin, limit - 0.02)
            en = max(en, off1 + 0.02)
            if en > limit:
                # the next kept word starts right after the discarded take: never let the
                # removal reach its start, or that word is dropped from the captions
                en = max(off1, limit)
        else:
            en = dur
        removals.append({"start": st, "end": en, "kind": r.get("label", "retake"), "reason": r["reason"],
                         "words": list(range(w0, w1 + 1)), "review": r.get("review", False)})
        retaken_words.update(range(w0, w1 + 1))

    def removed_len(t0, t1):
        # union of the removals inside [t0, t1]: overlapping retake removals (an
        # opening removal that contains smaller ones) must not be counted twice
        spans = sorted((max(t0, rm["start"]), min(t1, rm["end"])) for rm in removals)
        tot, cur0, cur1 = 0.0, None, None
        for a, b in spans:
            if b <= a:
                continue
            if cur1 is None or a > cur1:
                if cur1 is not None:
                    tot += cur1 - cur0
                cur0, cur1 = a, b
            else:
                cur1 = max(cur1, b)
        if cur1 is not None:
            tot += cur1 - cur0
        return tot

    def fully_removed(t0, t1):
        return any(t0 >= rm["start"] - 1e-6 and t1 <= rm["end"] + 1e-6 for rm in removals)

    kept_speech = [dict(sg) for sg in segs if not fully_removed(sg["start"], sg["end"])]
    for sg in kept_speech:
        for rm in removals:
            if rm["start"] <= sg["start"] < rm["end"] < sg["end"]:
                sg["start"] = rm["end"]
            if sg["start"] < rm["start"] < sg["end"] <= rm["end"]:
                sg["end"] = rm["start"]
    for i, rp in enumerate(repaired):
        if i in retaken_words:
            continue
        st = rp["start"]
        if any(rm["start"] <= st <= rm["end"] for rm in removals):
            continue
        if not any(sg["start"] - 0.05 <= st <= sg["end"] + 0.05 for sg in kept_speech):
            kept_speech.append({"start": round(st, 3), "end": round(rp["cut_end"], 3), "anchored_by_word": i})
    kept_speech.sort(key=lambda s: s["start"])
    merged = []
    for sg in kept_speech:
        if merged and sg["start"] <= merged[-1]["end"] + 0.02:
            merged[-1] = dict(merged[-1])
            merged[-1]["end"] = max(merged[-1]["end"], sg["end"])
        else:
            merged.append(dict(sg))
    kept_speech = merged

    _floor = float(np.percentile(db, 10)); _sp = float(np.percentile(db, 90))
    quiet_db = min(_floor + 0.35 * (_sp - _floor), _floor + 15.0)
    protected = decisions.get("protected_pauses", [])
    thr = args.pause_threshold
    pause_log = []
    for k in range(len(kept_speech) + 1):
        if k == 0:
            g0, g1, kind = 0.0, kept_speech[0]["start"], "lead_in"
        elif k == len(kept_speech):
            g0, g1, kind = kept_speech[-1]["end"], dur, "tail"
        else:
            g0, g1, kind = kept_speech[k - 1]["end"], kept_speech[k]["start"], "internal"
        gap = g1 - g0
        already = removed_len(g0, g1)
        remaining = gap - already  # silence that would remain in the output
        retake_here = [rm for rm in removals if rm["start"] < g1 and rm["end"] > g0 and rm["kind"] != "pause"]
        entry = {"kind": kind, "gap_start": round(g0, 3), "gap_end": round(g1, 3), "gap_dur": round(gap, 3),
                 "removed_by_retake_s": round(already, 3), "remaining_silence_s": round(remaining, 3),
                 "next_to_retake": bool(retake_here)}
        if kind == "lead_in":
            if retake_here:
                if remaining > thr and remaining > args.edge_keep_retake:
                    cs = max(retake_here[-1]["end"], 0.0)
                    ce = g1 - args.edge_keep_retake
                    if ce > cs + 0.01:
                        removals.append({"start": cs, "end": ce, "kind": "lead_in",
                                         "reason": "opening after removed false start: %.2fs remaining silence > %.2fs, kept %.2fs before first kept speech"
                                                   % (remaining, thr, args.edge_keep_retake)})
                        entry["action"] = "shorten"
                        entry["kept_air_s"] = round(args.edge_keep_retake, 3)
                    else:
                        entry["action"] = "keep"
                else:
                    entry["action"] = "keep (remaining silence <= threshold)"
                    entry["kept_air_s"] = round(remaining, 3)
            elif gap > args.edge_keep:
                removals.append({"start": 0.0, "end": g1 - args.edge_keep, "kind": "lead_in",
                                 "reason": "lead-in %.2fs trimmed to %.2fs before first kept speech" % (gap, args.edge_keep)})
                entry["action"] = "trim"
            else:
                entry["action"] = "keep"
        elif kind == "tail":
            if gap > thr:
                removals.append({"start": g0 + args.edge_keep, "end": dur, "kind": "tail",
                                 "reason": "tail %.2fs > %.2fs trimmed to %.2fs after last speech" % (gap, thr, args.edge_keep)})
                entry["action"] = "trim"
            else:
                entry["action"] = "keep (<= threshold)"
                entry["kept_air_s"] = round(gap, 3)
        elif remaining > thr:
            prot = [p for p in protected if p["start"] < g1 and p["end"] > g0]
            if prot:
                entry["action"] = "protected"
                entry["note"] = prot[0].get("reason", "")
            else:
                # v2: exact air. cs = pad_after after the outgoing speech edge, ce = pad_before before the
                # incoming speech edge (edges from Silero + RMS). Only move a point if it is not in silence,
                # and then only to the nearest quiet 10 ms within 30 ms, so the kept air stays ~0.5 s.
                cs = g0 + pad_after
                ce = g1 - pad_before
                if db[min(len(db) - 1, int(cs * 100))] > quiet_db:
                    cs = quiet_near(cs - 0.03, cs + 0.03)
                if db[min(len(db) - 1, int(ce * 100))] > quiet_db:
                    ce = quiet_near(ce - 0.03, ce + 0.03)
                cs = max(cs, g0 + 0.04)
                ce = min(ce, g1 - 0.03)
                if ce - cs > 0.05:
                    removals.append({"start": cs, "end": ce, "kind": "pause",
                                     "reason": "silence %.2fs > %.2fs shortened, leaving %.2fs after outgoing speech and %.2fs before incoming speech (%.2fs air)%s"
                                               % (remaining, thr, cs - g0, g1 - ce, (cs - g0) + (g1 - ce),
                                                  "; spans a removed retake" if retake_here else "")})
                    entry["action"] = "shorten"
                    entry["cut"] = [round(cs, 3), round(ce, 3)]
                    entry["kept_after_s"] = round(cs - g0, 3)
                    entry["kept_before_s"] = round(g1 - ce, 3)
                    entry["kept_air_s"] = round((cs - g0) + (g1 - ce), 3)
                else:
                    entry["action"] = "keep"
        else:
            entry["action"] = "keep (<= threshold)"
            entry["kept_air_s"] = round(remaining, 3)
        pause_log.append(entry)

    removals.sort(key=lambda r: r["start"])
    merged_r = []
    for rm in removals:
        rm = dict(rm)
        if merged_r and rm["start"] <= merged_r[-1]["end"] + 0.5 / fps:
            m = merged_r[-1]
            m["end"] = max(m["end"], rm["end"])
            m["parts"].append(rm)
        else:
            rm["parts"] = [dict(rm)]
            merged_r.append(rm)
    nframes = int(round(dur * fps))
    for m in merged_r:
        m["start_frame"] = int(round(m["start"] * fps)) if m["start"] > 0 else 0
        m["end_frame"] = int(round(m["end"] * fps)) if m["end"] < dur - 1e-6 else nframes
        m["start"] = round(m["start_frame"] / fps, 4)
        m["end"] = round(m["end_frame"] / fps, 4)
    merged_r = [m for m in merged_r if m["end_frame"] > m["start_frame"]]
    # Frame rounding can push a retake removal's end a few ms past the start of the
    # next kept word, and the caption step then drops that word. Pull such an end
    # back to the frame at or before that word start.
    import math
    for m in merged_r:
        if not any(p.get("kind") not in ("pause", "lead_in", "tail") for p in m["parts"]):
            continue
        for i, rp in enumerate(repaired):
            if i in retaken_words:
                continue
            ws = rp["start"]
            if m["start"] < ws < m["end"] - 1e-6:
                f = int(math.floor(ws * fps + 1e-6))
                if f > m["start_frame"]:
                    m["end_frame"] = f
                    m["end"] = round(f / fps, 4)
    keeps = []
    cur = 0
    for m in merged_r:
        if m["start_frame"] > cur:
            keeps.append((cur, m["start_frame"]))
        cur = max(cur, m["end_frame"])
    if cur < nframes:
        keeps.append((cur, nframes))
    return merged_r, keeps, pause_log, kept_speech, nframes


def render(aligned, keeps, fps, out, fade=0.03):
    parts = []
    n = len(keeps)
    for i, (f0, f1) in enumerate(keeps):
        s, e = f0 / fps, f1 / fps
        d = e - s
        parts.append("[0:v]trim=start_frame=%d:end_frame=%d,setpts=PTS-STARTPTS[v%d]" % (f0, f1, i))
        af = "[0:a]atrim=start=%.6f:end=%.6f,asetpts=PTS-STARTPTS" % (s, e)
        fd = min(fade, d / 3)
        if i > 0:
            af += ",afade=t=in:st=0:d=%.3f" % fd
        if i < n - 1:
            af += ",afade=t=out:st=%.3f:d=%.3f" % (max(0.0, d - fd), fd)
        parts.append(af + "[a%d]" % i)
    cc = "".join("[v%d][a%d]" % (i, i) for i in range(n)) + "concat=n=%d:v=1:a=1[v][a]" % n
    fc = ";".join(parts + [cc])
    run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", aligned, "-filter_complex", fc,
         "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
         "-r", "%g" % fps, "-c:a", "aac", "-profile:a", "aac_low", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-disposition:a:0", "default", "-movflags", "+faststart", out])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--transcript", required=True)
    ap.add_argument("--romanized")
    ap.add_argument("--devanagari")
    ap.add_argument("--out", required=True)
    ap.add_argument("--decisions")
    ap.add_argument("--name", default=None)
    ap.add_argument("--pause-threshold", type=float, default=1.5)
    ap.add_argument("--pad-after", type=float, default=0.40)
    ap.add_argument("--pad-before", type=float, default=0.10)
    ap.add_argument("--edge-keep", type=float, default=0.2)
    ap.add_argument("--edge-keep-retake", type=float, default=0.5)
    ap.add_argument("--retake-margin", type=float, default=0.08)
    ap.add_argument("--min-silence-ms", type=int, default=250)
    ap.add_argument("--no-render", action="store_true")
    args = ap.parse_args()

    out = os.path.abspath(args.out)
    work = os.path.join(out, "work")
    os.makedirs(work, exist_ok=True)
    name = args.name or os.path.splitext(os.path.basename(args.source))[0]

    probe = probe_and_align(os.path.abspath(args.source), work)
    json.dump(probe, open(os.path.join(out, "probe_and_offset.json"), "w"), indent=1)
    smap, db = speech_map(probe["aligned_16k"], args.min_silence_ms)
    json.dump(smap, open(os.path.join(out, "speech_map.json"), "w"), indent=1)

    gw = json.load(open(args.transcript))["words"]
    rom = json.load(open(args.romanized))["words"] if args.romanized else None
    dev = json.load(open(args.devanagari))["words"] if args.devanagari else None
    tokens = [norm_tok((rom[i]["word"] if rom else gw[i]["word"])) for i in range(len(gw))]
    shift = probe["transcript_time_shift_s"]
    repaired = repair_words(gw, shift, smap["speech_segments"])
    for i, rp in enumerate(repaired):
        rp["word"] = gw[i]["word"]
        rp["romanized"] = rom[i]["word"] if rom else None
        rp["devanagari"] = dev[i]["word"] if dev else None
    json.dump(repaired, open(os.path.join(out, "words_repaired_for_cut.json"), "w"), indent=1, ensure_ascii=False)

    cands, stut = retake_candidates(tokens, repaired)
    json.dump({"candidates": cands, "immediate_word_repetitions_flag_only": stut},
              open(os.path.join(out, "retake_candidates.json"), "w"), indent=1, ensure_ascii=False)
    print("speech segments %d; gaps>=0.5s %s" % (len(smap["speech_segments"]), smap["gaps_ge_0_5"]))
    print("retake candidates: %d; immediate repetitions: %s" % (len(cands), stut))
    for c in cands:
        b = c["best_match"]
        print("  cand %d: %s '%s' %s -> %s '%s' %s sim %s | ctx: %s" % (
            c["id"], c["first_span_words"], b["a_text"], c["first_span_time"],
            c["second_span_words"], b["b_text"], c["second_span_time"], b["similarity"], c["context"]))
    if not args.decisions:
        print("No --decisions given: wrote candidates only. Review retake_candidates.json and supply decisions.")
        return
    decisions = json.load(open(args.decisions))
    removals, keeps, pause_log, kept_speech, nframes = build_edl(args, probe, smap, gw, repaired, decisions, db)
    fps = probe["fps"]

    def words_in(s, e):
        return [i for i, rp in enumerate(repaired) if s - 0.03 <= rp["start"] < e - 0.02]

    cut_list = []
    for k, m in enumerate(removals):
        wi = words_in(m["start"], m["end"])
        cut_list.append({
            "id": k, "source_start": m["start"], "source_end": m["end"], "duration": round(m["end"] - m["start"], 3),
            "start_frame": m["start_frame"], "end_frame": m["end_frame"],
            "kinds": sorted(set(p["kind"] for p in m["parts"])),
            "reasons": [p["reason"] for p in m["parts"]],
            "word_indices": wi, "words_original": " ".join(gw[i]["word"] for i in wi),
            "words_romanized": " ".join((rom[i]["word"] if rom else gw[i]["word"]) for i in wi),
            "review": any(p.get("review") for p in m["parts"]),
        })
    timeline = []
    t = 0.0
    for f0, f1 in keeps:
        d = (f1 - f0) / fps
        timeline.append({"new_start": round(t, 4), "new_end": round(t + d, 4), "source_start": round(f0 / fps, 4),
                         "source_end": round(f1 / fps, 4), "start_frame": f0, "end_frame": f1})
        t += d
    joins = [round(timeline[i]["new_start"], 3) for i in range(1, len(timeline))]
    edl = {"source": probe["source"], "timeline": "aligned presentation timeline (video time)", "fps": fps,
           "source_duration": probe["video_duration"], "kept_duration_expected": round(t, 3),
           "params": {"pause_threshold": args.pause_threshold, "pad_after": args.pad_after,
                      "pad_before": args.pad_before, "edge_keep": args.edge_keep, "audio_fade_s": 0.03,
                      "min_silence_ms": args.min_silence_ms},
           "keep_ranges": timeline, "removals": cut_list, "joins_new_time": joins,
           "pause_log": pause_log, "kept_speech": kept_speech, "decisions": decisions}
    json.dump(edl, open(os.path.join(out, "cut_list.json"), "w"), indent=1, ensure_ascii=False)
    json.dump({"mapping": timeline, "joins_new_time": joins,
               "note": "new_time = source_time - removed time before it; source times are video/presentation time"},
              open(os.path.join(out, "timeline.json"), "w"), indent=1)
    if not args.no_render:
        vid = os.path.join(out, name + "_cut.mp4")
        render(probe["aligned_working"], keeps, fps, vid)
        print("rendered", vid)
    print("kept %d ranges, removed %d; expected duration %.3fs" % (len(keeps), len(cut_list), t))


if __name__ == "__main__":
    main()
