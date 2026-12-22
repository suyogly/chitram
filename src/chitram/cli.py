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
    for name in ("status", "transcribe", "normalize", "analyze-cut", "apply-cut", "build-captions", "render-captions", "verify"):
        p = sub.add_parser(name); p.add_argument("job"); p.add_argument("--tenant", default="local")
        if name in ("analyze-cut", "apply-cut", "build-captions"):
            p.add_argument("--transcript"); p.add_argument("--romanized"); p.add_argument("--devanagari")
        if name == "apply-cut":
            p.add_argument("--decisions"); p.add_argument("--no-render", action="store_true")
    p = sub.add_parser("set-decisions"); p.add_argument("job"); p.add_argument("decisions"); p.add_argument("--tenant", default="local")
    p = sub.add_parser("apply-corrections"); p.add_argument("job"); p.add_argument("corrections"); p.add_argument("--tenant", default="local")
    p = sub.add_parser("probe-audio"); p.add_argument("path")
    p = sub.add_parser("serve"); p.add_argument("--host", default="127.0.0.1"); p.add_argument("--port", type=int, default=8765)
    p = sub.add_parser("seed-demo"); p.add_argument("--tenant", default="local")
    sub.add_parser("mcp")
    a = ap.parse_args(argv)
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
        elif a.cmd == "serve":
            from .webapp import serve
            serve(a.host, a.port)
            return 0
        elif a.cmd == "seed-demo":
            from . import editor
            out = editor.seed_demo(t)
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
