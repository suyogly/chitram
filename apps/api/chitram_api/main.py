"""FastAPI application for the Chitram web UI.

The API process is stateless: all state lives in job folders and the durable
queue on shared storage, so several API processes can run behind a proxy.
Background processing runs in separate worker processes.
"""
import logging
import os
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from chitram import config
from chitram.pipeline import ChitramError
from chitram_api import logging_setup, settings
from chitram_api.errors import (chitram_error_handler, error_body, http_error_handler,
                                unhandled_error_handler, validation_error_handler)
from chitram_api.logging_setup import request_id_var
from chitram_api.routes import editor, health, media, projects
from chitram_api.tenancy import TENANT_COOKIE, TENANT_HEADER, valid_tenant

logging_setup.configure(settings.log_level())
log = logging.getLogger("chitram.api")

app = FastAPI(
    title="Chitram API",
    version="0.3.0",
    description="Typed HTTP API for the Chitram caption editor. Pipeline logic stays in the chitram package.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)
app.add_exception_handler(ChitramError, chitram_error_handler)
app.add_exception_handler(StarletteHTTPException, http_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(Exception, unhandled_error_handler)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    rid = rid[:64]
    request.state.request_id = rid
    token = request_id_var.set(rid)
    started = time.perf_counter()
    try:
        try:
            response = await call_next(request)
        except Exception as exc:
            # Handled here so the 500 still passes back through this middleware.
            response = await unhandled_error_handler(request, exc)
        ms = round((time.perf_counter() - started) * 1000, 1)
        response.headers["X-Request-ID"] = rid
        if request.url.path.startswith("/api/"):
            log.info("request", extra={"method": request.method, "path": request.url.path,
                                       "status": response.status_code, "ms": ms})
        # Remember an explicitly chosen tenant in a cookie, so media elements the
        # browser loads later (<video>, <img>, downloads) resolve the same tenant.
        explicit = request.headers.get(TENANT_HEADER) or request.query_params.get("tenant")
        if explicit and valid_tenant(explicit) and request.cookies.get(TENANT_COOKIE) != explicit:
            response.set_cookie(TENANT_COOKIE, explicit, samesite="lax", path="/")
        return response
    finally:
        request_id_var.reset(token)


app.include_router(health.router)
app.include_router(projects.router)
app.include_router(editor.router)
app.include_router(media.router)


def _dist():
    return settings.web_dist() or os.path.join(config.REPO_ROOT, "apps", "web", "dist")


dist = _dist()
if os.path.isdir(dist):
    assets = os.path.join(dist, "assets")
    if os.path.isdir(assets):
        app.mount("/assets", StaticFiles(directory=assets), name="assets")
    fonts = os.path.join(dist, "fonts")
    if os.path.isdir(fonts):
        app.mount("/fonts", StaticFiles(directory=fonts), name="fonts")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content=error_body("not found", "not_found"))
        root = os.path.realpath(dist)
        candidate = os.path.realpath(os.path.join(dist, full_path))
        if full_path and candidate.startswith(root + os.sep) and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(os.path.join(dist, "index.html"))


def serve(host="127.0.0.1", port=8765):
    import uvicorn
    uvicorn.run("chitram_api.main:app", host=host, port=port, reload=False, log_config=None)
