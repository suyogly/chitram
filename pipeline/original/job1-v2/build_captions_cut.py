#!/usr/bin/env python3
"""Captions for the v2 cut (pause rule 1.5 s / 0.5 s air, retakes removed).

Keeps the locked look of captions/preview-25-fcbe11-3to4-* (same template, CSS, fonts, karaoke),
keeps the earlier caption grouping, and remaps every kept word onto the cut timeline.

Timing rules
- caption transcript times are on the audio sample timeline; + offset (0.125375 s) -> video timeline.
- word start -> cut timeline through the kept ranges.
- word end: Gemini ends run through pauses, so the end is clipped to the audio speech end of the
  word's speech segment (speech map), then mapped.
- words inside a removed retake / false start are dropped; a group that straddles a removal keeps
  only its kept words (regrouped to 3-4 words if that leaves an odd split).
- group appears 0.04 s before its first word (never before the cut-in after a removed opening take),
  stays until min(next group start - 0.04, last word end + 0.3). Across a shortened pause the
  previous group therefore stays through the kept air and the next group appears with its speech.
"""
import json, os, re, html, shutil, sys, importlib.util

BASE = "/workspace/video-editor/projects/grok-bot-test"
CAP = f"{BASE}/captions"
JOB = sys.argv[1] if len(sys.argv) > 1 else f"{BASE}/job1-v2"
CUT = f"{JOB}/grok_bot_test_cut.mp4"

spec = importlib.util.spec_from_file_location("b34", f"{CAP}/build_captions_3to4.py")
b34 = importlib.util.module_from_spec(spec); spec.loader.exec_module(b34)
st, old = b34.st, b34.old

probe = json.load(open(f"{JOB}/probe_and_offset.json"))
OFFSET = probe["transcript_time_shift_s"]
edl = json.load(open(f"{JOB}/cut_list.json"))
KEEPS = edl["keep_ranges"]
REMOVALS = edl["removals"]
DUR = round(KEEPS[-1]["new_end"], 6)
smap = json.load(open(f"{JOB}/speech_map.json"))
SEGS = smap["speech_segments"]
repaired = json.load(open(f"{JOB}/words_repaired_for_cut.json"))

removed_idx = set()
for r in edl["decisions"].get("remove_retakes", []):
    removed_idx.update(range(r["words"][0], r["words"][1] + 1))


def in_removed(t):
    return any(m["source_start"] - 1e-6 <= t < m["source_end"] - 1e-6 for m in REMOVALS)


def to_new(t):
    """map a kept source time (video timeline) to the cut timeline"""
    for k in KEEPS:
        if k["source_start"] - 1e-6 <= t <= k["source_end"] + 1e-6:
            return k["new_start"] + (t - k["source_start"])
    raise ValueError("time %.3f is inside a removed range" % t)


def map_end(t):
    """map an end time; if it falls in a removed range, clamp to the end of the kept range before it"""
    for k in KEEPS:
        if k["source_start"] - 1e-6 <= t <= k["source_end"] + 1e-6:
            return k["new_start"] + (t - k["source_start"])
    prev = [k for k in KEEPS if k["source_end"] <= t]
    return prev[-1]["new_end"] if prev else 0.0


def speech_end_for(i, st_video):
    seg = repaired[i]["speech_seg"]
    return SEGS[seg]["end"]


def load_words(path):
    d = json.load(open(path))
    out = []
    for w in d["words"]:
        i = w["index"]
        t = old.strip_stops(w["word"] or "")
        s = float(w["start"]) + OFFSET
        e = float(w["end"]) + OFFSET
        out.append({"i": i, "text": t, "start": s, "end": e, "orig": w.get("original", "")})
    return out


def remap(words):
    kept, dropped = [], []
    for w in words:
        if w["i"] in removed_idx or in_removed(w["start"]):
            dropped.append(w["i"]); continue
        se = speech_end_for(w["i"], w["start"])
        e_src = min(w["end"], max(se, w["start"] + 0.05))
        ns = to_new(w["start"])
        ne = map_end(e_src)
        # next word start also bounds the end
        ne = max(ne, ns + 0.05)
        kept.append(dict(w, src_start=w["start"], src_end=w["end"], speech_end=se, start=ns, end=ne))
    for a, b in zip(kept, kept[1:]):
        a["end"] = min(a["end"], max(b["start"], a["start"] + 0.05))
    return kept, dropped


