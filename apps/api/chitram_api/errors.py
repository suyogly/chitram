"""Consistent API errors."""
import logging
import uuid

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from chitram.pipeline import ChitramError
from chitram_api.logging_setup import request_id_var

log = logging.getLogger("chitram.api")


def error_body(message, code="bad_request", **extra):
    body = {"code": code, "message": message}
    body.update({k: v for k, v in extra.items() if v is not None})
    return {"error": body}


def current_request_id(request: Request):
    return getattr(request.state, "request_id", None) or request_id_var.get() or uuid.uuid4().hex[:16]


async def chitram_error_handler(_request: Request, exc: ChitramError):
    message = str(exc)
    status = 400
    return JSONResponse(status_code=status, content=error_body(message, "chitram_error"))


async def http_error_handler(request: Request, exc: StarletteHTTPException):
    detail = exc.detail
    if isinstance(detail, dict):
        body = error_body(detail.get("message") or "request failed", detail.get("code") or "http_error")
    else:
        body = error_body(str(detail), "http_error")
    return JSONResponse(status_code=exc.status_code, content=body, headers=getattr(exc, "headers", None))


def _safe_errors(errors):
    out = []
    for e in errors:
        out.append({
            "loc": [str(x) for x in e.get("loc", [])],
            "msg": str(e.get("msg", "")),
            "type": str(e.get("type", "")),
        })
    return out


async def validation_error_handler(request: Request, exc: RequestValidationError):
    errors = _safe_errors(exc.errors())
    first = errors[0] if errors else {}
    where = ".".join(p for p in first.get("loc", []) if p != "body")
    message = ("invalid request: %s%s" % (where + ": " if where else "", first.get("msg", "invalid input")))
    return JSONResponse(status_code=422, content=error_body(message, "validation_error", details=errors))


async def unhandled_error_handler(request: Request, exc: Exception):
    """Never send exception text to the client; log it with the request id instead."""
    rid = current_request_id(request)
    log.error("unhandled error", exc_info=(type(exc), exc, exc.__traceback__),
              extra={"request_id": rid, "path": request.url.path, "method": request.method})
    return JSONResponse(
        status_code=500,
        content=error_body("internal server error", "internal_error", request_id=rid),
        headers={"X-Request-ID": rid},
    )
