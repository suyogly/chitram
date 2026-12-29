"""Caption groups, spellings, SRT, and ASS export text."""
import copy
import json
import math
import os
import re

from .defaults import SPELLING_LATIN, VERSIONS
from .jsonio import _read_json

# Same emphasis list as pipeline/original/captions/build_captions.py (not imported:
# importing it would write into pipeline/original).
_BRANDS = {"mastercard", "visa", "unionpay", "paypal", "cybersource", "nic", "youtube", "facebook", "instagram"}
_DEV_BRANDS = {"मास्टरकार्ड", "भिसा", "एनआईसी", "युनियन", "पेपल", "साइबरसोर्स"}
_KEY_LATIN = {"pahilo", "patak", "gateway", "e-commerce"}
_KEY_DEV = {"पहिलो", "पटक", "गेटवे"}

def apply_latin_spellings(text):
    if not isinstance(text, str):
        return text

    def repl(m):
        w = m.group(0)
        low = w.lower()
        fixed = SPELLING_LATIN.get(low)
        if not fixed:
            return w
        if w[:1].isupper():
            return fixed[:1].upper() + fixed[1:]
        return fixed

    return re.sub(r"[A-Za-z]+", repl, text)


def strip_stops(text):
    return (text or "").replace(".", "").replace("।", "")


def load_groups(d, version):
    path = os.path.join(d, "captions-" + version, "groups.json")
    groups = _read_json(path, []) or []
    if version == "romanized" and groups:
        from chitram import phrase_spellings
        groups, _ = phrase_spellings.apply_phrase_spellings(d, groups)
    out = []
    for i, g in enumerate(groups):
        words = [strip_stops(apply_latin_spellings(w) if version == "romanized" else w)
                 for w in (g.get("text") or "").split()]
        text = " ".join(words)
        starts = list(g.get("word_starts") or [])
        item = {
            "id": "g%d" % g.get("group", i),
            "group": g.get("group", i),
            "start": float(g.get("start") or 0),
            "end": float(g.get("end") or 0),
            "text": text,
            "words": words,
            "word_starts": starts,
            "visible": True,
            "token_indices": g.get("token_indices") or [],
        }
        out.append(item)
    return out


def srt_timestamp(t):
    t = max(0.0, float(t))
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    ms = int(round((t - math.floor(t)) * 1000))
    if ms == 1000:
        s += 1
        ms = 0
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def groups_for_export(state, version=None):
    version = version or state.get("script") or "romanized"
    groups = copy.deepcopy((state.get("captions") or {}).get(version) or [])
    return [g for g in groups if g.get("visible", True) and strip_stops(g.get("text") or "").strip()]


def to_srt(groups):
    lines = []
    n = 1
    for g in groups:
        if g.get("visible") is False:
            continue
        text = strip_stops(g.get("text") or "").strip()
        if not text:
            continue
        lines.append(str(n))
        lines.append("%s --> %s" % (srt_timestamp(g["start"]), srt_timestamp(g["end"])))
        lines.append(text)
        lines.append("")
        n += 1
    return "\n".join(lines)


def _ass_color(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return "&H00%s%s%s" % (b.upper(), g.upper(), r.upper())


def to_ass(groups, style, width, height, version=None):
    spoken = _ass_color(style.get("spoken_color") or "#FCBE11")
    supporting = _ass_color(style.get("supporting_color") or "#A6A6A6")
    size = int(style.get("size_px") or 25)
    # scale 25px on a ~330px-wide preview to export height
    export_size = max(28, int(round(size * (height / 585.0))))
    spacing = float(style.get("spacing_em") or -0.03)
    pos = style.get("position") or "bottom-center"
    align = {"bottom-center": 2, "bottom-left": 1, "bottom-right": 3,
             "middle-center": 5, "middle-left": 4, "middle-right": 6,
             "top-center": 8, "top-left": 7, "top-right": 9}.get(pos, 2)
    margin_v = int(height * (0.28 if "bottom" in pos else 0.08))
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: %d
PlayResY: %d
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Inter,%d,%s,%s,&H8C1C1A17,&H00000000,0,0,0,0,100,100,%.2f,0,1,1.2,0,%d,40,40,%d,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % (width, height, export_size, spoken, supporting, spacing * export_size, align, margin_v)

    def ts(t):
        t = max(0.0, float(t))
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t % 60
        return "%d:%02d:%05.2f" % (h, m, s)

    def is_deva(w):
        return any("\u0900" <= ch <= "\u097f" for ch in w)

    def is_emph(w, version):
        t = w.strip(",?!;:\"'").lower()
        if t in _BRANDS or t in _KEY_LATIN:
            return True
        if version == "devanagari" and (w.strip(",?!") in _DEV_BRANDS or w.strip(",?!") in _KEY_DEV):
            return True
        return False

    version = version or style.get("script") or ("devanagari" if any(
        is_deva(w) for g in groups for w in (g.get("words") or (g.get("text") or "").split())) else "romanized")

    def word_tags(w):
        """Font and slant for one word, matching the approved caption look:
        Inter for Latin, Noto Sans Devanagari for Devanagari, and Cormorant
        Garamond italic only for highlight words in the romanized version."""
        emph = is_emph(w, version)
        if is_deva(w):
            return "\\fnNoto Sans Devanagari\\i0"
        if version == "romanized" and emph:
            return "\\fnCormorant Garamond\\i1"
        return "\\fnInter\\i0"

    events = []
    preset = style.get("preset") or "karaoke"
    for g in groups:
        words = g.get("words") or (g.get("text") or "").split()
        starts = list(g.get("word_starts") or [])
        if preset == "plain":
            text = " ".join("{\\c%s%s}%s" % (supporting, word_tags(strip_stops(w)), strip_stops(w))
                            for w in (g.get("text") or "").split())
        elif preset == "word":
            # highlight only the active word by emitting one event per word
            for i, w in enumerate(words):
                ws = starts[i] if i < len(starts) else g["start"]
                we = starts[i + 1] if i + 1 < len(starts) else g["end"]
                chunk = []
                for j, ww in enumerate(words):
                    colour = spoken if j == i else supporting
                    chunk.append("{\\c%s%s}%s" % (colour, word_tags(ww), ww))
                events.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (ts(ws), ts(we), " ".join(chunk)))
            continue
        else:
            parts = []
            for i, w in enumerate(words):
                ws = starts[i] if i < len(starts) else g["start"]
                we = starts[i + 1] if i + 1 < len(starts) else g["end"]
                dur_cs = max(1, int(round((we - ws) * 100)))
                # karaoke: unspoken secondary, spoken primary; words separated by a space
                parts.append("{\\k%d\\c%s\\2c%s%s}%s" % (dur_cs, spoken, supporting, word_tags(w), w))
            text = " ".join(parts) if parts else strip_stops(g.get("text") or "")
        events.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (ts(g["start"]), ts(g["end"]), text))
    return header + "\n".join(events) + "\n"
