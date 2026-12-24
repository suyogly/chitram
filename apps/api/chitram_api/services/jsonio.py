"""JSON helpers for job-local editor files.

Writes are atomic (unique temp file + os.replace), and read-modify-write
sequences on one job are serialized with a lock file, so concurrent requests
handled by several API processes cannot lose each other's updates.
"""
import contextlib
import json
import os
import tempfile
import threading
import time

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX
    fcntl = None

_thread_locks = {}
_thread_locks_guard = threading.Lock()
_depth = threading.local()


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
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise


@contextlib.contextmanager
def job_lock(d, name=".editor.lock"):
    """Exclusive lock for one job directory, across threads and processes."""
    key = os.path.join(os.path.abspath(d), name)
    with _thread_locks_guard:
        tlock = _thread_locks.setdefault(key, threading.RLock())
    with tlock:
        held = getattr(_depth, "held", None)
        if held is None:
            held = _depth.held = set()
        if fcntl is None or key in held:
            # flock is per open file description: a nested lock on a second fd
            # would deadlock, so re-entry in the same thread reuses the outer lock.
            yield
            return
        path = os.path.join(d, name)
        fh = open(path, "a+")
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            held.add(key)
            yield
        finally:
            held.discard(key)
            with contextlib.suppress(OSError):
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            fh.close()
