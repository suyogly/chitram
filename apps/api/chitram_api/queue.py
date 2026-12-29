"""Durable job queue.

The API only enqueues; separate worker processes (`python -m chitram_api.worker`
or the workers started by `chitram start`) claim and run jobs. The queue is
stored in SQLite (WAL mode) so jobs survive an API or worker restart, and any
number of API processes and workers on one machine can share it.

`JobQueue` is the interface the rest of the API uses. A hosted deployment can
swap in Redis, SQS or Postgres by providing another class with the same methods.
"""
import json
import os
import socket
import sqlite3
import time
import uuid
from contextlib import contextmanager

from chitram_api import settings

ACTIVE = ("queued", "running")


class JobQueue:
    """Interface for a durable queue. Times are epoch seconds."""

    def enqueue(self, tenant, project_id, kind="process", payload=None):
        raise NotImplementedError

    def claim(self, worker_id, lease_s):
        raise NotImplementedError

    def heartbeat(self, job_id, worker_id, lease_s):
        raise NotImplementedError

    def finish(self, job_id, worker_id, ok, error=None):
        raise NotImplementedError

    def recover_stale(self, max_attempts):
        raise NotImplementedError

    def get(self, job_id):
        raise NotImplementedError

    def latest_for(self, tenant, project_id, kind=None):
        raise NotImplementedError

    def stats(self):
        raise NotImplementedError

    def ping(self):
        raise NotImplementedError


_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    tenant TEXT NOT NULL,
    project_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    worker_id TEXT,
    lease_expires REAL,
    error TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, created_at);
