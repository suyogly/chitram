"""Consistent API errors."""
from fastapi import Request
from fastapi.responses import JSONResponse

from chitram.pipeline import ChitramError


def error_body(message, code="bad_request"):
    return {"error": {"code": code, "message": message}}


async def chitram_error_handler(_request: Request, exc: ChitramError):
    return JSONResponse(status_code=400, content=error_body(str(exc), "chitram_error"))


async def unhandled_error_handler(_request: Request, exc: Exception):
    return JSONResponse(status_code=500, content=error_body(str(exc), "internal_error"))
