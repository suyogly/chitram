"""Job worker process.

    python -m chitram_api.worker [--concurrency N] [--once]

Runs separately from the API. Each worker claims jobs from the durable queue,
renews its lease while a job runs, and finishes it. If a worker or the machine
dies mid-job, the lease expires and another worker picks the job up again.
Scale by starting more worker processes (or machines sharing the queue).
"""
import argparse
import logging
import os
import signal
import socket
import threading
import time
import uuid

from chitram_api import logging_setup, settings
from chitram_api.queue import get_queue

log = logging.getLogger("chitram.worker")


def run_kind(job):
    from chitram_api.services import processing
    if job["kind"] == "process":
        return processing.process_job(job["project_id"], job["tenant"])
    raise RuntimeError("unknown job kind: %s" % job["kind"])


class Worker:
    def __init__(self, concurrency=None, queue=None, poll_s=0.5):
        self.concurrency = concurrency or settings.worker_concurrency()
        self.queue = queue or get_queue()
        self.poll_s = poll_s
        self.id = "%s-%d-%s" % (socket.gethostname(), os.getpid(), uuid.uuid4().hex[:6])
        self.stop = threading.Event()
        self.active = {}
        self.lock = threading.Lock()

    def _heartbeat_loop(self):
        lease = settings.job_lease_seconds()
        while not self.stop.wait(max(1.0, lease / 3.0)):
            try:
                self.queue.worker_heartbeat(self.id)
                with self.lock:
                    jobs = list(self.active.values())
                for jid in jobs:
                    self.queue.heartbeat(jid, self.id, lease)
                for jid, status in self.queue.recover_stale(settings.job_max_attempts()):
                    log.warning("recovered stale job", extra={"queue_job": jid, "new_status": status})
            except Exception:
                log.exception("heartbeat failed")

    def _execute(self, job):
        lease = settings.job_lease_seconds()
        with self.lock:
            self.active[threading.get_ident()] = job["id"]
        self.queue.heartbeat(job["id"], self.id, lease)
        started = time.time()
        log.info("job started", extra={"queue_job": job["id"], "tenant": job["tenant"],
                                       "project": job["project_id"], "attempt": job["attempts"]})
        ok, error = True, None
        try:
            run_kind(job)
        except Exception as e:  # recorded on the job; the worker keeps going
            ok, error = False, "%s: %s" % (type(e).__name__, e)
            log.exception("job failed", extra={"queue_job": job["id"]})
        finally:
            with self.lock:
                self.active.pop(threading.get_ident(), None)
        recorded = self.queue.finish(job["id"], self.id, ok, error)
        log.info("job finished", extra={"queue_job": job["id"], "ok": ok, "recorded": recorded,
                                        "seconds": round(time.time() - started, 2)})

    def run(self, once=False):
        self.queue.register_worker(self.id, os.getpid(), socket.gethostname(), self.concurrency)
        hb = threading.Thread(target=self._heartbeat_loop, name="heartbeat", daemon=True)
        hb.start()
        slots = threading.BoundedSemaphore(self.concurrency)
        running = []
        log.info("worker started", extra={"worker": self.id, "concurrency": self.concurrency})
        try:
            while not self.stop.is_set():
                if not slots.acquire(timeout=self.poll_s):
                    continue
                job = None
                try:
                    self.queue.recover_stale(settings.job_max_attempts())
                    job = self.queue.claim(self.id, settings.job_lease_seconds())
                except Exception:
                    log.exception("claim failed")
                if job is None:
                    slots.release()
                    if once:
                        break
                    self.stop.wait(self.poll_s)
                    continue

                def task(j=job):
                    try:
                        self._execute(j)
                    finally:
                        slots.release()
                t = threading.Thread(target=task, name="job-" + job["id"][:8], daemon=True)
                t.start()
                running.append(t)
                running = [x for x in running if x.is_alive()]
                if once:
                    break
        finally:
            # finish in-flight jobs on shutdown; the launcher gives a grace period
            for t in running:
                t.join()
            self.stop.set()
            try:
                self.queue.unregister_worker(self.id)
            except Exception:
                pass
            log.info("worker stopped", extra={"worker": self.id})

    def request_stop(self, *_):
        self.stop.set()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="chitram-worker")
    ap.add_argument("--concurrency", type=int, default=None, help="jobs run at once in this worker")
    ap.add_argument("--once", action="store_true", help="run at most one job, then exit")
    a = ap.parse_args(argv)
    logging_setup.configure(settings.log_level())
    w = Worker(concurrency=a.concurrency)
    signal.signal(signal.SIGTERM, w.request_stop)
    signal.signal(signal.SIGINT, w.request_stop)
    w.run(once=a.once)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
