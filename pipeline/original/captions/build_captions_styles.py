#!/usr/bin/env python3
"""Build the two caption preview compositions with the Pill Karaoke catalog style.

Pill Karaoke (compositions/components/caption-pill-karaoke.html, installed with
'npx hyperframes add caption-pill-karaoke') builds its DOM by script from an embedded
TRANSCRIPT. Here its markup/CSS/animation are merged into the host composition, but the
caption groups and words are written into the HTML so they stay editable, and its default
variables (pill colours, colour fade, lead, end buffer) are kept.
"""
import json, os, re, html, importlib.util

BASE = "/workspace/video-editor/projects/grok-bot-test"
HERE = "/workspace/video-editor/projects/grok-bot-test/captions"
DEV_SRC = f"{HERE}/devanagari/transcript_devanagari_corrected.json"
ROM_SRC = f"{HERE}/romanized/transcript_romanized_corrected.json"
DUR = 65.266667

spec = importlib.util.spec_from_file_location("old", f"{HERE}/build_captions.py")
old = importlib.util.module_from_spec(spec); spec.loader.exec_module(old)

# Pill Karaoke defaults
COLOR_INACTIVE = "#A6A6A6"
COLOR_ACTIVE = "#000000"  # replaced per style in build()
COLOR_FADE_DURATION = 0.1
WORD_FADE_LEAD = 0.05
GROUP_END_BUFFER = 0.3

def build(version, words, proj, style):
    global ACTIVE
    COLOR_ACTIVE = {"stroke": "#000000", "orange": "#c2750a"}[style]
    groups = old.group_words(words, version)
    parts, js, meta = [], [], []
    for gi, g in enumerate(groups):
        g_start = max(0.0, g[0]["start"] - 0.04)
        if gi == 0:
            g_start = max(g_start, 0.1)
        nxt_start = groups[gi + 1][0]["start"] - 0.04 if gi + 1 < len(groups) else None
        # catalog: visible until min(next group start, group end + 0.3)
        eff_end = g[-1]["end"] + GROUP_END_BUFFER
        if nxt_start is not None:
            eff_end = min(nxt_start, eff_end)
            # never leave a hole shorter than the old hold if the next group is far? keep catalog rule
        g_end = min(eff_end, DUR)
        if g_end <= g_start + 0.05:
            g_end = g_start + 0.05
        spans, wi, word_times = [], 0, []
        for w in g:
            for tok in w["text"].split():
                sc = old.script_of(tok)
                emph = old.is_emph(tok, version)
                if sc == "deva":
                    cls = "deva deva-hl" if emph else "deva"
                elif version == "romanized" and emph:
                    cls = "hl-cormorant"
                else:
                    cls = "inter" + (" emph" if emph else "")
                wid = f"g{gi}w{wi}"
                spans.append(f'<span class="caption-word {cls}" id="{wid}">{html.escape(tok)}</span>')
                word_times.append((wid, w["start"]))
                wi += 1
        gid = f"grp{gi}"
        parts.append(
            f'<div class="clip grp caption-group" id="{gid}" data-start="{g_start:.3f}" data-duration="{g_end - g_start:.3f}" data-track-index="2">'
            f'<div class="caption-pill" id="{gid}p"><div class="caption-copy"><div class="caption-line" id="{gid}l">{"".join(spans)}</div></div></div></div>'
        )
        for k, (wid, ws) in enumerate(word_times):
            if k == 0:
                js.append(f'tl.set("#{wid}",{{color:"{COLOR_ACTIVE}"}},{g_start:.3f});')
                continue
            js.append(f'tl.set("#{wid}",{{color:"{COLOR_INACTIVE}"}},{g_start:.3f});')
            at = max(g_start, ws - WORD_FADE_LEAD)
            js.append(f'tl.to("#{wid}",{{color:"{COLOR_ACTIVE}",duration:{COLOR_FADE_DURATION},ease:"none"}},{at:.3f});')
        meta.append({"group": gi, "start": round(g_start, 3), "end": round(g_end, 3),
                     "text": " ".join(w["text"] for w in g),
                     "word_starts": [round(t, 3) for _, t in word_times]})
    doc = TEMPLATE.replace("{{GROUPS}}", "\n      ".join(parts)).replace("{{JS}}", "\n      ".join(js)) \
        .replace("{{DUR}}", f"{DUR}").replace("{{CID}}", f"captions-{version}")
    open(os.path.join(proj, "index.html"), "w").write(doc)
    json.dump(meta, open(os.path.join(proj, "groups.json"), "w"), ensure_ascii=False, indent=1)
    return len(groups)

