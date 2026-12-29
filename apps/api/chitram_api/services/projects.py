"""Project cards and job progress for the projects screen."""
import os
import re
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
    # While a run is in progress, report the step that is actually running.
    # On a retry the previous captions-romanized/groups.json is still there,
    # and captions are written before the run ends, so the file alone would
    # report "ready" while a later step is still working.
    active = st.get("processing")
    if active and active not in ("ready", "error") and not err:
        ready = False
        stage = active
    if err:
        stage = "error"
    out = {
        "stage": stage,
        "ready": ready,
        "error": err,
        "steps": list(steps.keys()),
        "processing": bool(st.get("processing")) and st.get("processing") != "error",
    }
    # Queue status, when the job went through the durable queue.
    try:
        from chitram_api.queue import get_queue
        tenant = st.get("tenant") or "local"
        q = get_queue()
        job = q.latest_for(tenant, st["job_id"], "process")
    except Exception:
        job = None
    if job:
        out["queue"] = {
            "id": job["id"],
            "status": job["status"],
            "attempts": job["attempts"],
            "position": q.position(job["id"]) if job["status"] == "queued" else None,
        }
        if job["status"] in ("queued", "running") and not ready:
            out["processing"] = True
            if stage in ("uploaded", "queued") or not st.get("processing"):
                out["stage"] = "queued" if job["status"] == "queued" else (st.get("processing") or "running")
        if job["status"] == "failed" and not ready:
            out["stage"] = "error"
            out["error"] = out["error"] or "processing failed"
            out["processing"] = False
    return out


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


JOB_ID_PREFIX = re.compile(r"^\d{8}-\d{6}-(?:[0-9a-f]{12}-)?")


def readable_name(st, ed):
    """Project name shown in the UI. Older uploads stored the generated job id
    (20261222-130104-928847983781-grok_bot_test) as the name; show the file name part."""
    name = ed.get("name") or ""
    if name and name != st["job_id"]:
        return name
    base = JOB_ID_PREFIX.sub("", st["job_id"])
    return base or st["job_id"]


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
        "name": readable_name(st, ed),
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


