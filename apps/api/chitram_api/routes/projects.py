import os
import re
import time

from fastapi import APIRouter, File, UploadFile

from chitram import config, pipeline
from chitram_api.services import processing, projects, seed
from chitram_api.settings import TENANT

router = APIRouter(tags=["projects"])


@router.get("/api/projects")
def list_projects():
    return projects.list_projects(TENANT)


@router.post("/api/projects")
async def upload_project(file: UploadFile = File(...)):
    filename = file.filename or "upload.mp4"
    ext = os.path.splitext(filename)[1].lower()
    if ext not in (".mp4", ".mov"):
        raise pipeline.ChitramError("only MP4 or MOV videos are supported")
    uploads = os.path.join(config.jobs_root(), "_uploads")
    os.makedirs(uploads, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", os.path.basename(filename))
    path = os.path.join(uploads, "%d-%s" % (int(time.time() * 1000), safe))
    with open(path, "wb") as out:
        while True:
            chunk = await file.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
    return processing.create_from_upload(filename, tenant=TENANT, path=path)


@router.post("/api/seed-demo")
def seed_demo():
    return seed.seed_demo(TENANT)


@router.get("/api/projects/{job_id}")
def get_project(job_id: str):
    return projects.project_card(job_id, TENANT)


@router.get("/api/projects/{job_id}/status")
def project_status(job_id: str):
    d = pipeline.job_dir(job_id, TENANT)
    return projects.job_progress(d)


@router.post("/api/projects/{job_id}/process")
def process_project(job_id: str):
    pipeline.job_dir(job_id, TENANT)
    return processing.start_process(job_id, TENANT)
