"""Assemble the editor payload the web app loads for one job."""
from chitram import pipeline

from .cuts import cuts_for_job
from .defaults import DEFAULT_FORMAT, DEFAULT_PACING, DEFAULT_STYLE
from .media import detect_face_center, warm_face_center_in_background, ensure_thumb, ensure_thumbs, ensure_waveform, preview_video, probe_video
from .projects import job_progress, project_card
from .state import load_state

def editor_payload(job, tenant="local"):
    d = pipeline.job_dir(job, tenant)
    state = load_state(job, tenant)
    video = preview_video(d)
    probe = probe_video(video)
    ensure_thumb(d)
    thumbs = ensure_thumbs(d)
    wave = ensure_waveform(d)
    cuts = cuts_for_job(d, state)
    status = job_progress(d)
    # Face tracking scans the whole clip (about 40 s on the uncut source of a
    # failed job). Only do it for a finished job, or use the cached result.
    # Never scan the clip inside the request: use the cache, otherwise answer
    # with the centred fallback and compute the real centre in the background.
    face = detect_face_center(d, compute=False)
    if face.get("pending") and status.get("ready"):
        warm_face_center_in_background(d)
    return {
        "project": project_card(job, tenant),
        "state": state,
        "probe": probe,
        "cuts": cuts,
        "thumbs": thumbs,
        "waveform": wave,
        "face": face,
        "media": {
            "preview": "/api/projects/%s/media/preview" % job,
            "thumb": "/api/projects/%s/media/thumb" % job,
        },
        "defaults": {"style": DEFAULT_STYLE, "format": DEFAULT_FORMAT, "pacing": DEFAULT_PACING},
        "status": status,
    }


