"""HTTP server for the Chitram web UI. Serves web/ and a JSON API over the pipeline."""
from __future__ import annotations

import json
import mimetypes
import os
import posixpath
import re
import traceback
import urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

from . import config, pipeline, webui as editor

WEB_ROOT = os.path.join(config.REPO_ROOT, "web")
TENANT = os.environ.get("CHITRAM_TENANT", "local")


def _json(handler, code, payload):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _read_json(handler):
    n = int(handler.headers.get("Content-Length") or 0)
    if n <= 0:
        return {}
    raw = handler.rfile.read(n)
    if not raw:
        return {}
    return json.loads(raw.decode("utf-8"))


def _parse_multipart(handler):
    ctype = handler.headers.get("Content-Type", "")
    n = int(handler.headers.get("Content-Length") or 0)
    body = handler.rfile.read(n)
    if "boundary=" not in ctype:
        raise pipeline.ChitramError("expected multipart upload")
    boundary = ctype.split("boundary=", 1)[1].strip().encode("utf-8")
    parts = body.split(b"--" + boundary)
    for part in parts:
        if b"Content-Disposition" not in part:
            continue
        head, _, data = part.partition(b"\r\n\r\n")
        if not data:
            continue
        if data.endswith(b"\r\n"):
            data = data[:-2]
        disp = head.decode("utf-8", "replace")
        filename = "upload.mp4"
        m = re.search(r'filename="([^"]+)"', disp) or re.search(r"filename=([^;\r\n]+)", disp)
        if m:
            filename = m.group(1).strip().strip('"')
        return filename, data
    raise pipeline.ChitramError("no file in upload")


def _safe_join(root, rel):
    rel = posixpath.normpath(rel).lstrip("/")
    path = os.path.abspath(os.path.join(root, rel))
    if not path.startswith(os.path.abspath(root)):
        raise pipeline.ChitramError("invalid path")
    return path