TEMPLATE = """<!doctype html>
<html lang="ne" data-resolution="landscape">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1280, height=720" />
    <script src="assets/gsap.min.js"></script>
    <style>
      @font-face { font-family: "Inter"; src: url("assets/fonts/Inter.ttf") format("truetype"); font-weight: 100 900; font-style: normal; }
      @font-face { font-family: "Cormorant Garamond"; src: url("assets/fonts/CormorantGaramond-Italic.ttf") format("truetype"); font-weight: 300 700; font-style: italic; }
      @font-face { font-family: "Noto Sans Devanagari"; src: url("assets/fonts/NotoSansDevanagari.ttf") format("truetype"); font-weight: 100 900; }
      * { margin: 0; padding: 0; box-sizing: border-box; }
      html, body { margin: 0; width: 1280px; height: 720px; overflow: hidden; background: #000; }
      #root { position: relative; width: 1280px; height: 720px; overflow: hidden; }
      #src { position: absolute; inset: 0; width: 1280px; height: 720px; object-fit: cover; z-index: 0; }
      #captions { position: absolute; inset: 0; z-index: 5; pointer-events: none; }
      /* moved lower: top 540px (was 470px) on 1280x720 */
      .grp { position: absolute; left: 0; right: 0; top: 540px; height: 120px; display: flex; align-items: center; justify-content: center; }
      /* pill background removed: no fill, no shadow */
      .caption-pill { width: auto; max-width: 1060px; padding: 0; background: transparent; text-align: center; overflow: visible; }
      .caption-copy { display: flex; flex-direction: column; align-items: center; justify-content: center; width: 100%;
                      color: #a6a6a6; font-size: 20px; line-height: 1.2; white-space: nowrap; overflow: visible; }
      .caption-line { display: flex; align-items: baseline; justify-content: center; gap: 0 0.30em; white-space: nowrap; overflow: visible; }
      .caption-word { display: inline-block; color: #a6a6a6;
                      -webkit-text-stroke: 0.35px rgba(0, 0, 0, 0.55); paint-order: stroke fill; }
      .inter { font-family: "Inter", sans-serif; font-weight: 450; font-style: normal; letter-spacing: -0.03em;
               font-variation-settings: "wght" 450, "opsz" 32; }
      .hl-cormorant { font-family: "Cormorant Garamond", serif; font-style: italic; font-weight: 350; font-size: 1.2em;
                      font-variation-settings: "wght" 350; letter-spacing: -0.055em; }
      .deva { font-family: "Noto Sans Devanagari", sans-serif; font-weight: 350; font-style: normal; font-size: 0.95em;
              letter-spacing: -0.065em; font-variation-settings: "wght" 350, "wdth" 100; }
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
    dev = old.load(DEV_SRC, strip=True)
    rom = old.load(ROM_SRC, strip=True)
    for style in ("stroke", "orange"):
        print(style, "dev groups", build("devanagari", dev, f"{HERE}/preview-{style}-devanagari", style))
        print(style, "rom groups", build("romanized", rom, f"{HERE}/preview-{style}-romanized", style))
    for name, ws in (("dev", dev), ("rom", rom)):
        print(name, "stops left:", [w["text"] for w in ws if "." in w["text"] or "।" in w["text"]])
