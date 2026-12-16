#!/usr/bin/env python3
"""25px, spoken #fcbe11, captions regrouped to 3-4 displayed words."""
import json, os, re, sys, shutil, importlib.util
HERE = "/workspace/video-editor/projects/grok-bot-test/captions"
spec = importlib.util.spec_from_file_location("st", f"{HERE}/build_captions_styles.py")
st = importlib.util.module_from_spec(spec); spec.loader.exec_module(st)
old = st.old

POST_ROM = {"ma","mai","ko","ka","ki","le","lai","bata","sanga","haru","haruko","harule","harulai","haruma","samma","dekhi","bhanda","pani","nai","dwara","bhitra","sita"}
POST_DEV = {"मा","मै","को","का","की","ले","लाई","बाट","सँग","हरू","हरूको","हरूले","हरूलाई","हरूमा","सम्म","देखि","भन्दा","पनि","नै","द्वारा","भित्र","सित"}
CONJ_ROM = {"ra","wa","wa,","athawa","tara","bhane","ki","jastai","bhanepachhi","tyasaile","yadi","aba","ani"}
CONJ_DEV = {"र","वा","अथवा","तर","भने","कि","जस्तै","भनेपछि","त्यसैले","यदि","अब","अनि"}

def n_disp(w): return len(w["text"].split())

GLUE = [("nic","asia"),("एनआइसी","एसिया"),("एनआइसि","एसिया"),("union","pay"),("युनियन","पे"),("technical","view"),("cyber","source"),("digital","first"),("facebook","page"),("youtube","channel")]
END_ROM = {"cha","chha","chu","ho","huncha","hunchha","sakinchha","sakincha","sakinecha","chhau","chhan","chhaina","chhainan","hunuhuncha","garnuhuncha","janechha","saknuhuncha","banaidinechha","sakinechha","hunecha","aunechu","paunechhau","gardachu","chahanchau","dhanyabad","namaskar"}
END_DEV = {"छ","छु","हो","हुन्छ","छौं","छन्","छैन","छैनन्","हुन्छ?","हुनुहुन्छ","गर्नुहुन्छ","जानेछ","सक्नुहुन्छ","बनाइदिनेछ","सकिनेछ","हुनेछ","आउनेछु","पाउनेछौं","गर्दछु","चाहन्छौं","धन्यवाद","नमस्कार"}
START_ROM = {"ra","wa","athawa","tara","bhane","jastai","bhanepachhi","tyasaile","yadi","aba","ani","tyahi","jasle","jaslai","pakkai","tyaskaranle"}
START_DEV = {"र","वा","अथवा","तर","भने","जस्तै","भनेपछि","त्यसैले","यदि","अब","अनि","त्यही","जसले","जसलाई","पक्कै","त्यसकारणले"}

def group34(words, version):
    post = POST_DEV if version == "devanagari" else POST_ROM
    ends = END_DEV if version == "devanagari" else END_ROM
    starts = START_DEV if version == "devanagari" else START_ROM
    ws = [w for w in words if w["text"]]
    # merge glued name pairs (NIC + Asia) into one unit so they never split across groups
    units = []
    k = 0
    while k < len(ws):
        w = ws[k]
        if k + 1 < len(ws):
            a = w["text"].split()[-1].lower().strip(",?!")
            b = ws[k+1]["text"].split()[0].lower().strip(",?!")
            if (a, b) in GLUE and not w["text"].endswith((",","?","!")):
                units.append({"text": w["text"] + " " + ws[k+1]["text"], "start": w["start"], "end": ws[k+1]["end"],
                              "i": w["i"], "parts": [w, ws[k+1]]})
                k += 2; continue
        units.append(dict(w, parts=[w]))
        k += 1
    # phrases: break before a pause >= 0.45s or after sentence punctuation
    phrases, cur = [], []
    for w in units:
        if cur and w["start"] - cur[-1]["end"] >= 0.45:
            phrases.append(cur); cur = []
        cur.append(w)
        if w["text"].rstrip().endswith((".", "?", "!")) or str(w.get("orig", "")).rstrip().endswith((".", "।")):
            phrases.append(cur); cur = []
    if cur: phrases.append(cur)

    def clean(t): return t.lower().strip(",?!")

    def split_phrase(ph):
        n = len(ph)
        cum = [0]
        for w in ph: cum.append(cum[-1] + n_disp(w))
        INF = 1e9
        best = [INF]*(n+1); back = [None]*(n+1); best[0] = 0
        for j in range(1, n+1):
            for i in range(j-1, -1, -1):
                size = cum[j]-cum[i]
                if size > 4: break
                if best[i] >= INF: continue
                c = {4: 0.0, 3: 0.3, 2: 3.0, 1: 8.0}[size]
                if j < n:
                    prev = clean(ph[j-1]["text"].split()[-1])
                    nxt = clean(ph[j]["text"].split()[0])
                    if nxt in post: c += 4.0
                    if prev in post: c -= 0.4
                    if prev in ends: c -= 2.0
                    elif ph[j-1]["text"].split()[-1] in ends: c -= 2.0
                    if nxt in starts: c -= 1.2
                    if prev in starts: c += 1.5
                    if ph[j]["start"] - ph[j-1]["end"] >= 0.25: c -= 0.5
                if best[i] + c < best[j]:
                    best[j] = best[i] + c; back[j] = i
        out, j = [], n
        while j > 0:
            i = back[j]; out.append(ph[i:j]); j = i
        return out[::-1]

    groups = []
    for ph in phrases:
        groups.extend(split_phrase(ph))
    size = lambda g: sum(n_disp(w) for w in g)
    # merge short groups (<3 displayed words) with a neighbour when the total stays <= 4,
    # even across a comma (list items), as long as there is no pause >= 0.6s
    changed = True
    while changed:
        changed = False
        for k, g in enumerate(groups):
            if size(g) >= 3: continue
            cands = []
            if k > 0:
                pg = groups[k-1]
                if size(pg) + size(g) <= 4 and g[0]["start"] - pg[-1]["end"] < 0.6:
                    cands.append(("prev", size(pg) + size(g)))
            if k + 1 < len(groups):
                ng = groups[k+1]
                if size(ng) + size(g) <= 4 and ng[0]["start"] - g[-1]["end"] < 0.6:
                    cands.append(("next", size(ng) + size(g)))
            if cands:
                cands.sort(key=lambda c: -c[1])
                if cands[0][0] == "prev": groups[k-1] = groups[k-1] + g
                else: groups[k+1] = g + groups[k+1]
                del groups[k]; changed = True; break
    # expand glued units back into their original tokens
    return [[p for u in g for p in u["parts"]] for g in groups]

