"""Decorator that serializes editor mutations of one job."""
import functools
import inspect

from chitram import pipeline

from .jsonio import job_lock


def locked_job(fn):
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        bound = sig.bind(*args, **kwargs)
        bound.apply_defaults()
        job = bound.arguments.get("job")
        tenant = bound.arguments.get("tenant", "local")
        d = pipeline.job_dir(job, tenant)
        with job_lock(d):
            return fn(*args, **kwargs)
    return wrapper
