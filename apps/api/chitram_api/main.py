"""FastAPI application for the Chitram web UI."""
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from chitram.pipeline import ChitramError
from chitram_api.errors import chitram_error_handler, unhandled_error_handler
from chitram_api.routes import editor, health, media, projects
from chitram_api.settings import WEB_DIST

app = FastAPI(
    title="Chitram API",
    version="0.2.0",
    description="Typed HTTP API for the Chitram caption editor. Pipeline logic stays in the chitram package.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_exception_handler(ChitramError, chitram_error_handler)
app.include_router(health.router)
app.include_router(projects.router)
app.include_router(editor.router)
app.include_router(media.router)

dist = WEB_DIST or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "apps", "web", "dist")
if os.path.isdir(dist):
    assets = os.path.join(dist, "assets")
    if os.path.isdir(assets):
        app.mount("/assets", StaticFiles(directory=assets), name="assets")
    for folder in ("fonts", "assets"):
        path = os.path.join(dist, folder)
        if os.path.isdir(path) and folder != "assets":
            app.mount("/" + folder, StaticFiles(directory=path), name=folder)

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        candidate = os.path.join(dist, full_path)
        if full_path and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(os.path.join(dist, "index.html"))


def serve(host="127.0.0.1", port=8765):
    import uvicorn
    uvicorn.run("chitram_api.main:app", host=host, port=port, reload=False)
