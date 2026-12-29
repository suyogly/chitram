"""Editor state, undo/redo history, and caption/style persistence."""
import copy
import os

from chitram import captions_edit, pipeline

from .captions import load_groups
from .defaults import DEFAULT_FORMAT, DEFAULT_PACING, DEFAULT_STYLE, HISTORY_LIMIT, VERSIONS
from .jsonio import _now, _read_json, _write_json, editor_path, job_lock
from .locks import locked_job
from .media import preview_video, probe_video
from .projects import job_progress

class _SkipPersist(Exception):
    pass


def _style_position(style):
    """Map the editor caption position to the pipeline style position.

    The editor's default (0.5, 0.62 is the centre of the lower-chest caption in the
    preview) keeps the approved lower-center placement; only a moved caption is
    stored as a dragged position.
    """
    x = float(style.get("caption_x") if style.get("caption_x") is not None else 0.5)
    y = float(style.get("caption_y") if style.get("caption_y") is not None else 0.75)
    # 0.75 is the new default; 0.62 was the old default written by earlier versions
    if abs(x - 0.5) < 1e-6 and (abs(y - 0.75) < 1e-6 or abs(y - 0.62) < 1e-6) and (style.get("position") or "bottom-center") == "bottom-center":
        return {"mode": "lower_center", "x": 0.5, "y": 0.75, "top_px_720": 540}
    return {"mode": "dragged", "x": x, "y": y}


def default_state(d):
    st = pipeline.load_state(d)
    video = preview_video(d)
    probe = probe_video(video)
    duration = probe.get("duration") or 0
    captions = {v: load_groups(d, v) for v in VERSIONS}
    clips = [{"id": "c0", "start": 0.0, "end": duration or 0.0}]
    fmt = copy.deepcopy(DEFAULT_FORMAT)
    # keep the source aspect unless the user picks another one (landscape stays landscape)
    if probe.get("source_aspect") in ("16:9", "4:5", "9:16"):
        fmt["aspect"] = probe["source_aspect"]
    return {
        "job_id": st["job_id"],
        "name": st["job_id"],
        "script": "romanized",
        "style": copy.deepcopy(DEFAULT_STYLE),
        "caption_overrides": {},
        "format": fmt,
        "pacing": copy.deepcopy(DEFAULT_PACING),
        "captions": captions,
        "clips": clips,
        "splits": [],
        "hidden_cuts": [],
        "selected_cut": None,
        "playhead": 0.0,
        "updated_at": _now(),
        "history": [],
        "future": [],
        "status": job_progress(d),
    }


def _clean_caption(c):
    c = dict(c)
    return {k: v for k, v in c.items() if v is not None or k in ("text",)}


def snapshot(state):
    keep = ("script", "style", "caption_overrides", "format", "pacing", "captions",
            "clips", "splits", "hidden_cuts", "selected_cut", "timeline")
    return {k: copy.deepcopy(state.get(k)) for k in keep}


@locked_job
def load_state(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    path = editor_path(d)
    if os.path.isfile(path):
        state = _read_json(path)
        # refresh captions from disk if the editor has none yet
        if not (state.get("captions") or {}).get("romanized") and os.path.isfile(
                os.path.join(d, "captions-romanized", "groups.json")):
            state["captions"] = {v: load_groups(d, v) for v in VERSIONS}
            save_state(d, state, push=False)
        state["status"] = job_progress(d)
        return state
    state = default_state(d)
    save_state(d, state, push=False)
    return state


def save_state(d, state, push=True, previous=None):
    state = copy.deepcopy(state)
    if push and previous is not None:
        hist = list(previous.get("history") or [])
        hist.append(snapshot(previous))
        state["history"] = hist[-HISTORY_LIMIT:]
        state["future"] = []
    elif "history" not in state:
        state["history"] = []
        state["future"] = []
    state["updated_at"] = _now()
    state.pop("status", None)
    _write_json(editor_path(d), state)
    return state


@locked_job
def apply_patch(job, patch, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    prev = load_state(job, tenant)
    state = copy.deepcopy(prev)
    for k, v in (patch or {}).items():
        if k in ("history", "future", "status") or v is None and k != "selected_cut":
            continue
        if k in ("style", "format", "pacing") and isinstance(v, dict):
            # merge partial updates so a partial style never drops the other fields
            merged = dict(state.get(k) or {})
            merged.update({kk: vv for kk, vv in v.items() if vv is not None})
            state[k] = merged
        elif k == "captions" and isinstance(v, dict):
            caps = dict(state.get("captions") or {})
            for version, items in v.items():
                caps[version] = [_clean_caption(c) for c in items]
            state[k] = caps
        else:
            state[k] = v
    # Persist caption text/style/position through the existing editing layer,
    # but only when this patch actually changed style or caption text. Any other
    # edit (switching script, format, playhead...) must leave the approved
    # caption project untouched.
    patch = patch or {}
    style_changed = "style" in patch and (state.get("style") or {}) != (prev.get("style") or {})
    try:
      if not style_changed and "captions" not in patch:
        raise _SkipPersist()
      style = state.get("style") or {}
      if style_changed:
          captions_edit.set_caption_style(job, {
              "size_px": style.get("size_px") or 25,
              "color_spoken": style.get("spoken_color") or "#fcbe11",
              "color_unspoken": style.get("supporting_color") or "#A6A6A6",
              "letter_spacing_latin": "%sem" % (style.get("spacing_em") if style.get("spacing_em") is not None else -0.03),
              "animation": style.get("preset") or "karaoke",
              "transition": {
                  "preset": "karaoke" if (style.get("preset") or "karaoke") == "karaoke" else "fade",
                  "unit": style.get("transition_unit") or "word",
              },
              "position": _style_position(style),
              "caption_width": float(style.get("caption_width") or 0),
          }, tenant=tenant)
      version = state.get("script") or "romanized"
      old_caps = ((prev.get("captions") or {}).get(version) or [])
      new_caps = ((state.get("captions") or {}).get(version) or [])
      old_by_id = {c.get("id"): c for c in old_caps}
      for cap in new_caps:
          before = old_by_id.get(cap.get("id"))
          if before and before.get("text") != cap.get("text") and cap.get("group") is not None:
              captions_edit.edit_caption_text(job, version, cap.get("text") or "", tenant, group=cap.get("group"))
    except Exception:
        pass
    save_state(d, state, push=True, previous=prev)
    return load_state(job, tenant)


@locked_job
def undo(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    state = load_state(job, tenant)
    hist = list(state.get("history") or [])
    if not hist:
        return state
    future = list(state.get("future") or [])
    future.append(snapshot(state))
    prev = hist.pop()
    for k, v in prev.items():
        state[k] = v
    state["history"] = hist
    state["future"] = future[-HISTORY_LIMIT:]
    save_state(d, state, push=False)
    return load_state(job, tenant)


@locked_job
def redo(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    state = load_state(job, tenant)
    future = list(state.get("future") or [])
    if not future:
        return state
    hist = list(state.get("history") or [])
    hist.append(snapshot(state))
    nxt = future.pop()
    for k, v in nxt.items():
        state[k] = v
    state["history"] = hist[-HISTORY_LIMIT:]
    state["future"] = future
    save_state(d, state, push=False)
    return load_state(job, tenant)