class Handler(BaseHTTPRequestHandler):
    server_version = "ChitramUI/0.1"

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        try:
            self._route("GET")
        except pipeline.ChitramError as e:
            _json(self, 400, {"error": str(e)})
        except Exception as e:
            traceback.print_exc()
            _json(self, 500, {"error": str(e)})

    def do_POST(self):
        try:
            self._route("POST")
        except pipeline.ChitramError as e:
            _json(self, 400, {"error": str(e)})
        except Exception as e:
            traceback.print_exc()
            _json(self, 500, {"error": str(e)})

    def do_PUT(self):
        try:
            self._route("PUT")
        except pipeline.ChitramError as e:
            _json(self, 400, {"error": str(e)})
        except Exception as e:
            traceback.print_exc()
            _json(self, 500, {"error": str(e)})

    def _route(self, method):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if path == "/api/health":
            return _json(self, 200, {"ok": True, "doctor": pipeline.doctor()})
        if path == "/api/projects" and method == "GET":
            return _json(self, 200, editor.list_projects(TENANT))
        if path == "/api/projects" and method == "POST":
            filename, data = _parse_multipart(self)
            card = editor.create_from_upload(filename, data, TENANT)
            return _json(self, 200, card)
        if path == "/api/seed-demo" and method == "POST":
            return _json(self, 200, editor.seed_demo(TENANT))

        parts = [p for p in path.split("/") if p]
        if len(parts) >= 3 and parts[0] == "api" and parts[1] == "projects":
            job = urllib.parse.unquote(parts[2])
            rest = parts[3:]
            return self._project(method, job, rest, qs)

        if method == "GET":
            return self._static(path)
        _json(self, 404, {"error": "not found"})

    def _project(self, method, job, rest, qs):
        d = pipeline.job_dir(job, TENANT)
        if not rest and method == "GET":
            return _json(self, 200, editor.project_card(job, TENANT))
        if rest == ["editor"] and method == "GET":
            return _json(self, 200, editor.editor_payload(job, TENANT))
        if rest == ["editor"] and method in ("PUT", "POST"):
            return _json(self, 200, editor.apply_patch(job, _read_json(self), TENANT))
        if rest == ["undo"] and method == "POST":
            return _json(self, 200, editor.undo(job, TENANT))
        if rest == ["redo"] and method == "POST":
            return _json(self, 200, editor.redo(job, TENANT))
        if rest == ["split"] and method == "POST":
            body = _read_json(self)
            return _json(self, 200, editor.split_at(job, body.get("t") or 0, TENANT))
        if rest == ["delete"] and method == "POST":
            return _json(self, 200, editor.delete_selected(job, TENANT))
        if rest == ["captions"] and method == "POST":
            body = _read_json(self)
            return _json(self, 200, editor.add_caption(job, body.get("text"), body.get("start") or 0,
                                                       body.get("end") or 1, TENANT))
        if rest == ["pacing"] and method == "POST":
            return _json(self, 200, editor.apply_pacing(job, _read_json(self), TENANT))
        if rest == ["process"] and method == "POST":
            return _json(self, 200, editor.start_process(job, TENANT))
        if rest == ["status"] and method == "GET":
            return _json(self, 200, editor.job_progress(d))
        if len(rest) == 3 and rest[0] == "cuts" and rest[2] == "restore" and method == "POST":
            return _json(self, 200, editor.restore_cut(job, rest[1], TENANT))
        if len(rest) == 3 and rest[0] == "cuts" and rest[2] == "keep" and method == "POST":
            return _json(self, 200, editor.keep_cut(job, rest[1], TENANT))
        if rest == ["export"] and method == "POST":
            result = editor.export_video(job, _read_json(self), TENANT)
            result["download"] = "/api/projects/%s/exports/%s" % (job, urllib.parse.quote(result["filename"]))
            return _json(self, 200, result)
        if rest == ["srt"] and method == "GET":
            state = editor.load_state(job, TENANT)
            version = (qs.get("script") or [state.get("script") or "romanized"])[0]
            groups = editor.groups_for_export(state, version)
            body = editor.to_srt(groups).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/x-subrip; charset=utf-8")
            self.send_header("Content-Disposition", "attachment; filename=%s_%s.srt" % (job, version))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if rest[:1] == ["media"] and method == "GET":
            kind = rest[1] if len(rest) > 1 else "preview"
            if kind == "preview":
                return self._send_file(editor.preview_video(d), "video/mp4")
            if kind == "thumb":
                p = editor.ensure_thumb(d)
                return self._send_file(p, "image/jpeg")
            if kind == "thumbs" and len(rest) > 2:
                p = os.path.join(editor.media_dir(d), "thumbs", os.path.basename(rest[2]))
                return self._send_file(p, "image/jpeg")
        if rest[:1] == ["exports"] and method == "GET" and len(rest) > 1:
            p = os.path.join(d, "exports", os.path.basename(rest[1]))
            mime = "video/mp4" if p.endswith(".mp4") else "application/x-subrip"
            return self._send_file(p, mime, download=True)
        _json(self, 404, {"error": "not found"})

    def _static(self, path):
        if path == "/":
            path = "/index.html"
        rel = path.lstrip("/")
        full = _safe_join(WEB_ROOT, rel)
        if os.path.isdir(full):
            full = os.path.join(full, "index.html")
        if not os.path.isfile(full):
            self.send_error(404)
            return
        mime = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if full.endswith(".js"):
            mime = "application/javascript"
        if full.endswith(".css"):
            mime = "text/css"
        self._send_file(full, mime)

    def _send_file(self, path, mime, download=False):
        if not path or not os.path.isfile(path):
            self.send_error(404)
            return
        size = os.path.getsize(path)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        code = 200
        if rng and rng.startswith("bytes="):
            spec = rng.split("=", 1)[1]
            a, _, b = spec.partition("-")
            if a:
                start = int(a)
            if b:
                end = int(b)
            end = min(end, size - 1)
            code = 206
        length = end - start + 1
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        if download:
            self.send_header("Content-Disposition", "attachment; filename=%s" % os.path.basename(path))
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                chunk = f.read(min(1 << 20, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


def serve(host="127.0.0.1", port=8765):
    httpd = ThreadingHTTPServer((host, port), Handler)
    print("Chitram UI http://%s:%d" % (host, port), flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    serve()
