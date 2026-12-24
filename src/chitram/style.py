"""Approved caption look and job-level style overrides.

The approved look is the default. Custom font upload is not supported.
"""
import copy
import json
import os

APPROVED_FONTS = ("Inter", "Cormorant Garamond", "Noto Sans Devanagari", "Noto Serif Devanagari")

DEFAULT_STYLE = {
    "font_latin": "Inter",
    "font_emph": "Cormorant Garamond",
    "font_deva": "Noto Sans Devanagari",
    "font_weight_latin": 450,
    "font_weight_emph": 350,
    "font_weight_deva": 350,
    "size_px": 25,
    "letter_spacing_latin": "-0.03em",
    "letter_spacing_emph": "-0.055em",
    "letter_spacing_deva": "-0.065em",
    "word_spacing_em": 0.30,
    "color_spoken": "#fcbe11",
    "color_unspoken": "#A6A6A6",
    "color_text": "#ffffff",
    "stroke": "0.35px rgba(0,0,0,0.55)",
    "position": {"mode": "lower_center", "x": 0.5, "y": 0.75, "top_px_720": 540},
    "caption_width": 0,
    "animation": "karaoke",
    "transition": {
        "preset": "karaoke",
        "unit": "word",
        "in_s": 0.18,
        "hold_s": None,
        "out_s": 0.16,
        "effect": "fade",
    },
}

TRANSITION_PRESETS = ("karaoke", "fade", "slide_up", "slide_down", "scale")
TRANSITION_UNITS = ("line", "word", "letter")


def style_path(job_dir):
    return os.path.join(job_dir, "caption_style.json")


def default_style():
    return copy.deepcopy(DEFAULT_STYLE)


def load_style(job_dir):
    path = style_path(job_dir)
    base = default_style()
    if not os.path.isfile(path):
        return {"global": base, "groups": {}}
    data = json.load(open(path, encoding="utf-8"))
    g = _merge(base, data.get("global") or data if "global" not in data and "groups" not in data else data.get("global") or {})
    groups = {}
    for k, v in (data.get("groups") or {}).items():
        groups[str(k)] = _merge(g, v)
    return {"global": g, "groups": groups}


def save_style(job_dir, style):
    json.dump(style, open(style_path(job_dir), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return style_path(job_dir)


def _merge(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            merged = dict(out[k])
            merged.update(v)
            out[k] = merged
        else:
            out[k] = v
    return out


def validate_style_patch(patch):
    patch = dict(patch or {})
    for key in ("font_latin", "font_emph", "font_deva", "font"):
        if key in patch and patch[key] not in APPROVED_FONTS:
            raise ValueError("font must be one of %s (custom upload is not supported)" % (APPROVED_FONTS,))
    if "font" in patch:
        patch.setdefault("font_latin", patch["font"])
    tr = patch.get("transition")
    if isinstance(tr, dict):
        if tr.get("preset") and tr["preset"] not in TRANSITION_PRESETS:
            raise ValueError("transition preset must be one of %s" % (TRANSITION_PRESETS,))
        if tr.get("unit") and tr["unit"] not in TRANSITION_UNITS:
            raise ValueError("transition unit must be one of %s" % (TRANSITION_UNITS,))
        if tr.get("effect") == "particle_burst" or tr.get("preset") == "particle_burst":
            raise ValueError("particle burst is not supported")
    if patch.get("animation") == "particle_burst":
        raise ValueError("particle burst is not supported")
    return patch


def style_for_group(style_doc, group_index):
    g = style_doc["groups"].get(str(group_index))
    return g if g is not None else style_doc["global"]


def is_default_style(style_doc):
    if style_doc.get("groups"):
        return False
    return style_doc.get("global") == DEFAULT_STYLE
