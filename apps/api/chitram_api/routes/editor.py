import os
from typing import Annotated

from fastapi import File, UploadFile

from chitram import pipeline
from starlette.concurrency import run_in_threadpool

from fastapi import APIRouter, Depends, Path

from chitram_api.schemas import CaptionCreate, EditorPatch, EditorPayload, EditorState, PacingPatch, SplitRequest
from chitram_api.services import cuts, external_audio, payload, state
from chitram_api.tenancy import check_job_id, resolve_tenant

router = APIRouter(tags=["editor"])

Tenant = Annotated[str, Depends(resolve_tenant)]
JobId = Annotated[str, Path()]


def _job(job_id):
    return check_job_id(job_id)


@router.get("/api/projects/{job_id}/editor", response_model=EditorPayload)
def get_editor(job_id: JobId, tenant: Tenant):
    return payload.editor_payload(_job(job_id), tenant)


@router.put("/api/projects/{job_id}/editor", response_model=EditorState)
@router.post("/api/projects/{job_id}/editor", response_model=EditorState)
def patch_editor(job_id: JobId, body: EditorPatch, tenant: Tenant):
    return state.apply_patch(_job(job_id), body.model_dump(exclude_unset=True), tenant)


@router.post("/api/projects/{job_id}/undo", response_model=EditorState)
def undo(job_id: JobId, tenant: Tenant):
    return state.undo(_job(job_id), tenant)


@router.post("/api/projects/{job_id}/redo", response_model=EditorState)
def redo(job_id: JobId, tenant: Tenant):
    return state.redo(_job(job_id), tenant)


@router.post("/api/projects/{job_id}/split", response_model=EditorState)
def split(job_id: JobId, body: SplitRequest, tenant: Tenant):
    return cuts.split_at(_job(job_id), body.t, tenant)


@router.post("/api/projects/{job_id}/delete", response_model=EditorState)
def delete_selected(job_id: JobId, tenant: Tenant):
    return cuts.delete_selected(_job(job_id), tenant)


@router.post("/api/projects/{job_id}/captions", response_model=EditorState)
def add_caption(job_id: JobId, body: CaptionCreate, tenant: Tenant):
    return cuts.add_caption(_job(job_id), body.text, body.start, body.end, tenant)


@router.post("/api/projects/{job_id}/pacing", response_model=EditorState)
def pacing(job_id: JobId, body: PacingPatch, tenant: Tenant):
    return cuts.apply_pacing(_job(job_id), body.model_dump(exclude_none=True), tenant)


@router.post("/api/projects/{job_id}/cuts/{cut_id}/restore", response_model=EditorState)
def restore_cut(job_id: JobId, cut_id: int, tenant: Tenant):
    return cuts.restore_cut(_job(job_id), cut_id, tenant)


@router.post("/api/projects/{job_id}/cuts/{cut_id}/keep", response_model=EditorState)
def keep_cut(job_id: JobId, cut_id: int, tenant: Tenant):
    return cuts.keep_cut(_job(job_id), cut_id, tenant)


@router.post("/api/projects/{job_id}/external-audio", response_model=EditorState)
async def upload_external_audio(job_id: JobId, tenant: Tenant, file: UploadFile = File(...)):
    job = _job(job_id)
    data = await file.read(200 * 1024 * 1024 + 1)
    if len(data) > 200 * 1024 * 1024:
        raise pipeline.ChitramError("audio file is larger than 200 MB")
    if not data:
        raise pipeline.ChitramError("uploaded audio file is empty")
    return await run_in_threadpool(external_audio.save_external_audio, job, file.filename or "audio", data, tenant)


@router.delete("/api/projects/{job_id}/external-audio", response_model=EditorState)
def delete_external_audio(job_id: JobId, tenant: Tenant):
    return external_audio.remove_external_audio(_job(job_id), tenant)
