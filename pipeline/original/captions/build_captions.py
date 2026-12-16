#!/usr/bin/env python3
"""Build the two caption preview compositions (Devanagari+English, romanized)."""
import json, os, re, html

BASE = "/workspace/video-editor/projects/grok-bot-test"
DEV_SRC = f"{BASE}/gemini/normalize-v2/transcript_normalization_raw.json"
ROM_SRC = f"{BASE}/captions/romanized/transcript_romanized_raw.json"
DUR = 392.23
W, H = 1280, 720

def strip_stops(s):
    return s.replace(".", "").replace("।", "").strip()

# ---- emphasis: brand names and a few key content words (from the curated captions_src.py idea)
BRANDS = {"mastercard", "visa", "unionpay", "paypal", "cybersource", "nic", "youtube", "facebook", "instagram"}
DEV_BRANDS = {"मास्टरकार्ड", "भिसा", "एनआईसी", "युनियन", "पेपल", "साइबरसोर्स"}
KEY_LATIN = {"pahilo", "patak", "gateway", "e-commerce"}
KEY_DEV = {"पहिलो", "पटक", "गेटवे"}

def norm(tok):
    return tok.strip(",?!;:\"'").lower()

def is_emph(tok, version):
    t = norm(tok)
    if t in BRANDS or t in KEY_LATIN:
        return True
    if version == "devanagari" and (tok.strip(",?!") in DEV_BRANDS or tok.strip(",?!") in KEY_DEV):
        return True
    return False

def script_of(tok):
    return "deva" if re.search(r"[\u0900-\u097F]", tok) else "latin"

def load(path, strip):
    d = json.load(open(path))
    out = []
    for w in d["words"]:
        t = w["word"] or ""
        if strip:
            t = strip_stops(t)
        out.append({"i": w["index"], "text": t, "start": float(w["start"]), "end": float(w["end"])})
    return out

def group_words(words, version):
    groups, cur = [], []
    def chars(g):
        return sum(len(x["text"]) + 1 for x in g)
    maxchars = 34 if version == "devanagari" else 38
    for k, w in enumerate(words):
        if not w["text"]:
            continue
        if cur:
            gap = w["start"] - cur[-1]["end"]
            prev = cur[-1]["text"]
            if (len(cur) >= 5 or chars(cur) + len(w["text"]) > maxchars or gap >= 0.45
                    or prev.endswith((",", "?", "!")) or (prev.endswith(("।", ".")))):
                groups.append(cur); cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    # merge orphan one-word groups into a neighbour when it stays short
    merged = []
    for g in groups:
        if merged and len(g) == 1 and len(merged[-1]) <= 5 and                 sum(len(x["text"]) + 1 for x in merged[-1] + g) <= maxchars + 8 and g[0]["start"] - merged[-1][-1]["end"] < 0.6:
            merged[-1].extend(g)
        else:
            merged.append(g)
    out = []
    for g in merged:
        if out and len(out[-1]) == 1 and len(g) <= 5 and                 sum(len(x["text"]) + 1 for x in out[-1] + g) <= maxchars + 8 and g[0]["start"] - out[-1][-1]["end"] < 0.6:
            out[-1] = out[-1] + g
        else:
            out.append(g)
    return out

def build(version, words, proj):
    groups = group_words(words, version)
    parts_html, js = [], []
    emph_count = 0
    meta = []
    for gi, g in enumerate(groups):
        g_start = max(0.0, g[0]["start"] - 0.04)
        if gi == 0:
            g_start = max(g_start, 0.1)
        nxt = groups[gi + 1][0]["start"] - 0.04 if gi + 1 < len(groups) else DUR
        g_end = min(g[-1]["end"] + 0.35, nxt, DUR)
        if g_end <= g_start + 0.1:
            g_end = min(g_start + 0.1, DUR)
        spans = []
        wi = 0
        for w in g:
            toks = w["text"].split()
            for ti, tok in enumerate(toks):
                sc = script_of(tok)
                emph = is_emph(tok, version)
                # 'union pay' split across tokens: emphasise 'pay' right after union(pay)
                if emph:
                    emph_count += 1
                if sc == "deva":
                    cls = "deva-hl" if emph else "deva"
                else:
                    # romanized: highlights EB Garamond Italic, rest Inter.
                    # Devanagari+English: English words Inter; highlighted English brands EB Garamond Italic.
                    cls = "hl-serif" if emph else "inter"
                wid = f"g{gi}w{wi}"
                spans.append(f'<span class="w {cls}" id="{wid}">{html.escape(tok)}</span>')
                appear = w["start"] if ti == 0 else w["start"]
                js.append(f'tl.set("#{wid}",{{display:"inline-block"}},{max(appear, g_start):.3f}); tl.fromTo("#{wid}",{{opacity:0,y:6}},{{opacity:1,y:0,duration:0.14,ease:"power2.out"}},{max(appear, g_start):.3f});')
                wi += 1
        gid = f"grp{gi}"
        parts_html.append(
            f'<div class="clip grp" id="{gid}" data-start="{g_start:.3f}" data-duration="{g_end - g_start:.3f}" data-track-index="2">'
            f'<div class="line" id="{gid}l">{"".join(spans)}</div></div>'
        )
        fade_at = max(g_start, g_end - 0.10)
        js.append(f'tl.to("#{gid}l",{{opacity:0,duration:0.10,ease:"power2.in"}},{fade_at:.3f});')
        js.append(f'tl.set("#{gid}l",{{opacity:0,visibility:"hidden"}},{g_end:.3f});')
        meta.append({"group": gi, "start": round(g_start, 3), "end": round(g_end, 3),
                     "text": " ".join(w["text"] for w in g)})
    doc = TEMPLATE.replace("{{GROUPS}}", "\n      ".join(parts_html)).replace("{{JS}}", "\n      ".join(js)) \
        .replace("{{DUR}}", f"{DUR}").replace("{{CID}}", f"captions-{version}")
    open(os.path.join(proj, "index.html"), "w").write(doc)
    json.dump(meta, open(os.path.join(proj, "groups.json"), "w"), ensure_ascii=False, indent=1)
    return len(groups), emph_count