def regroup_after_drop(groups_idx, kept_ids, version, kept_by_id):
    """groups_idx: list of token index lists from the earlier grouping. Drop removed tokens; if a group
    lost tokens and is left with < 3 displayed words, re-run the 3-4 word grouping on the affected
    neighbourhood (kept words only)."""
    out = []
    for g in groups_idx:
        kg = [i for i in g if i in kept_ids]
        out.append({"ids": kg, "changed": len(kg) != len(g), "orig": g})
    return out


def build(version, words_path, proj):
    words = load_words(words_path)
    kept, dropped = remap(words)
    kept_by_id = {w["i"]: w for w in kept}
    kept_ids = set(kept_by_id)
    # earlier grouping (on the uncut source, original timing) so the look/grouping stays the same
    src_groups = b34.group34(words, version)
    notes = []
    groups = []
    for g in src_groups:
        ids = [w["i"] for w in g]
        kg = [i for i in ids if i in kept_ids]
        if not kg:
            notes.append({"dropped_group": [kept_by_id.get(i, {}).get("text") for i in ids] or ids, "token_indices": ids})
            continue
        if len(kg) != len(ids):
            notes.append({"split_group": " ".join(w["text"] for w in g), "kept": " ".join(kept_by_id[i]["text"] for i in kg),
                          "removed": [i for i in ids if i not in kept_ids]})
        groups.append([kept_by_id[i] for i in kg])
    # rebalance short groups created by dropping removed words (same rules as the 3-4 word grouping)
    size = lambda g: sum(len(w["text"].split()) for w in g)
    changed = True
    while changed:
        changed = False
        for k, g in enumerate(groups):
            if size(g) >= 3:
                continue
            cands = []
            if k > 0 and size(groups[k - 1]) + size(g) <= 4 and g[0]["start"] - groups[k - 1][-1]["end"] < 0.6:
                cands.append(("prev", size(groups[k - 1]) + size(g)))
            if k + 1 < len(groups) and size(g) + size(groups[k + 1]) <= 4 and groups[k + 1][0]["start"] - g[-1]["end"] < 0.6:
                cands.append(("next", size(groups[k + 1]) + size(g)))
            if cands:
                cands.sort(key=lambda c: -c[1])
                if cands[0][0] == "prev":
                    groups[k - 1] = groups[k - 1] + g
                else:
                    groups[k + 1] = g + groups[k + 1]
                del groups[k]; changed = True
                notes.append({"rebalanced_short_group": " ".join(w["text"] for w in g)})
                break
    # if a short leftover cannot merge (pause too long), re-split it together with the previous group
    for k, g in enumerate(groups):
        if size(g) < 2 and k > 0:
            combo = groups[k - 1] + g
            if size(combo) <= 6:
                sub = b34.group34([dict(w) for w in combo], version)
                if all(size(x) >= 2 for x in sub):
                    notes.append({"resplit": " ".join(w["text"] for w in combo),
                                  "into": [" ".join(w["text"] for w in x) for x in sub]})
                    groups[k - 1:k + 1] = [[kept_by_id[w["i"]] for w in x] for x in sub]

    parts, js, meta = [], [], []
    ACTIVE = "#fcbe11"
    for gi, g in enumerate(groups):
        g_start = max(0.0, g[0]["start"] - 0.04)
        if gi == 0:
            g_start = max(0.0, g[0]["start"] - 0.04)
        nxt_start = groups[gi + 1][0]["start"] - 0.04 if gi + 1 < len(groups) else None
        # cut timeline: the previous group stays on screen through the pause (kept pauses can be up to
        # 1.5 s, shortened ones keep 0.5 s) until the next group appears 0.04 s before its first word
        eff_end = nxt_start if nxt_start is not None else g[-1]["end"] + st.GROUP_END_BUFFER
        g_end = min(eff_end, DUR)
        if g_end <= g_start + 0.05:
            g_end = g_start + 0.05
        spans, wi, word_times = [], 0, []
        for w in g:
            for tok in w["text"].split():
                sc = old.script_of(tok); emph = old.is_emph(tok, version)
                if sc == "deva": cls = "deva deva-hl" if emph else "deva"
                elif version == "romanized" and emph: cls = "hl-cormorant"
                else: cls = "inter" + (" emph" if emph else "")
                wid = f"g{gi}w{wi}"
                spans.append(f'<span class="caption-word {cls}" id="{wid}">{html.escape(tok)}</span>')
                word_times.append((wid, w["start"])); wi += 1
        gid = f"grp{gi}"
        parts.append(f'<div class="clip grp caption-group" id="{gid}" data-start="{g_start:.3f}" data-duration="{g_end - g_start:.3f}" data-track-index="2">'
                     f'<div class="caption-pill" id="{gid}p"><div class="caption-copy"><div class="caption-line" id="{gid}l">{"".join(spans)}</div></div></div></div>')
        for k, (wid, wstart) in enumerate(word_times):
            if k == 0:
                js.append(f'tl.set("#{wid}",{{color:"{ACTIVE}"}},{g_start:.3f});'); continue
            js.append(f'tl.set("#{wid}",{{color:"{st.COLOR_INACTIVE}"}},{g_start:.3f});')
            at = max(g_start, wstart - st.WORD_FADE_LEAD)
            js.append(f'tl.to("#{wid}",{{color:"{ACTIVE}",duration:{COLOR_FADE_DURATION_},ease:"none"}},{at:.3f});')
        meta.append({"group": gi, "start": round(g_start, 3), "end": round(g_end, 3),
                     "first_word_start": round(g[0]["start"], 3), "last_word_end": round(g[-1]["end"], 3),
                     "text": " ".join(w["text"] for w in g), "displayed_words": len(word_times),
                     "token_indices": [w["i"] for w in g],
                     "word_starts": [round(t, 3) for _, t in word_times],
                     "word_starts_source_video": [round(w["src_start"], 3) for w in g]})
    doc = st.TEMPLATE.replace("{{GROUPS}}", "\n      ".join(parts)).replace("{{JS}}", "\n      ".join(js)) \
        .replace("{{DUR}}", f"{DUR}").replace("{{CID}}", f"captions-{version}")
    doc = doc.replace("font-size: 20px;", "font-size: 25px;")
    open(os.path.join(proj, "index.html"), "w").write(doc)
    json.dump(meta, open(os.path.join(proj, "groups.json"), "w"), ensure_ascii=False, indent=1)
    json.dump({"dropped_token_indices": dropped, "notes": notes, "offset_added_s": OFFSET, "duration": DUR,
               "words": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in w.items()} for w in kept]},
              open(os.path.join(proj, "caption_remap.json"), "w"), ensure_ascii=False, indent=1)
    return meta, notes, dropped

COLOR_FADE_DURATION_ = st.COLOR_FADE_DURATION

if __name__ == "__main__":
    for version, src in (("romanized", f"{CAP}/romanized/transcript_romanized_corrected.json"),
                         ("devanagari", f"{CAP}/devanagari/transcript_devanagari_corrected.json")):
        proj = f"{JOB}/captions-{version}"
        if not os.path.exists(proj):
            shutil.copytree(f"{CAP}/preview-25-fcbe11-3to4-{version}", proj,
                            ignore=shutil.ignore_patterns("renders", "*.mp4", "*.mov"))
        os.makedirs(f"{proj}/assets/media", exist_ok=True)
        dst = f"{proj}/assets/media/source.mp4"
        if os.path.lexists(dst):
            os.remove(dst)
        shutil.copy2(CUT, dst)
        meta, notes, dropped = build(version, src, proj)
        from collections import Counter
        print(version, "groups", len(meta), "sizes", dict(sorted(Counter(m["displayed_words"] for m in meta).items())),
              "dropped", dropped)
        for n in notes: print("  ", n)
        for m in meta: print("   ", m["group"], m["start"], m["end"], m["first_word_start"], m["last_word_end"], m["text"])
