"""Caption text edits, drag position, per-caption style, typography, transitions.

Edits are stored on the job and applied after the approved caption builder, so
the default path (no edits) leaves the approved HTML unchanged.
"""
import html
import json
import os
import re

from . import graphemes, style as stylemod
from .pipeline import ChitramError, VERSIONS, job_dir, load_state, save_state


def edits_path(d):
    return os.path.join(d, "caption_edits.json")


def load_edits(d):
    p = edits_path(d)
    if not os.path.isfile(p):
        return {v: [] for v in VERSIONS}
    data = json.load(open(p, encoding="utf-8"))
    for v in VERSIONS:
        data.setdefault(v, [])
    return data


def save_edits(d, data):
    json.dump(data, open(edits_path(d), "w", encoding="utf-8"), indent=1, ensure_ascii=False)


def _strip_stops(s):
    return (s or "").replace(".", "").replace("\u0964", "").strip()


def edit_caption_text(job, version, text, tenant="local", group=None, token_index=None, word=None):
    """Edit caption text for one version. The other version is left unchanged."""
    if version not in VERSIONS:
        raise ChitramError("version must be romanized or devanagari")
    d = job_dir(job, tenant)
    text = _strip_stops(text)
    if not text:
        raise ChitramError("caption text cannot be empty after stripping stops")
    edits = load_edits(d)
    entry = {"after": text}
    if token_index is not None:
        entry["token_index"] = int(token_index)
        _apply_token_edit_to_transcript(d, version, int(token_index), text)
    if group is not None:
        entry["group"] = int(group)
    if word is not None:
        entry["word"] = int(word)
    if "group" not in entry and "token_index" not in entry:
        raise ChitramError("edit_caption_text needs group or token_index")
    # replace a previous edit of the same target
    kept = []
    for e in edits[version]:
        same = (("token_index" in entry and e.get("token_index") == entry.get("token_index") and entry.get("word") == e.get("word"))
                or ("group" in entry and e.get("group") == entry.get("group") and e.get("word") == entry.get("word")
                    and "token_index" not in entry))
        if not same:
            kept.append(e)
    kept.append(entry)
    edits[version] = kept
    save_edits(d, edits)
    apply_caption_overrides(d)
    st = load_state(d)
    st.setdefault("steps", {})["caption_text_edit"] = {"version": version, "edits": len(edits[version])}
    save_state(d, st)
    return {"version": version, "edit": entry, "edits": edits[version]}


def _apply_token_edit_to_transcript(d, version, token_index, text):
    path = os.path.join(d, "captions", version, "transcript_%s_corrected.json" % version)
    if not os.path.isfile(path):
        return
    data = json.load(open(path, encoding="utf-8"))
    words = data["words"] if isinstance(data, dict) else data
    if token_index < 0 or token_index >= len(words):
        raise ChitramError("token_index out of range")
    w = words[token_index]
    if w.get("index", token_index) != token_index:
        # still allow by list position
        pass
    w["word"] = text
    data.setdefault("caption_text_edits", []).append({"index": token_index, "after": text})
    json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def set_caption_position(job, x, y, tenant="local", group=None):
    """Store caption position as fractions of frame width/height (centre of the caption)."""
    d = job_dir(job, tenant)
    x, y = float(x), float(y)
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
        raise ChitramError("caption position x,y must be fractions between 0 and 1")
    doc = stylemod.load_style(d)
    pos = {"mode": "dragged", "x": x, "y": y}
    if group is None:
        doc["global"]["position"] = pos
    else:
        g = dict(doc["groups"].get(str(group)) or {})
        g["position"] = pos
        doc["groups"][str(group)] = stylemod._merge(doc["global"], g)
    # persist the raw stored form (global + group patches)
    _persist_style(d, doc)
    apply_caption_overrides(d)
    return {"position": pos, "group": group}


def set_caption_style(job, patch, tenant="local", groups=None):
    """Set style for the whole video, or for selected caption groups."""
    d = job_dir(job, tenant)
    try:
        patch = stylemod.validate_style_patch(patch)
    except ValueError as e:
        raise ChitramError(str(e))
    stored = _read_stored_style(d)
    if not groups:
        stored["global"] = stylemod._merge(stored.get("global") or stylemod.default_style(), patch)
    else:
        stored.setdefault("groups", {})
        for gi in groups:
            prev = stored["groups"].get(str(gi)) or {}
            stored["groups"][str(gi)] = stylemod._merge(prev, patch)
    stylemod.save_style(d, stored)
    apply_caption_overrides(d)
    return stylemod.load_style(d)