def build(version, words, proj):
    groups = group34(words, version)
    parts, js, meta = [], [], []
    ACTIVE = "#fcbe11"
    for gi, g in enumerate(groups):
        g_start = max(0.0, g[0]["start"] - 0.04)
        if gi == 0: g_start = max(g_start, 0.1)
        nxt_start = groups[gi + 1][0]["start"] - 0.04 if gi + 1 < len(groups) else None
        eff_end = g[-1]["end"] + st.GROUP_END_BUFFER
        if nxt_start is not None: eff_end = min(nxt_start, eff_end)
        g_end = min(eff_end, st.DUR)
        if g_end <= g_start + 0.05: g_end = g_start + 0.05
        spans, wi, word_times = [], 0, []
        for w in g:
            for tok in w["text"].split():
                sc = old.script_of(tok); emph = old.is_emph(tok, version)
                if sc == "deva": cls = "deva deva-hl" if emph else "deva"
                elif version == "romanized" and emph: cls = "hl-cormorant"
                else: cls = "inter" + (" emph" if emph else "")
                wid = f"g{gi}w{wi}"
                spans.append(f'<span class="caption-word {cls}" id="{wid}">{st.html.escape(tok)}</span>')
                word_times.append((wid, w["start"])); wi += 1
        gid = f"grp{gi}"
        parts.append(f'<div class="clip grp caption-group" id="{gid}" data-start="{g_start:.3f}" data-duration="{g_end - g_start:.3f}" data-track-index="2">'
                     f'<div class="caption-pill" id="{gid}p"><div class="caption-copy"><div class="caption-line" id="{gid}l">{"".join(spans)}</div></div></div></div>')
        for k, (wid, wstart) in enumerate(word_times):
            if k == 0:
                js.append(f'tl.set("#{wid}",{{color:"{ACTIVE}"}},{g_start:.3f});'); continue
            js.append(f'tl.set("#{wid}",{{color:"{st.COLOR_INACTIVE}"}},{g_start:.3f});')
            at = max(g_start, wstart - st.WORD_FADE_LEAD)
            js.append(f'tl.to("#{wid}",{{color:"{ACTIVE}",duration:{st.COLOR_FADE_DURATION},ease:"none"}},{at:.3f});')
        meta.append({"group": gi, "start": round(g_start, 3), "end": round(g_end, 3),
                     "first_word_start": round(g[0]["start"], 3),
                     "text": " ".join(w["text"] for w in g), "displayed_words": len(word_times),
                     "token_indices": [w["i"] for w in g],
                     "word_starts": [round(t, 3) for _, t in word_times]})
    doc = st.TEMPLATE.replace("{{GROUPS}}", "\n      ".join(parts)).replace("{{JS}}", "\n      ".join(js)) \
        .replace("{{DUR}}", f"{st.DUR}").replace("{{CID}}", f"captions-{version}")
    doc = doc.replace("font-size: 20px;", "font-size: 25px;")
    open(os.path.join(proj, "index.html"), "w").write(doc)
    json.dump(meta, open(os.path.join(proj, "groups.json"), "w"), ensure_ascii=False, indent=1)
    return meta

if __name__ == "__main__":
    dev = old.load(st.DEV_SRC, strip=True); rom = old.load(st.ROM_SRC, strip=True)
    for version, words, src in (("devanagari", dev, "preview-size25-devanagari"), ("romanized", rom, "preview-size25-romanized")):
        proj = f"{HERE}/preview-25-fcbe11-3to4-{version}"
        if not os.path.exists(proj): shutil.copytree(f"{HERE}/{src}", proj)
        meta = build(version, words, proj)
        from collections import Counter
        c = Counter(m["displayed_words"] for m in meta)
        src_words = " ".join(w["text"] for w in words).split()
        out_words = " ".join(m["text"] for m in meta).split()
        print(version, "groups", len(meta), "sizes", dict(sorted(c.items())), "words identical:", src_words == out_words, len(src_words), len(out_words))
