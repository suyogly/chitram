"""Project cards and job progress for the projects screen."""
import os
import time

from chitram import pipeline

from .captions import load_groups
from .jsonio import _read_json, editor_path
from .media import ensure_thumb, media_dir, preview_video, probe_video

def job_progress(d):
    st = pipeline.load_state(d)
    steps = st.get("steps") or {}
    ready = os.path.isfile(os.path.join(d, "captions-romanized", "groups.json"))
    err = st.get("error")
    stage = "ready" if ready else (st.get("processing") or "uploaded")
    if err:
        stage = "error"
    return {
        "stage": stage,
        "ready": ready,
        "error": err,
        "steps": list(steps.keys()),
        "processing": bool(st.get("processing")),
    }


def relative_edited(ts):
    if not ts:
        return "Just now"
    try:
        # 2026-12-22T07:49:00+0000
        t = time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")
        delta = max(0, time.time() - time.mktime(t))
    except Exception:
        return ts
    if delta < 90:
        return "Edited just now"
    if delta < 3600:
        return "Edited %dm ago" % int(delta // 60)
    if delta < 86400:
        return "Edited %dh ago" % int(delta // 3600)
    if delta < 172800:
        return "Yesterday"
    return "%d days ago" % int(delta // 86400)


def project_card(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    st = pipeline.load_state(d)
    ed = _read_json(editor_path(d), {}) or {}
    video = preview_video(d)
    probe = probe_video(video) if os.path.isfile(video) else {}
    aspect = (ed.get("format") or {}).get("aspect") or "9:16"
    script = ed.get("script") or "romanized"
    script_label = "Romanized" if script == "romanized" else "Devanagari + English"
    groups = ((ed.get("captions") or {}).get(script) or load_groups(d, script) or [])
    preview_caption = ""
    spoken = ""
    if groups:
        g = groups[min(len(groups) - 1, max(0, len(groups) // 2))]
        words = g.get("words") or (g.get("text") or "").split()
        if words:
            spoken = words[min(1, len(words) - 1)]
            preview_caption = " ".join(words)
    thumb = os.path.join(media_dir(d), "thumb.jpg")
    return {
        "id": st["job_id"],
        "name": ed.get("name") or st["job_id"],
        "duration": probe.get("duration") or 0,
        "aspect": aspect,
        "script": script,
        "script_label": script_label,
        "edited": relative_edited(ed.get("updated_at") or st.get("updated_at") or st.get("created_at")),
        "updated_at": ed.get("updated_at") or st.get("updated_at") or st.get("created_at"),
        "ready": os.path.isfile(os.path.join(d, "captions-romanized", "groups.json")),
        "status": job_progress(d),
        "preview_caption": preview_caption,
        "spoken_word": spoken,
        "has_thumb": os.path.isfile(thumb),
        "source_aspect": probe.get("source_aspect"),
    }


def list_projects(tenant="local"):
    jobs = pipeline.list_jobs(tenant).get("jobs") or []
    cards = [project_card(j, tenant) for j in jobs]
    cards.sort(key=lambda c: c.get("updated_at") or "", reverse=True)
    return {"tenant": tenant, "projects": cards, "count": len(cards)}