def _read_stored_style(d):
    p = stylemod.style_path(d)
    if not os.path.isfile(p):
        return {"global": stylemod.default_style(), "groups": {}}
    data = json.load(open(p, encoding="utf-8"))
    if "global" not in data:
        data = {"global": stylemod._merge(stylemod.default_style(), data), "groups": data.get("groups") or {}}
    data.setdefault("groups", {})
    data["global"] = stylemod._merge(stylemod.default_style(), data.get("global") or {})
    return data


def _persist_style(d, loaded):
    # loaded is the merged view; write global + group deltas vs default
    stored = {"global": loaded["global"], "groups": {}}
    for k, v in loaded.get("groups", {}).items():
        stored["groups"][k] = v
    stylemod.save_style(d, stored)


def needs_overrides(d):
    if os.path.isfile(edits_path(d)):
        return True
    if os.path.isfile(stylemod.style_path(d)):
        return True
    st = load_state(d)
    if (st.get("vertical") or {}).get("applied"):
        return True
    video = st.get("aspect") or {}
    if video.get("orientation") == "vertical":
        return True
    return False


def apply_caption_overrides(d):
    """Patch built caption projects with text edits, style, position, transitions, frame size."""
    if not any(os.path.isdir(os.path.join(d, "captions-" + v)) for v in VERSIONS):
        return {"applied": False, "reason": "captions not built yet"}
    edits = load_edits(d)
    style_doc = stylemod.load_style(d)
    frame = _frame_size(d)
    report = {}
    for v in VERSIONS:
        proj = os.path.join(d, "captions-" + v)
        if not os.path.isdir(proj):
            continue
        groups_path = os.path.join(proj, "groups.json")
        html_path = os.path.join(proj, "index.html")
        if not (os.path.isfile(groups_path) and os.path.isfile(html_path)):
            continue
        groups = json.load(open(groups_path, encoding="utf-8"))
        groups = _apply_text_edits(groups, edits.get(v) or [], v)
        json.dump(groups, open(groups_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        src_html = open(html_path, encoding="utf-8").read()
        new_html = rebuild_html(src_html, groups, style_doc, frame, v)
        open(html_path, "w", encoding="utf-8").write(new_html)
        report[v] = {"groups": len(groups), "text_edits": len(edits.get(v) or [])}
    return {"applied": True, "frame": frame, "versions": report}


def _apply_text_edits(groups, edits, version):
    groups = [dict(g) for g in groups]
    for e in edits:
        after = _strip_stops(e.get("after") or "")
        if e.get("token_index") is not None:
            ti = int(e["token_index"])
            for g in groups:
                ids = g.get("token_indices") or []
                if ti in ids:
                    words = g["text"].split()
                    # replace the displayed word that corresponds to this token when counts match
                    idx = ids.index(ti)
                    displayed = g["text"].split()
                    # tokens can expand to several displayed words; if 1-to-1, replace that slot
                    if len(displayed) == len(ids) and idx < len(displayed):
                        displayed[idx] = after
                        g["text"] = " ".join(displayed)
                    else:
                        # fall back: replace first occurrence of the old token text if present
                        g["text"] = _replace_token_text(g["text"], after, idx)
                    g["text"] = _strip_stops(g["text"])
        elif e.get("group") is not None:
            gi = int(e["group"])
            if 0 <= gi < len(groups):
                if e.get("word") is not None:
                    words = groups[gi]["text"].split()
                    wi = int(e["word"])
                    if 0 <= wi < len(words):
                        words[wi] = after
                        groups[gi]["text"] = _strip_stops(" ".join(words))
                else:
                    groups[gi]["text"] = after
                groups[gi]["displayed_words"] = len(groups[gi]["text"].split())
    return groups


def _replace_token_text(text, after, idx):
    words = text.split()
    if 0 <= idx < len(words):
        words[idx] = after
        return " ".join(words)
    return after


def _frame_size(d):
    st = load_state(d)
    # Prefer the cut video, then working source, then stored aspect.
    from .pipeline import cut_output
    for p in (cut_output(d), st.get("working_source"), st.get("source")):
        if p and os.path.isfile(p):
            try:
                from . import aspect
                pr = aspect.probe_video(p)
                return {"width": pr["width"], "height": pr["height"]}
            except Exception:
                continue
    asp = st.get("aspect") or {}
    return {"width": asp.get("width") or 1280, "height": asp.get("height") or 720}


def rebuild_html(src_html, groups, style_doc, frame, version):
    """Rewrite caption markup, CSS and GSAP from groups + style. Keeps HyperFrames + GSAP."""
    w, h = int(frame["width"]), int(frame["height"])
    duration = _duration_from_html(src_html, groups)
    gstyle = style_doc["global"]
    parts = []
    js = []
    for g in groups:
        gi = g["group"] if "group" in g else groups.index(g)
        stl = stylemod.style_for_group(style_doc, gi)
        words = g["text"].split()
        starts = g.get("word_starts") or [g.get("first_word_start") or g.get("start") or 0]
        # pad starts if text edits changed word count
        while len(starts) < len(words):
            starts.append(starts[-1] if starts else g.get("start") or 0)
        g_start = float(g["start"])
        g_end = float(g["end"])
        spans = []
        word_ids = []
        letter_ids = []
        wi = 0
        unit = (stl.get("transition") or {}).get("unit") or "word"
        preset = (stl.get("transition") or {}).get("preset") or stl.get("animation") or "karaoke"
        split_letters = preset != "karaoke" and unit == "letter"
        for tok in words:
            sc = "deva" if re.search(r"[\u0900-\u097F]", tok) else "latin"
            cls = _word_class(tok, version, sc)
            wid = "g%dw%d" % (gi, wi)
            if split_letters:
                letters = graphemes.split_graphemes(tok)
                inner = []
                lids = []
                for li, cluster in enumerate(letters):
                    lid = "%sL%d" % (wid, li)
                    inner.append('<span class="caption-letter" id="%s">%s</span>' % (lid, html.escape(cluster)))
                    lids.append(lid)
                spans.append('<span class="caption-word %s" id="%s">%s</span>' % (cls, wid, "".join(inner)))
                letter_ids.append(lids)
            else:
                spans.append('<span class="caption-word %s" id="%s">%s</span>' % (cls, wid, html.escape(tok)))
                letter_ids.append([])
            word_ids.append(wid)
            wi += 1
        gid = "grp%d" % gi
        pos_css = _position_css(stl.get("position") or gstyle["position"], w, h, gi)
        copy_style = _group_copy_style(stl, gstyle)
        parts.append(
            '<div class="clip grp caption-group" id="%s" data-start="%.3f" data-duration="%.3f" data-track-index="2"%s>'
            '<div class="caption-pill" id="%sp"><div class="caption-copy"%s><div class="caption-line" id="%sl">%s</div></div></div></div>'
            % (gid, g_start, max(0.05, g_end - g_start), pos_css, gid, copy_style, gid, "".join(spans))
        )
        js.extend(_timeline_js(stl, gid, word_ids, letter_ids, starts, g_start, g_end, preset, unit))
    css = _css(gstyle, w, h)
    orientation = "portrait" if h > w else "landscape"
    doc = """<!doctype html>
<html lang="ne" data-resolution="%s">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=%d, height=%d" />
    <script src="assets/gsap.min.js"></script>
    <style>
%s
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="captions-%s" data-start="0" data-duration="%s" data-width="%d" data-height="%d" data-cap-width="%s">
      <video id="src" class="clip" src="assets/media/source.mp4" data-start="0" data-duration="%s" data-track-index="0" data-has-audio="true" playsinline></video>
      <div id="captions" data-track-kind="captions">
      %s
      </div>
    </div>
    <script>
      const tl = gsap.timeline({ paused: true });
      %s
      window.__timelines = window.__timelines || {};
      window.__timelines["captions-%s"] = tl;
      tl.seek(0);
      // Moved captions stay inside the frame: shift a dragged caption back in
      // if its box would cross an edge (same as the editor preview).
      (function () {
        var root = document.getElementById("root");
        var W = parseFloat(root.getAttribute("data-width")) || root.clientWidth;
        var H = parseFloat(root.getAttribute("data-height")) || root.clientHeight;
        var mx = W * 0.02, my = H * 0.01;
        // The editor preview draws size_px as CSS pixels on its preview frame
        // (640 px wide for 16:9, 360 for 4:5, 329 for 9:16). Moved or resized
        // captions are scaled by output width / preview width so they wrap and
        // look the same as the preview. Unmoved captions keep the approved size.
        var previewW = W > H ? 640 : (Math.abs(W / H - 0.8) < 0.03 ? 360 : 329);
        var fscale = W / previewW;
        var widthSet = root.getAttribute("data-cap-width") === "1";
        var groups = document.querySelectorAll(".grp");
        for (var k = 0; k < groups.length; k++) {
          var gg = groups[k];
          var moved = (gg.style.transform || "").indexOf("translate(-50%%") >= 0;
          if (!moved && !widthSet) continue;
          // The font size lives on .caption-copy, so scale that element (scaling
          // the group itself left the text at its unscaled size).
          var cp = gg.querySelector(".caption-copy") || gg;
          var fs = parseFloat(getComputedStyle(cp).fontSize);
          if (fs > 0) cp.style.fontSize = (fs * fscale).toFixed(2) + "px";
          if (!widthSet) {
            var ln = gg.querySelector(".caption-line");
            if (ln && ln.scrollWidth > W * 0.96) ln.style.transform = "scale(" + (W * 0.96 / ln.scrollWidth).toFixed(4) + ")";
          }
        }
        for (var i = 0; i < groups.length; i++) {
          var g = groups[i];
          var isMoved = (g.style.transform || "").indexOf("translate(-50%%") >= 0;
          if (!isMoved && !widthSet) continue;
          var w = g.offsetWidth, h = g.offsetHeight;
          var left = parseFloat(g.style.left), top = parseFloat(g.style.top);
          if (isNaN(left) || isNaN(top)) continue;
          var nl = w >= W - 2 * mx ? W / 2 : Math.min(Math.max(left, mx + w / 2), W - mx - w / 2);
          var nt = h >= H - 2 * my ? H / 2 : Math.min(Math.max(top, my + h / 2), H - my - h / 2);
          g.style.left = nl.toFixed(1) + "px";
          g.style.top = nt.toFixed(1) + "px";
        }
      })();
    </script>
  </body>
</html>
""" % (orientation, w, h, css, version, duration, w, h, "1" if _width_css(gstyle.get("caption_width")) else "0", duration, "\n      ".join(parts),
       "\n      ".join(js), version)
    return doc


def _duration_from_html(src_html, groups):
    m = re.search(r'data-composition-id="[^"]+"[^>]*data-duration="([^"]+)"', src_html)
    if not m:
        m = re.search(r'data-duration="([^"]+)"', src_html)
    if m:
        return m.group(1)
    if groups:
        return "%.4f" % max(float(g["end"]) for g in groups)
    return "0"


# Same emphasis list as pipeline/original/captions/build_captions.py. Copied here so
# that file is never imported (importing it would write __pycache__ into pipeline/original).
_BRANDS = {"mastercard", "visa", "unionpay", "paypal", "cybersource", "nic", "youtube", "facebook", "instagram"}
_DEV_BRANDS = {"मास्टरकार्ड", "भिसा", "एनआईसी", "युनियन", "पेपल", "साइबरसोर्स"}
_KEY_LATIN = {"pahilo", "patak", "gateway", "e-commerce"}
_KEY_DEV = {"पहिलो", "पटक", "गेटवे"}


def _is_emph(tok, version):
    t = tok.strip(",?!;:\"'").lower()
    if t in _BRANDS or t in _KEY_LATIN:
        return True
    if version == "devanagari" and (tok.strip(",?!") in _DEV_BRANDS or tok.strip(",?!") in _KEY_DEV):
        return True
    return False


def _word_class(tok, version, sc):
    emph = _is_emph(tok, version)
    if sc == "deva":
        return "deva deva-hl" if emph else "deva"
    if version == "romanized" and emph:
        return "hl-cormorant"
    return "inter" + (" emph" if emph else "")


def _group_copy_style(stl, global_style):
    bits = []
    if stl.get("size_px") != global_style.get("size_px"):
        bits.append("font-size:%spx" % stl.get("size_px"))
    if stl.get("color_unspoken") != global_style.get("color_unspoken"):
        bits.append("color:%s" % stl.get("color_unspoken"))
    if stl.get("word_spacing_em") != global_style.get("word_spacing_em"):
        bits.append("letter-spacing:%s" % stl.get("letter_spacing_latin"))
    if not bits:
        return ""
    return ' style="%s"' % ";".join(bits)


def _position_css(position, width, height, group_index):
    mode = (position or {}).get("mode") or "lower_center"
    if mode == "dragged":
        x = float(position.get("x", 0.5))
        y = float(position.get("y", 0.75))
        # place the group so its centre sits at (x, y)
        left = x * width
        top = y * height
        return ' style="left:%.1fpx;right:auto;top:%.1fpx;transform:translate(-50%%,-50%%);width:auto;justify-content:center;"' % (left, top)
    # approved lower-center: top 540 on 1280x720, scaled
    top = int(round((position or {}).get("top_px_720", 540) * (height / 720.0)))
    if height != 720 or width != 1280:
        return ' style="top:%dpx;"' % top
    return ""


def _width_css(caption_width):
    """A chosen caption box width (% of frame). 0/None keeps the approved one-line look."""
    try:
        pct = float(caption_width or 0)
    except (TypeError, ValueError):
        pct = 0
    if pct <= 0:
        return ""
    pct = max(10.0, min(100.0, pct))
    return ("      .grp { width: %(p)s%% !important; }\n"
            "      .grp .caption-pill { width: 100%%; max-width: 100%%; }\n"
            "      .caption-line { flex-wrap: wrap; white-space: normal; row-gap: 0.1em; }\n"
            "      .grp .caption-copy, .grp .caption-line { width: 100%%; max-width: 100%%; align-items: center; }\n"
            "      .grp .caption-copy { align-items: stretch; }\n"
            "      .grp { height: auto; min-height: 120px; }\n" % {"p": ("%g" % pct)})


def _css(st, w, h):
    size = st.get("size_px", 25)
    spoken = st.get("color_spoken", "#fcbe11")
    unspoken = st.get("color_unspoken", "#A6A6A6")
    gap = st.get("word_spacing_em", 0.30)
    top = int(round(540 * (h / 720.0)))
    return """
      @font-face { font-family: "Inter"; src: url("assets/fonts/Inter.ttf") format("truetype"); font-weight: 100 900; font-style: normal; }
      @font-face { font-family: "Cormorant Garamond"; src: url("assets/fonts/CormorantGaramond-Italic.ttf") format("truetype"); font-weight: 300 700; font-style: italic; }
      @font-face { font-family: "Noto Sans Devanagari"; src: url("assets/fonts/NotoSansDevanagari.ttf") format("truetype"); font-weight: 100 900; }
      @font-face { font-family: "Noto Serif Devanagari"; src: url("assets/fonts/NotoSerifDevanagari.ttf") format("truetype"); font-weight: 100 900; }
      * { margin: 0; padding: 0; box-sizing: border-box; }
      html, body { margin: 0; width: %(w)dpx; height: %(h)dpx; overflow: hidden; background: #000; }
      #root { position: relative; width: %(w)dpx; height: %(h)dpx; overflow: hidden; }
      #src { position: absolute; inset: 0; width: %(w)dpx; height: %(h)dpx; object-fit: cover; z-index: 0; }
      #captions { position: absolute; inset: 0; z-index: 5; pointer-events: none; }
      .grp { position: absolute; left: 0; right: 0; top: %(top)dpx; height: 120px; display: flex; align-items: center; justify-content: center; }
      .caption-pill { width: auto; max-width: %(maxw)dpx; padding: 0; background: transparent; text-align: center; overflow: visible; }
      .caption-copy { display: flex; flex-direction: column; align-items: center; justify-content: center; width: 100%%;
                      color: %(unspoken)s; font-size: %(size)spx; line-height: 1.2; white-space: nowrap; overflow: visible; }
      .caption-line { display: flex; align-items: baseline; justify-content: center; gap: 0 %(gap)sem; white-space: nowrap; overflow: visible; }
%(width_css)s
      .caption-word { display: inline-block; color: %(unspoken)s;
                      -webkit-text-stroke: %(stroke)s; paint-order: stroke fill; }
      .caption-letter { display: inline-block; }
      .inter { font-family: "%(font_latin)s", sans-serif; font-weight: %(wt_latin)s; font-style: normal; letter-spacing: %(ls_latin)s;
               font-variation-settings: "wght" %(wt_latin)s, "opsz" 32; }
      .hl-cormorant { font-family: "%(font_emph)s", serif; font-style: italic; font-weight: %(wt_emph)s; font-size: 1.2em;
                      font-variation-settings: "wght" %(wt_emph)s; letter-spacing: %(ls_emph)s; }
      .deva { font-family: "%(font_deva)s", sans-serif; font-weight: %(wt_deva)s; font-style: normal; font-size: 0.95em;
              letter-spacing: %(ls_deva)s; font-variation-settings: "wght" %(wt_deva)s, "wdth" 100; }
""" % {
        "w": w, "h": h, "top": top, "maxw": int(w * 0.83),
        "unspoken": unspoken, "size": size, "gap": gap, "stroke": st.get("stroke", "0.35px rgba(0, 0, 0, 0.55)"),
        "font_latin": st.get("font_latin", "Inter"), "wt_latin": st.get("font_weight_latin", 450),
        "ls_latin": st.get("letter_spacing_latin", "-0.03em"),
        "font_emph": st.get("font_emph", "Cormorant Garamond"), "wt_emph": st.get("font_weight_emph", 350),
        "ls_emph": st.get("letter_spacing_emph", "-0.055em"),
        "font_deva": st.get("font_deva", "Noto Sans Devanagari"), "wt_deva": st.get("font_weight_deva", 350),
        "ls_deva": st.get("letter_spacing_deva", "-0.065em"),
        "width_css": _width_css(st.get("caption_width")),
    }


def _timeline_js(stl, gid, word_ids, letter_ids, starts, g_start, g_end, preset, unit):
    spoken = stl.get("color_spoken", "#fcbe11")
    unspoken = stl.get("color_unspoken", "#A6A6A6")
    js = []
    # karaoke colour is always applied (default look)
    for k, wid in enumerate(word_ids):
        wstart = float(starts[k]) if k < len(starts) else g_start
        if k == 0:
            js.append('tl.set("#%s",{color:"%s"},%.3f);' % (wid, spoken, g_start))
        else:
            js.append('tl.set("#%s",{color:"%s"},%.3f);' % (wid, unspoken, g_start))
            at = max(g_start, wstart - 0.05)
            js.append('tl.to("#%s",{color:"%s",duration:0.1,ease:"none"},%.3f);' % (wid, spoken, at))
    if preset == "karaoke":
        return js
    tr = stl.get("transition") or {}
    in_s = float(tr.get("in_s") or 0.18)
    out_s = float(tr.get("out_s") or 0.16)
    effect = tr.get("effect") or preset
    targets = _targets(gid, word_ids, letter_ids, unit)
    out_at = max(g_start, g_end - out_s)
    for i, sel in enumerate(targets):
        delay = 0.0
        if unit in ("word", "letter"):
            delay = min(0.04 * i, 0.24)
        inn = _from_to(effect, entering=True)
        out = _from_to(effect, entering=False)
        js.append('tl.fromTo("%s",%s,%s,%.3f);' % (sel, inn[0], inn[1].replace("DUR", "%.3f" % in_s), g_start + delay))
        js.append('tl.to("%s",%s,%.3f);' % (sel, out[1].replace("DUR", "%.3f" % out_s), out_at + delay * 0.5))
    return js


def _targets(gid, word_ids, letter_ids, unit):
    if unit == "line":
        return ["#%sl" % gid]
    if unit == "letter":
        ids = [lid for group in letter_ids for lid in group]
        return ["#" + i for i in ids] or ["#" + w for w in word_ids]
    return ["#" + w for w in word_ids]


def _from_to(effect, entering):
    if effect in ("slide_up", "fade") or effect == "karaoke":
        if entering:
            return ('{opacity:0,y:12}', '{opacity:1,y:0,duration:DUR,ease:"power2.out"}')
        return (None, '{opacity:0,y:-8,duration:DUR,ease:"power1.in"}')
    if effect == "slide_down":
        if entering:
            return ('{opacity:0,y:-12}', '{opacity:1,y:0,duration:DUR,ease:"power2.out"}')
        return (None, '{opacity:0,y:8,duration:DUR,ease:"power1.in"}')
    if effect == "scale":
        if entering:
            return ('{opacity:0,scale:0.86}', '{opacity:1,scale:1,duration:DUR,ease:"power2.out"}')
        return (None, '{opacity:0,scale:0.92,duration:DUR,ease:"power1.in"}')
    # default fade
    if entering:
        return ('{opacity:0}', '{opacity:1,duration:DUR,ease:"none"}')
    return (None, '{opacity:0,duration:DUR,ease:"none"}')
