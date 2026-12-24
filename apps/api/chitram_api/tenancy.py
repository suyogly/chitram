"""Per-request tenant resolution.

Today the tenant comes from the `X-Chitram-Tenant` header (or `?tenant=` for
media elements, which cannot send headers), falling back to CHITRAM_TENANT.
Later, a logged-in session can supply the tenant instead: replace
`resolve_tenant` and nothing below this layer changes, because storage, the
queue and job paths are already scoped by the tenant returned here.
"""
import re

from fastapi import HTTPException, Request

from chitram_api import settings

TENANT_HEADER = "X-Chitram-Tenant"
TENANT_COOKIE = "chitram_tenant"
TENANT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
JOB_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def valid_tenant(value):
    return isinstance(value, str) and bool(TENANT_RE.match(value))


def check_tenant(value):
    if not valid_tenant(value):
        raise HTTPException(status_code=400, detail={
            "code": "invalid_tenant",
            "message": "tenant must be 1-64 characters of letters, digits, '-' or '_'",
        })
    return value


def resolve_tenant(request: Request) -> str:
    path_tenant = request.path_params.get("tenant") if request.path_params else None
    raw = (path_tenant or request.headers.get(TENANT_HEADER) or request.query_params.get("tenant")
           or request.cookies.get(TENANT_COOKIE))
    if raw is None or raw == "":
        raw = settings.default_tenant()
    return check_tenant(raw)


def check_job_id(job_id: str) -> str:
    """Job ids are single path segments; never absolute paths or traversal."""
    if not isinstance(job_id, str) or not JOB_RE.match(job_id) or ".." in job_id:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "job not found"})
    return job_id