TEMPLATE = """<!doctype html>
<html lang="ne" data-resolution="landscape">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1280, height=720" />
    <script src="assets/gsap.min.js"></script>
    <style>
      @font-face { font-family: "Inter"; src: url("assets/fonts/Inter.ttf") format("truetype"); font-weight: 100 900; font-style: normal; }
      @font-face { font-family: "EB Garamond"; src: url("assets/fonts/EBGaramond-Italic.ttf") format("truetype"); font-weight: 400 800; font-style: italic; }
      @font-face { font-family: "Noto Sans Devanagari"; src: url("assets/fonts/NotoSansDevanagari.ttf") format("truetype"); font-weight: 100 900; }
      @font-face { font-family: "Noto Serif Devanagari"; src: url("assets/fonts/NotoSerifDevanagari.ttf") format("truetype"); font-weight: 100 900; }
      * { margin: 0; padding: 0; box-sizing: border-box; }
      html, body { margin: 0; width: 1280px; height: 720px; overflow: hidden; background: #000; }
      #root { position: relative; width: 1280px; height: 720px; overflow: hidden; }
      #src { position: absolute; inset: 0; width: 1280px; height: 720px; object-fit: cover; z-index: 0; }
      #captions { position: absolute; inset: 0; z-index: 5; pointer-events: none; }
      .grp { position: absolute; left: 0; right: 0; top: 470px; height: 120px; display: flex; align-items: center; justify-content: center; }
      .line { display: flex; flex-wrap: nowrap; align-items: baseline; justify-content: center; gap: 0 0.30em;
              white-space: nowrap; overflow: visible; font-size: 46px; color: #fff; line-height: 1.25;
              text-shadow: 0 2px 6px rgba(0,0,0,0.75), 0 0 18px rgba(0,0,0,0.55), 0 1px 2px rgba(0,0,0,0.8);
              background: rgba(0,0,0,0.58); border-radius: 14px; padding: 4px 22px 8px; }
      .w { display: none; opacity: 0; }
      .inter { font-family: "Inter", sans-serif; font-weight: 350; font-style: normal; letter-spacing: -0.07em;
               font-variation-settings: "wght" 350, "opsz" 32; }
      .hl-serif { font-family: "EB Garamond", serif; font-style: italic; font-weight: 500; font-size: 1.22em;
                  font-variation-settings: "wght" 500; letter-spacing: 0; }
      .deva { font-family: "Noto Sans Devanagari", sans-serif; font-weight: 450; font-variation-settings: "wght" 450, "wdth" 100; }
      .deva-hl { font-family: "Noto Serif Devanagari", serif; font-weight: 600; font-size: 1.08em;
                 font-variation-settings: "wght" 600, "wdth" 100; }
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="{{CID}}" data-start="0" data-duration="{{DUR}}" data-width="1280" data-height="720">
      <video id="src" class="clip" src="assets/media/source.mp4" data-start="0" data-duration="{{DUR}}" data-track-index="0" data-has-audio="true" playsinline></video>
      <div id="captions" data-track-kind="captions">
      {{GROUPS}}
      </div>
    </div>
    <script>
      const tl = gsap.timeline({ paused: true });
      {{JS}}
      window.__timelines["{{CID}}"] = tl;
      tl.seek(0);
    </script>
  </body>
</html>
"""

if __name__ == "__main__":
    dev = load(DEV_SRC, strip=True)
    rom = load(ROM_SRC, strip=True)
    print("dev", build("devanagari", dev, f"{BASE}/captions/preview-devanagari"))
    print("rom", build("romanized", rom, f"{BASE}/captions/preview-romanized"))
    # punctuation check
    for name, ws in (("dev", dev), ("rom", rom)):
        print(name, "stops left:", [w["text"] for w in ws if "." in w["text"] or "।" in w["text"]])
