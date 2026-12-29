"""chitram CLI: same steps as the MCP tools."""
import argparse
import json
import sys

from . import pipeline


def main(argv=None):
    ap = argparse.ArgumentParser(prog="chitram")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    p = sub.add_parser("create-job"); p.add_argument("source"); p.add_argument("--job-id"); p.add_argument("--tenant", default="local")
    p = sub.add_parser("list-jobs"); p.add_argument("--tenant", default="local")
    for name in ("status", "transcribe", "normalize", "analyze-cut", "apply-cut", "build-captions", "render-captions", "verify",
                 "make-vertical", "timeline"):
        p = sub.add_parser(name); p.add_argument("job"); p.add_argument("--tenant", default="local")
        if name in ("analyze-cut", "apply-cut", "build-captions"):
            p.add_argument("--transcript"); p.add_argument("--romanized"); p.add_argument("--devanagari")
        if name == "apply-cut":
            p.add_argument("--decisions"); p.add_argument("--no-render", action="store_true")
    p = sub.add_parser("set-decisions"); p.add_argument("job"); p.add_argument("decisions"); p.add_argument("--tenant", default="local")
    p = sub.add_parser("apply-corrections"); p.add_argument("job"); p.add_argument("corrections"); p.add_argument("--tenant", default="local")
    p = sub.add_parser("probe-audio"); p.add_argument("path")
    p = sub.add_parser("probe-aspect"); p.add_argument("source")
    p = sub.add_parser("edit-timeline"); p.add_argument("job"); p.add_argument("edits"); p.add_argument("--tenant", default="local")
    p = sub.add_parser("edit-caption-text"); p.add_argument("job"); p.add_argument("version"); p.add_argument("text")
    p.add_argument("--group", type=int); p.add_argument("--token-index", type=int); p.add_argument("--word", type=int)
    p.add_argument("--tenant", default="local")
    p = sub.add_parser("set-caption-position"); p.add_argument("job"); p.add_argument("x", type=float); p.add_argument("y", type=float)
    p.add_argument("--group", type=int); p.add_argument("--tenant", default="local")
    p = sub.add_parser("set-caption-style"); p.add_argument("job"); p.add_argument("patch"); p.add_argument("--tenant", default="local")
    p.add_argument("--groups", help="comma-separated group indices; omit for the whole video")
    p = sub.add_parser("editor"); p.add_argument("job"); p.add_argument("--tenant", default="local")
    p.add_argument("--host", default="127.0.0.1"); p.add_argument("--port", type=int, default=8765)
    p = sub.add_parser("serve"); p.add_argument("--host", default="127.0.0.1"); p.add_argument("--port", type=int, default=8765)
    p = sub.add_parser("seed-demo"); p.add_argument("--tenant", default="local")
    sub.add_parser("mcp")
    from . import launcher
    launcher.add_parsers(sub)
    a = ap.parse_args(argv)
    if a.cmd == "start":
        return launcher.start(a)
    if a.cmd == "worker":
        return launcher.worker(a)
    if a.cmd == "stop":
        return launcher.stop(a)
    t = getattr(a, "tenant", "local")
    try:
        if a.cmd == "doctor": out = pipeline.doctor()
        elif a.cmd == "create-job": out = pipeline.create_job(a.source, a.job_id, t)
        elif a.cmd == "list-jobs": out = pipeline.list_jobs(t)
        elif a.cmd == "status": out = pipeline.job_status(a.job, t)
        elif a.cmd == "transcribe": out = pipeline.transcribe(a.job, t)
        elif a.cmd == "normalize": out = pipeline.normalize(a.job, t)
        elif a.cmd == "analyze-cut": out = pipeline.analyze_cut(a.job, t, a.transcript, a.romanized, a.devanagari)
        elif a.cmd == "set-decisions": out = pipeline.set_cut_decisions(a.job, a.decisions, t)
        elif a.cmd == "apply-corrections": out = pipeline.apply_corrections(a.job, a.corrections, t)
        elif a.cmd == "apply-cut": out = pipeline.apply_cut(a.job, t, a.decisions, not a.no_render, a.transcript, a.romanized, a.devanagari)
        elif a.cmd == "build-captions": out = pipeline.build_captions(a.job, t, a.romanized, a.devanagari)
        elif a.cmd == "render-captions": out = pipeline.render_captions(a.job, t)
        elif a.cmd == "verify": out = pipeline.verify(a.job, t)
        elif a.cmd == "probe-audio": out = pipeline.probe_audio(a.path)
        elif a.cmd == "probe-aspect": out = pipeline.probe_aspect(source=a.source)
        elif a.cmd == "make-vertical": out = pipeline.make_vertical(a.job, t)
        elif a.cmd == "timeline":
            from . import timeline as timeline_mod
            out = timeline_mod.get_timeline(a.job, t)
        elif a.cmd == "edit-timeline":
            from . import timeline as timeline_mod
            payload = json.loads(a.edits) if a.edits.strip().startswith("{") or a.edits.strip().startswith("[") else json.load(open(a.edits))
            if isinstance(payload, list):
                out = timeline_mod.edit_timeline(a.job, ops=payload, tenant=t)
            else:
                out = timeline_mod.edit_timeline(a.job, ops=payload.get("ops"), keep_ranges=payload.get("keep_ranges"), tenant=t)
        elif a.cmd == "edit-caption-text":
            from . import captions_edit
            out = captions_edit.edit_caption_text(a.job, a.version, a.text, t, a.group, a.token_index, a.word)
        elif a.cmd == "set-caption-position":
            from . import captions_edit
            out = captions_edit.set_caption_position(a.job, a.x, a.y, t, a.group)
        elif a.cmd == "set-caption-style":
            from . import captions_edit
            patch = json.loads(a.patch) if a.patch.strip().startswith("{") else json.load(open(a.patch))
            groups = [int(x) for x in a.groups.split(",")] if a.groups else None
            out = captions_edit.set_caption_style(a.job, patch, t, groups)
        elif a.cmd == "editor":
            from . import editor
            editor.serve_forever(a.job, t, a.host, a.port)
            return 0
        elif a.cmd == "serve":
            import os, sys
            api_root = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "apps", "api")
            if api_root not in sys.path:
                sys.path.insert(0, api_root)
            from chitram_api.main import serve
            serve(a.host, a.port)
            return 0
        elif a.cmd == "seed-demo":
            import os, sys
            api_root = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "apps", "api")
            if api_root not in sys.path:
                sys.path.insert(0, api_root)
            from chitram_api.services import seed
            out = seed.seed_demo(t)
        elif a.cmd == "mcp":
            import os, runpy
            from . import config
            runpy.run_path(os.path.join(config.REPO_ROOT, "mcp", "server.py"), run_name="__main__")
            return 0
    except pipeline.ChitramError as e:
        print("error:", e, file=sys.stderr)
        return 1
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def mcp_main():
    """Console-script entry point for the MCP server."""
    import os, runpy
    from . import config
    runpy.run_path(os.path.join(config.REPO_ROOT, "mcp", "server.py"), run_name="__main__")
