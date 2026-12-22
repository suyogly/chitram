"""Assemble the editor payload the web app loads for one job."""
from chitram import pipeline

from .cuts import cuts_for_job
from .defaults import DEFAULT_FORMAT, DEFAULT_PACING, DEFAULT_STYLE
from .media import detect_face_center, ensure_thumb, ensure_thumbs, ensure_waveform, preview_video, probe_video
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
    face = detect_face_center(d)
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
        "status": job_progress(d),
    }


