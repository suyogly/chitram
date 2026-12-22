import os
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import Response

from chitram import pipeline
from chitram_api.media_response import ranged_file
from chitram_api.schemas import ExportRequest
from chitram_api.services import captions, exporting, media, state
from chitram_api.settings import TENANT

router = APIRouter(tags=["media"])


@router.get("/api/projects/{job_id}/media/preview")
def preview(job_id: str, request: Request):
    d = pipeline.job_dir(job_id, TENANT)
    return ranged_file(media.preview_video(d), "video/mp4", request)


@router.get("/api/projects/{job_id}/media/thumb")
def thumb(job_id: str, request: Request):
    d = pipeline.job_dir(job_id, TENANT)
    return ranged_file(media.ensure_thumb(d), "image/jpeg", request)


@router.get("/api/projects/{job_id}/media/thumbs/{name}")
def timeline_thumb(job_id: str, name: str, request: Request):
    d = pipeline.job_dir(job_id, TENANT)
    path = os.path.join(media.media_dir(d), "thumbs", os.path.basename(name))
    return ranged_file(path, "image/jpeg", request)


@router.get("/api/projects/{job_id}/srt")
def srt(job_id: str, script: str | None = None):
    st = state.load_state(job_id, TENANT)
    version = script or st.get("script") or "romanized"
    body = captions.to_srt(captions.groups_for_export(st, version)).encode("utf-8")
    return Response(
        content=body,
        media_type="application/x-subrip; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="%s_%s.srt"' % (job_id, version)},
    )


@router.post("/api/projects/{job_id}/export")
def export_project(job_id: str, body: ExportRequest):
    result = exporting.export_video(job_id, body.model_dump(), TENANT)
    result["download"] = "/api/projects/%s/exports/%s" % (job_id, quote(result["filename"]))
    return result


@router.get("/api/projects/{job_id}/exports/{name}")
def download_export(job_id: str, name: str, request: Request):
    d = pipeline.job_dir(job_id, TENANT)
    path = os.path.join(d, "exports", os.path.basename(name))
    mime = "video/mp4" if path.endswith(".mp4") else "application/x-subrip"
    return ranged_file(path, mime, request, download_name=os.path.basename(name))
