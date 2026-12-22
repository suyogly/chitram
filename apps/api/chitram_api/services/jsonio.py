"""JSON helpers for job-local editor files."""
import json
import os
import time

def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def editor_path(d):
    return os.path.join(d, "editor.json")


def media_dir(d):
    p = os.path.join(d, "ui")
    os.makedirs(p, exist_ok=True)
    return p


def _read_json(path, default=None):
    if not os.path.isfile(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


