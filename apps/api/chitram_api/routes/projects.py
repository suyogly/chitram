import os
import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from chitram import pipeline
from chitram_api import settings
from chitram_api.schemas import JobStatus, ProcessStarted, ProjectCard, ProjectList, SeedResult
from chitram_api.services import processing, projects, seed
from chitram_api.tenancy import check_job_id, resolve_tenant

router = APIRouter(tags=["projects"])

Tenant = Annotated[str, Depends(resolve_tenant)]


@router.get("/api/projects", response_model=ProjectList)
def list_projects(tenant: Tenant):
    return projects.list_projects(tenant)


@router.post("/api/projects", response_model=ProjectCard)
async def upload_project(tenant: Tenant, file: UploadFile = File(...)):
    filename = file.filename or "upload.mp4"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in (".mp4", ".mov"):
        raise pipeline.ChitramError("only MP4 or MOV videos are supported")
    limit = settings.max_upload_bytes()
    uploads = processing.uploads_dir(tenant)
    os.makedirs(uploads, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", os.path.basename(filename)).strip("-.") or "upload" + ext
    path = os.path.join(uploads, "%s-%s" % (uuid.uuid4().hex[:12], safe))
    size = 0
    try:
        with open(path, "wb") as out:
            while True:
                chunk = await file.read(1 << 20)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise HTTPException(status_code=413, detail={
                        "code": "upload_too_large",
                        "message": "video is larger than the %d MB upload limit" % (limit // (1024 * 1024)),
                    })
                out.write(chunk)
        if size == 0:
            raise pipeline.ChitramError("uploaded file is empty")
        # job creation copies the file and probes it: run off the event loop
        return await run_in_threadpool(processing.create_from_upload, filename, None, tenant, None, path)
    except BaseException:
        if os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass
        raise


@router.post("/api/seed-demo", response_model=SeedResult)
def seed_demo(tenant: Tenant):
    return seed.seed_demo(tenant)


@router.get("/api/projects/{job_id}", response_model=ProjectCard)
def get_project(job_id: str, tenant: Tenant):
    return projects.project_card(check_job_id(job_id), tenant)


@router.get("/api/projects/{job_id}/status", response_model=JobStatus)
def project_status(job_id: str, tenant: Tenant):
    d = pipeline.job_dir(check_job_id(job_id), tenant)
    return projects.job_progress(d)


@router.post("/api/projects/{job_id}/process", response_model=ProcessStarted)
def process_project(job_id: str, tenant: Tenant):
    job_id = check_job_id(job_id)
    pipeline.job_dir(job_id, tenant)
    return processing.start_process(job_id, tenant)
