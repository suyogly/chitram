import os
import shutil

from fastapi import APIRouter, Response

from chitram import config, pipeline
from chitram_api import settings
from chitram_api.queue import get_queue
from chitram_api.schemas import Health, QueueStats, Ready

router = APIRouter(tags=["health"])


@router.get("/api/health", response_model=Health)
def health():
    """Liveness: the process answers."""
    return {"ok": True, "doctor": pipeline.doctor()}


@router.get("/api/ready", response_model=Ready)
def ready(response: Response):
    """Readiness: job storage is writable and the queue database answers."""
    checks = {}
    root = config.jobs_root()
    try:
        os.makedirs(root, exist_ok=True)
        probe = os.path.join(root, ".ready-%d" % os.getpid())
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        checks["storage"] = {"ok": True, "free_mb": shutil.disk_usage(root).free // (1024 * 1024)}
    except OSError as e:
        checks["storage"] = {"ok": False, "reason": type(e).__name__}
    workers = 0
    counts = {}
    try:
        q = get_queue()
        q.ping()
        workers = len(q.live_workers(max(30.0, settings.job_lease_seconds())))
        counts = q.stats()["counts"]
        checks["queue"] = {"ok": True}
    except Exception as e:
        checks["queue"] = {"ok": False, "reason": type(e).__name__}
    checks["ffmpeg"] = {"ok": bool(shutil.which("ffmpeg"))}
    ok = all(c["ok"] for c in checks.values())
    if not ok:
        response.status_code = 503
    return {"ok": ok, "checks": checks, "workers": workers, "queue": counts}


@router.get("/api/queue", response_model=QueueStats)
def queue_stats():
    """Queue depth by status and registered workers."""
    return get_queue().stats()
