"""Runtime settings. Every value is read from the environment when it is used, so
one process can be reconfigured (tests, workers) without re-importing modules."""
import os

from chitram import config


def _int(name, default):
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def _float(name, default):
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def default_tenant():
    """Tenant used when a request carries no tenant. The seam for later auth."""
    return os.environ.get("CHITRAM_TENANT", "local")


def web_dist():
    return os.environ.get("CHITRAM_WEB_DIST", "")


def queue_path():
    return os.environ.get("CHITRAM_QUEUE_DB") or os.path.join(config.jobs_root(), "_queue", "queue.sqlite3")


def max_upload_bytes():
    return _int("CHITRAM_MAX_UPLOAD_MB", 2048) * 1024 * 1024


def job_lease_seconds():
    """A running job whose worker stopped heart-beating for this long is requeued."""
    return _float("CHITRAM_JOB_LEASE_S", 60.0)


def job_max_attempts():
    return _int("CHITRAM_JOB_MAX_ATTEMPTS", 3)


def worker_concurrency():
    return max(1, _int("CHITRAM_WORKER_CONCURRENCY", 1))


def cors_origins():
    raw = os.environ.get("CHITRAM_CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173")
    return [o.strip() for o in raw.split(",") if o.strip()]


def log_level():
    return os.environ.get("CHITRAM_LOG_LEVEL", "INFO").upper()


# Backwards-compatible names (read once at import, as before).
TENANT = default_tenant()
WEB_DIST = web_dist()
