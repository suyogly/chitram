from fastapi import APIRouter

from chitram_api.schemas import CaptionCreate, EditorPatch, PacingPatch, SplitRequest
from chitram_api.services import cuts, payload, state
from chitram_api.settings import TENANT

router = APIRouter(tags=["editor"])


@router.get("/api/projects/{job_id}/editor")
def get_editor(job_id: str):
    return payload.editor_payload(job_id, TENANT)


@router.put("/api/projects/{job_id}/editor")
@router.post("/api/projects/{job_id}/editor")
def patch_editor(job_id: str, body: EditorPatch):
    return state.apply_patch(job_id, body.model_dump(exclude_unset=True), TENANT)


@router.post("/api/projects/{job_id}/undo")
def undo(job_id: str):
    return state.undo(job_id, TENANT)


@router.post("/api/projects/{job_id}/redo")
def redo(job_id: str):
    return state.redo(job_id, TENANT)


@router.post("/api/projects/{job_id}/split")
def split(job_id: str, body: SplitRequest):
    return cuts.split_at(job_id, body.t, TENANT)


@router.post("/api/projects/{job_id}/delete")
def delete_selected(job_id: str):
    return cuts.delete_selected(job_id, TENANT)


@router.post("/api/projects/{job_id}/captions")
def add_caption(job_id: str, body: CaptionCreate):
    return cuts.add_caption(job_id, body.text, body.start, body.end, TENANT)


@router.post("/api/projects/{job_id}/pacing")
def pacing(job_id: str, body: PacingPatch):
    return cuts.apply_pacing(job_id, body.model_dump(exclude_none=True), TENANT)


@router.post("/api/projects/{job_id}/cuts/{cut_id}/restore")
def restore_cut(job_id: str, cut_id: int):
    return cuts.restore_cut(job_id, cut_id, TENANT)


@router.post("/api/projects/{job_id}/cuts/{cut_id}/keep")
def keep_cut(job_id: str, cut_id: int):
    return cuts.keep_cut(job_id, cut_id, TENANT)
