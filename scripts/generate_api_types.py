#!/usr/bin/env python3
"""Generate the web app's API types from the FastAPI OpenAPI document.

    python3 scripts/generate_api_types.py          # rewrite apps/web/src/api/schema.d.ts
    python3 scripts/generate_api_types.py --check  # exit 1 if the committed file is out of date

The FastAPI pydantic models (apps/api/chitram_api/schemas.py) are the single
source of truth. Standard library only, so no Node tooling or network is needed.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "apps", "api"))

OUT = os.path.join(ROOT, "apps", "web", "src", "api", "schema.d.ts")


def ref_name(ref):
    return ref.rsplit("/", 1)[-1]


def ts(schema):
    if schema is None or schema == {}:
        return "unknown"
    if "$ref" in schema:
        return ref_name(schema["$ref"])
    if "const" in schema:
        return json.dumps(schema["const"])
    if "enum" in schema:
        return " | ".join(json.dumps(v) for v in schema["enum"])
    for key in ("anyOf", "oneOf"):
        if key in schema:
            parts = []
            for s in schema[key]:
                t = ts(s)
                if t not in parts:
                    parts.append(t)
            return " | ".join(parts)
    if "allOf" in schema:
        return " & ".join(ts(s) for s in schema["allOf"])
    t = schema.get("type")
    if isinstance(t, list):
        return " | ".join("null" if x == "null" else ts(dict(schema, type=x)) for x in t)
    if t == "null":
        return "null"
    if t in ("integer", "number"):
        return "number"
    if t == "boolean":
        return "boolean"
    if t == "string":
        return "string"
    if t == "array":
        item = ts(schema.get("items", {}))
        return "(%s)[]" % item if " " in item else item + "[]"
    if t == "object" or "properties" in schema or "additionalProperties" in schema:
        props = schema.get("properties")
        extra = schema.get("additionalProperties")
        if props:
            return "{ " + "; ".join(prop(k, v, k in schema.get("required", [])) for k, v in props.items()) + " }"
        if isinstance(extra, dict):
            return "Record<string, %s>" % ts(extra)
        return "Record<string, unknown>"
    return "unknown"


def prop(name, schema, required):
    key = name if name.isidentifier() else json.dumps(name)
    return "%s%s: %s" % (key, "" if required else "?", ts(schema))


def generate():
    os.environ.setdefault("CHITRAM_JOBS_DIR", os.path.join(ROOT, "data", "jobs"))
    from chitram_api.main import app
    spec = app.openapi()
    lines = [
        "// Generated from the FastAPI OpenAPI document by scripts/generate_api_types.py.",
        "// Do not edit by hand. Regenerate with: npm run gen:api (in apps/web).",
        "",
    ]
    for name in sorted(spec.get("components", {}).get("schemas", {})):
        schema = spec["components"]["schemas"][name]
        if schema.get("type") == "object" or "properties" in schema:
            lines.append("export interface %s {" % name)
            required = set(schema.get("required", []))
            for k, v in schema.get("properties", {}).items():
                lines.append("  " + prop(k, v, k in required) + ";")
            extra = schema.get("additionalProperties")
            if extra is True or isinstance(extra, dict):
                lines.append("  [key: string]: %s;" % ("unknown" if extra is True else ts(extra)))
            lines.append("}")
        else:
            lines.append("export type %s = %s;" % (name, ts(schema)))
        lines.append("")
    return "\n".join(lines)


def _candidates():
    """Interpreters that may have the API dependencies, in priority order."""
    seen = {os.path.abspath(sys.executable)}
    out = []

    def add(p):
        if p and os.path.isfile(p) and os.path.abspath(p) not in seen:
            seen.add(os.path.abspath(p))
            out.append(p)

    add(os.environ.get("CHITRAM_API_PYTHON"))
    names = ("python", "python3") if os.name != "nt" else ("python.exe",)
    roots = [ROOT, os.path.join(ROOT, "apps", "api")]
    for root in roots:
        for venv in (".venv", "venv", ".venv-api"):
            for sub in ("bin", "Scripts"):
                for n in names:
                    add(os.path.join(root, venv, sub, n))
    # any python3 on PATH, for a virtualenv that is activated but not named .venv
    for d in os.environ.get("PATH", "").split(os.pathsep):
        for n in names:
            add(os.path.join(d, n))
    return out


def _has_fastapi(python):
    import subprocess
    try:
        return subprocess.run([python, "-c", "import fastapi, pydantic"], capture_output=True,
                              timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _reexec_with_api_python():
    """The API needs FastAPI; if this interpreter lacks it, use a Python that has it."""
    try:
        import fastapi  # noqa: F401
        return
    except ImportError:
        pass
    if os.environ.get("CHITRAM_API_TYPES_REEXEC") == "1":
        return
    for cand in _candidates():
        if _has_fastapi(cand):
            os.environ["CHITRAM_API_TYPES_REEXEC"] = "1"
            os.execv(cand, [cand, os.path.abspath(__file__)] + sys.argv[1:])
    print("FastAPI is not installed for %s and no Python with the API dependencies was found. "
          "Create one with: python3 -m venv .venv && .venv/bin/pip install -e '.[web]' "
          "(or set CHITRAM_API_PYTHON)." % sys.executable, file=sys.stderr)
    raise SystemExit(2)


def main():
    _reexec_with_api_python()
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    text = generate()
    if a.check:
        current = open(OUT, encoding="utf-8").read() if os.path.isfile(OUT) else ""
        if current != text:
            print("apps/web/src/api/schema.d.ts is out of date with the API. Run: npm run gen:api", file=sys.stderr)
            return 1
        print("API types are up to date")
        return 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote", os.path.relpath(OUT, ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
