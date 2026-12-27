import os
from typing import Annotated, Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from chitram import pipeline
from chitram_api.media_response import ranged_file
from chitram_api.schemas import ExportRequest, ExportResult
from chitram_api.services import captions, exporting, external_audio, media, state
from chitram_api.tenancy import check_job_id, resolve_tenant

router = APIRouter(tags=["media"])

Tenant = Annotated[str, Depends(resolve_tenant)]


def tenant_media_prefix(tenant):
    """Media URLs carry the tenant in the path, because <video>, <img> and download
    links cannot send the X-Chitram-Tenant header."""
    return "/api/t/%s" % quote(tenant, safe="")


@router.get("/api/t/{tenant}/projects/{job_id}/media/preview", include_in_schema=False)
@router.get("/api/projects/{job_id}/media/preview")
def preview(job_id: str, request: Request, tenant: Tenant):
    d = pipeline.job_dir(check_job_id(job_id), tenant)
    return ranged_file(media.preview_video(d), "video/mp4", request)


@router.get("/api/t/{tenant}/projects/{job_id}/media/thumb", include_in_schema=False)
@router.get("/api/projects/{job_id}/media/thumb")
def thumb(job_id: str, request: Request, tenant: Tenant):
    d = pipeline.job_dir(check_job_id(job_id), tenant)
    return ranged_file(media.ensure_thumb(d), "image/jpeg", request)


@router.get("/api/t/{tenant}/projects/{job_id}/media/thumbs/{name}", include_in_schema=False)
@router.get("/api/projects/{job_id}/media/thumbs/{name}")
def timeline_thumb(job_id: str, name: str, request: Request, tenant: Tenant):
    d = pipeline.job_dir(check_job_id(job_id), tenant)
    path = os.path.join(media.media_dir(d), "thumbs", os.path.basename(name))
    return ranged_file(path, "image/jpeg", request)


@router.get("/api/t/{tenant}/projects/{job_id}/srt", include_in_schema=False)
@router.get("/api/projects/{job_id}/srt")
def srt(job_id: str, tenant: Tenant, script: Optional[Literal["romanized", "devanagari"]] = None):
    job_id = check_job_id(job_id)
    st = state.load_state(job_id, tenant)
    version = script or st.get("script") or "romanized"
    body = captions.to_srt(captions.groups_for_export(st, version)).encode("utf-8")
    return Response(
        content=body,
        media_type="application/x-subrip; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="%s_%s.srt"' % (job_id, version)},
    )


@router.post("/api/projects/{job_id}/export", response_model=ExportResult)
async def export_project(job_id: str, body: ExportRequest, tenant: Tenant):
    job_id = check_job_id(job_id)
    # ffmpeg export is CPU heavy: keep it off the event loop
    result = await run_in_threadpool(exporting.export_video, job_id, body.model_dump(), tenant)
    result["download"] = "/api/projects/%s/exports/%s" % (job_id, quote(result["filename"]))
    return result


@router.get("/api/t/{tenant}/projects/{job_id}/exports/{name}", include_in_schema=False)
@router.get("/api/projects/{job_id}/exports/{name}")
def download_export(job_id: str, name: str, request: Request, tenant: Tenant):
    d = pipeline.job_dir(check_job_id(job_id), tenant)
    path = os.path.join(d, "exports", os.path.basename(name))
    mime = "video/mp4" if path.endswith(".mp4") else "application/x-subrip"
    return ranged_file(path, mime, request, download_name=os.path.basename(name))


_AUDIO_MIME = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".mp4": "audio/mp4",
               ".aac": "audio/aac", ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg",
               ".flac": "audio/flac", ".webm": "audio/webm"}


@router.get("/api/t/{tenant}/projects/{job_id}/media/external-audio", include_in_schema=False)
@router.get("/api/projects/{job_id}/media/external-audio")
def external_audio_file(job_id: str, request: Request, tenant: Tenant):
    job_id = check_job_id(job_id)
    d = pipeline.job_dir(job_id, tenant)
    st = state.load_state(job_id, tenant)
    path = external_audio.audio_path(d, st)
    if not path:
        # after undo/redo the state may point at no clip while the file is still stored
        folder = external_audio.audio_dir(d)
        names = sorted(n for n in os.listdir(folder) if n.startswith("audio.")) if os.path.isdir(folder) else []
        path = os.path.join(folder, names[0]) if names else ""
    ext = os.path.splitext(path)[1].lower()
    return ranged_file(path, _AUDIO_MIME.get(ext, "application/octet-stream"), request)
