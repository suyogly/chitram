"""Smallest local editor: timeline, caption text, drag position, style.

Serves a single HTML page and a JSON API on localhost. There is no polished UI;
this exists so the editing actions are usable and testable.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import captions_edit, pipeline, style as stylemod, timeline
from .pipeline import ChitramError, cut_output, job_dir, load_state

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "editor_static", "index.html")


def _json_body(handler):
    n = int(handler.headers.get("Content-Length") or 0)
    raw = handler.rfile.read(n) if n else b"{}"
    if not raw:
        return {}
    return json.loads(raw.decode("utf-8"))


def make_handler(job, tenant="local"):
    d = job_dir(job, tenant)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _send(self, code, body, content_type="application/json"):
            data = body if isinstance(body, (bytes, bytearray)) else (
                body.encode("utf-8") if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            )
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlparse(self.path).path
            try:
                if path in ("/", "/index.html"):
                    html = open(PAGE, encoding="utf-8").read()
                    return self._send(200, html, "text/html; charset=utf-8")
                if path == "/api/state":
                    return self._send(200, editor_state(job, tenant))
                if path == "/preview.mp4":
                    video = _preview_video(d)
                    if not video:
                        return self._send(404, {"error": "no preview video"})
                    data = open(video, "rb").read()
                    return self._send(200, data, "video/mp4")
                return self._send(404, {"error": "not found"})
            except Exception as e:
                return self._send(500, {"error": str(e)})

        def do_POST(self):
            path = urlparse(self.path).path
            try:
                body = _json_body(self)
                if path == "/api/timeline":
                    out = timeline.edit_timeline(job, ops=body.get("ops"), keep_ranges=body.get("keep_ranges"),
                                                 tenant=tenant, recut=body.get("recut", True),
                                                 rebuild_captions=body.get("rebuild_captions", True))
                    return self._send(200, out)
                if path == "/api/caption-text":
                    out = captions_edit.edit_caption_text(
                        job, body["version"], body["text"], tenant=tenant,
                        group=body.get("group"), token_index=body.get("token_index"), word=body.get("word"))
                    return self._send(200, out)
                if path == "/api/caption-position":
                    out = captions_edit.set_caption_position(
                        job, body["x"], body["y"], tenant=tenant, group=body.get("group"))
                    return self._send(200, out)
                if path == "/api/style":
                    out = captions_edit.set_caption_style(
                        job, body.get("patch") or body, tenant=tenant, groups=body.get("groups"))
                    return self._send(200, out)
                if path == "/api/make-vertical":
                    out = pipeline.make_vertical(job, tenant)
                    return self._send(200, out)
                return self._send(404, {"error": "not found"})
            except ChitramError as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                return self._send(500, {"error": str(e)})

    return Handler


def _preview_video(d):
    cut = cut_output(d)
    if os.path.isfile(cut):
        return cut
    st = load_state(d)
    for p in (st.get("working_source"), st.get("source")):
        if p and os.path.isfile(p):
            return p
    return None


def editor_state(job, tenant="local"):
    d = job_dir(job, tenant)
    st = load_state(d)
    groups = {}
    for v in ("romanized", "devanagari"):
        p = os.path.join(d, "captions-" + v, "groups.json")
        if os.path.isfile(p):
            groups[v] = json.load(open(p, encoding="utf-8"))
    return {
        "job": st.get("job_id"),
        "aspect": st.get("aspect"),
        "vertical": st.get("vertical"),
        "timeline": timeline.get_timeline(job, tenant),
        "groups": groups,
        "caption_edits": captions_edit.load_edits(d),
        "style": stylemod.load_style(d),
        "preview": bool(_preview_video(d)),
    }


def serve(job, tenant="local", host="127.0.0.1", port=8765):
    httpd = ThreadingHTTPServer((host, int(port)), make_handler(job, tenant))
    return httpd


def serve_forever(job, tenant="local", host="127.0.0.1", port=8765):
    httpd = serve(job, tenant, host, port)
    print("Chitram editor: http://%s:%s/  (job %s)" % (host, port, job), flush=True)
    httpd.serve_forever()
