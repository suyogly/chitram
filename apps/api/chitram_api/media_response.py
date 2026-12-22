"""File responses with HTTP range support for video playback."""
import os

from fastapi import HTTPException, Request
from fastapi.responses import Response, StreamingResponse


def ranged_file(path, media_type, request: Request, download_name=None):
    if not path or not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="file not found")
    size = os.path.getsize(path)
    start, end = 0, size - 1
    status = 200
    rng = request.headers.get("range") or request.headers.get("Range")
    if rng and rng.startswith("bytes="):
        spec = rng.split("=", 1)[1]
        left, _, right = spec.partition("-")
        if left:
            start = int(left)
        if right:
            end = int(right)
        end = min(end, size - 1)
        if start > end or start >= size:
            raise HTTPException(status_code=416, detail="range not satisfiable")
        status = 206
    length = end - start + 1

    def chunks():
        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                data = fh.read(min(1 << 20, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(length),
    }
    if status == 206:
        headers["Content-Range"] = "bytes %d-%d/%d" % (start, end, size)
    if download_name:
        headers["Content-Disposition"] = 'attachment; filename="%s"' % download_name
    return StreamingResponse(chunks(), status_code=status, media_type=media_type, headers=headers)