CREATE INDEX IF NOT EXISTS jobs_project ON jobs(tenant, project_id, created_at);
CREATE TABLE IF NOT EXISTS workers (
    worker_id TEXT PRIMARY KEY,
    pid INTEGER,
    host TEXT,
    concurrency INTEGER,
    started_at REAL NOT NULL,
    heartbeat_at REAL NOT NULL
);
"""


def _row(r):
    if r is None:
        return None
    d = dict(r)
    if d.get("payload"):
        try:
            d["payload"] = json.loads(d["payload"])
        except ValueError:
            pass
    return d


class SqliteJobQueue(JobQueue):
    def __init__(self, path=None):
        self.path = path or settings.queue_path()
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with self._conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(_SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA synchronous=NORMAL")
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _write(self):
        """Serialized write transaction (BEGIN IMMEDIATE takes the reserved lock)."""
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise

    def enqueue(self, tenant, project_id, kind="process", payload=None):
        now = time.time()
        with self._write() as c:
            existing = c.execute(
                "SELECT * FROM jobs WHERE tenant=? AND project_id=? AND kind=? AND status IN ('queued','running')"
                " ORDER BY created_at DESC LIMIT 1", (tenant, project_id, kind)).fetchone()
            if existing:
                return _row(existing)
            jid = uuid.uuid4().hex
            c.execute(
                "INSERT INTO jobs (id, tenant, project_id, kind, payload, status, created_at, updated_at)"
                " VALUES (?,?,?,?,?,'queued',?,?)",
                (jid, tenant, project_id, kind, json.dumps(payload or {}), now, now))
            return _row(c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())

    def claim(self, worker_id, lease_s):
        now = time.time()
        with self._write() as c:
            row = c.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if not row:
                return None
            c.execute(
                "UPDATE jobs SET status='running', worker_id=?, lease_expires=?, attempts=attempts+1,"
                " started_at=?, updated_at=? WHERE id=? AND status='queued'",
                (worker_id, now + lease_s, now, now, row["id"]))
            return _row(c.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone())

    def heartbeat(self, job_id, worker_id, lease_s):
        now = time.time()
        with self._write() as c:
            cur = c.execute(
                "UPDATE jobs SET lease_expires=?, updated_at=? WHERE id=? AND worker_id=? AND status='running'",
                (now + lease_s, now, job_id, worker_id))
            return cur.rowcount == 1

    def finish(self, job_id, worker_id, ok, error=None):
        now = time.time()
        with self._write() as c:
            cur = c.execute(
                "UPDATE jobs SET status=?, error=?, finished_at=?, updated_at=?, lease_expires=NULL"
                " WHERE id=? AND worker_id=? AND status='running'",
                ("succeeded" if ok else "failed", None if ok else (error or "failed")[:4000], now, now, job_id, worker_id))
            return cur.rowcount == 1

    def recover_stale(self, max_attempts):
        """Requeue (or fail, after max_attempts) running jobs whose lease expired."""
        now = time.time()
        recovered = []
        with self._write() as c:
            rows = c.execute(
                "SELECT id, attempts FROM jobs WHERE status='running' AND lease_expires IS NOT NULL AND lease_expires < ?",
                (now,)).fetchall()
            for r in rows:
                if r["attempts"] >= max_attempts:
                    c.execute("UPDATE jobs SET status='failed', error=?, finished_at=?, updated_at=?, lease_expires=NULL"
                              " WHERE id=?", ("worker stopped responding (max attempts reached)", now, now, r["id"]))
                    recovered.append((r["id"], "failed"))
                else:
                    c.execute("UPDATE jobs SET status='queued', worker_id=NULL, lease_expires=NULL, updated_at=?"
                              " WHERE id=?", (now, r["id"]))
                    recovered.append((r["id"], "queued"))
        return recovered

    def get(self, job_id):
        with self._conn() as c:
            return _row(c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def latest_for(self, tenant, project_id, kind=None):
        with self._conn() as c:
            if kind:
                r = c.execute("SELECT * FROM jobs WHERE tenant=? AND project_id=? AND kind=?"
                              " ORDER BY created_at DESC LIMIT 1", (tenant, project_id, kind)).fetchone()
            else:
                r = c.execute("SELECT * FROM jobs WHERE tenant=? AND project_id=?"
                              " ORDER BY created_at DESC LIMIT 1", (tenant, project_id)).fetchone()
            return _row(r)

    def position(self, job_id):
        """How many queued jobs are ahead of this one (0 = next)."""
        with self._conn() as c:
            r = c.execute("SELECT created_at, status FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not r or r["status"] != "queued":
                return None
            n = c.execute("SELECT COUNT(*) FROM jobs WHERE status='queued' AND created_at < ?", (r["created_at"],)).fetchone()
            return int(n[0])

    def stats(self):
        """Queue depth by status and the workers that are still alive."""
        workers = self.live_workers(max(30.0, settings.job_lease_seconds()))
        with self._conn() as c:
            counts = {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
        return {"counts": counts, "workers": workers}

    @staticmethod
    def _dead_locally(row):
        """A worker on this host whose process no longer exists (killed, crashed)."""
        pid, host = row["pid"], row["host"]
        if not pid or host != socket.gethostname():
            return False
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            return True
        except OSError:
            return False
        return False

    def ping(self):
        with self._conn() as c:
            c.execute("SELECT 1").fetchone()
        return True

    # worker registry, used by readiness and status reporting
    def register_worker(self, worker_id, pid, host, concurrency):
        now = time.time()
        with self._write() as c:
            c.execute("INSERT OR REPLACE INTO workers (worker_id, pid, host, concurrency, started_at, heartbeat_at)"
                      " VALUES (?,?,?,?,?,?)", (worker_id, pid, host, concurrency, now, now))

    def worker_heartbeat(self, worker_id):
        with self._write() as c:
            c.execute("UPDATE workers SET heartbeat_at=? WHERE worker_id=?", (time.time(), worker_id))

    def unregister_worker(self, worker_id):
        with self._write() as c:
            c.execute("DELETE FROM workers WHERE worker_id=?", (worker_id,))

    def live_workers(self, stale_after_s):
        """Workers with a recent heartbeat whose process is still alive; dead rows are removed."""
        cutoff = time.time() - stale_after_s
        with self._conn() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM workers ORDER BY started_at")]
        live, dead = [], []
        for r in rows:
            if r["heartbeat_at"] < cutoff or self._dead_locally(r):
                dead.append(r["worker_id"])
            else:
                live.append(r)
        if dead:
            with self._write() as c:
                c.executemany("DELETE FROM workers WHERE worker_id=?", [(w,) for w in dead])
        return live


_queue = None
_queue_path = None


def get_queue():
    """Process-wide queue instance, recreated if the configured path changes."""
    global _queue, _queue_path
    path = settings.queue_path()
    if _queue is None or _queue_path != path:
        _queue = SqliteJobQueue(path)
        _queue_path = path
    return _queue
