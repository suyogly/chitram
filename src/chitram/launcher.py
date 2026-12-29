"""`chitram start`: run the whole editor with one command.

Starts the FastAPI backend (which also serves the built web app), one or more
job worker processes, and, with --dev, the Vite dev server. Everything is shut
down cleanly on Ctrl+C or SIGTERM. A job worker that dies is restarted, up to
--worker-restart-limit times per --worker-restart-window seconds.

    chitram start                 # API + workers + built frontend
    chitram start --dev           # API + workers + Vite dev server (/api proxy)
    chitram start --workers 2 --port 8765
    chitram worker                # run only a worker (to scale out)
"""
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

from . import config

API_ROOT = os.path.join(config.REPO_ROOT, "apps", "api")
WEB_ROOT = os.path.join(config.REPO_ROOT, "apps", "web")


def _say(msg):
    print("[chitram] " + msg, flush=True)


def port_free(host, port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


def pick_port(host, preferred):
    if preferred and port_free(host, preferred):
        return preferred
    if preferred:
        _say("port %d is busy, picking a free one" % preferred)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def _newest_mtime(paths):
    newest = 0.0
    for p in paths:
        if os.path.isfile(p):
            newest = max(newest, os.path.getmtime(p))
        elif os.path.isdir(p):
            for root, _dirs, files in os.walk(p):
                for f in files:
                    newest = max(newest, os.path.getmtime(os.path.join(root, f)))
    return newest


def ensure_frontend_built(rebuild=False):
    dist_index = os.path.join(WEB_ROOT, "dist", "index.html")
    sources = [os.path.join(WEB_ROOT, x) for x in
               ("src", "public", "index.html", "package.json", "vite.config.ts", "tsconfig.json")]
    if os.path.isfile(dist_index) and not rebuild and os.path.getmtime(dist_index) >= _newest_mtime(sources):
        return True
    npm = shutil.which("npm")
    if not npm:
        _say("Node.js/npm was not found. Install Node 20+ and run: cd apps/web && npm install && npm run build")
        return False
    if not os.path.isdir(os.path.join(WEB_ROOT, "node_modules")):
        _say("installing frontend dependencies (npm install)...")
        if subprocess.run([npm, "install", "--no-audit", "--no-fund"], cwd=WEB_ROOT).returncode != 0:
            _say("npm install failed")
            return False
    _say("building frontend...")
    if subprocess.run([npm, "run", "build"], cwd=WEB_ROOT).returncode != 0:
        _say("frontend build failed")
        return False
    return os.path.isfile(dist_index)


def _api_python():
    try:
        import fastapi  # noqa: F401
        import uvicorn  # noqa: F401
        return sys.executable
    except ImportError:
        pass
    for cand in (os.path.join(config.REPO_ROOT, ".venv", "bin", "python"),):
        if os.path.isfile(cand) and subprocess.run(
                [cand, "-c", "import fastapi, uvicorn"], capture_output=True).returncode == 0:
            return cand
    return None


def _wait_http(url, proc, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status < 500:
                    return True
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(0.25)
    return False


class Supervisor:
    def __init__(self):
        self.procs = []  # (name, Popen, own_session)
        self.stopping = False

    def spawn(self, name, cmd, cwd=None, env=None, own_session=False):
        p = subprocess.Popen(cmd, cwd=cwd, env=env, start_new_session=own_session)
        self.procs.append((name, p, own_session))
        return p

    def stop_all(self, grace=20):
        self.stopping = True
        # ask everyone to stop: workers finish the job they are running
        for name, p, own in reversed(self.procs):
            if p.poll() is None:
                try:
                    if own:
                        os.killpg(p.pid, signal.SIGTERM)
                    else:
                        p.terminate()
                except ProcessLookupError:
                    pass
        end = time.time() + grace
        for name, p, own in reversed(self.procs):
            left = max(0.1, end - time.time())
            try:
                p.wait(timeout=left)
            except subprocess.TimeoutExpired:
                _say("%s did not stop in time, killing it" % name)
                try:
                    if own:
                        os.killpg(p.pid, signal.SIGKILL)
                    else:
                        p.kill()
                except ProcessLookupError:
                    pass
                p.wait()


KEYCHAIN_SERVICE = os.environ.get("CHITRAM_KEYCHAIN_SERVICE", "chitram-gemini")


def ensure_ssl_certificates():
    # python.org macOS builds ship without a CA bundle until "Install Certificates"
    # is run, so HTTPS calls (Gemini) fail with CERTIFICATE_VERIFY_FAILED. When the
    # default CA file is missing and the user has not set SSL_CERT_FILE, point it at
    # certifi's bundle so the API and workers can verify certificates.
    if os.environ.get("SSL_CERT_FILE"):
        return False
    try:
        import ssl
        cafile = ssl.get_default_verify_paths().cafile or ssl.get_default_verify_paths().openssl_cafile
        if cafile and os.path.isfile(cafile):
            return False
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
        return True
    except Exception:
        return False


def load_gemini_key_from_keychain():
    # On macOS, if GEMINI_API_KEY is not set, read it from the login Keychain item
    # named by CHITRAM_KEYCHAIN_SERVICE (default "chitram-gemini"). The key stays in
    # memory and the child processes' environment; it is never printed or written.
    if os.environ.get("GEMINI_API_KEY") or sys.platform != "darwin":
        return False
    exe = shutil.which("security")
    if not exe:
        return False
    try:
        res = subprocess.run([exe, "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
                             capture_output=True, text=True, timeout=30)
    except Exception:
        return False
    key = (res.stdout or "").strip()
    if res.returncode != 0 or not key:
        return False
    os.environ["GEMINI_API_KEY"] = key
    return True


def state_dir():
    d = os.environ.get("CHITRAM_STATE_DIR") or os.path.join(config.REPO_ROOT, "data")
    os.makedirs(d, exist_ok=True)
    return d


def state_path(port):
    return os.path.join(state_dir(), "chitram-%d.json" % int(port))


def _write_state(port, info):
    path = state_path(port)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(info, f)
    os.replace(tmp, path)


def _read_state(port):
    try:
        with open(state_path(port), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return False


def _pid_command(pid):
    try:
        out = subprocess.run(["ps", "-o", "command=", "-p", str(int(pid))], capture_output=True, text=True, timeout=10)
        return (out.stdout or "").strip()
    except Exception:
        return ""


def _listener_pids(port):
    lsof = shutil.which("lsof")
    if lsof:
        out = subprocess.run([lsof, "-nP", "-t", "-iTCP:%d" % int(port), "-sTCP:LISTEN"], capture_output=True, text=True)
        return [int(x) for x in out.stdout.split() if x.strip().isdigit()]
    ss = shutil.which("ss")
    pids = []
    if ss:
        out = subprocess.run([ss, "-ltnpH", "sport = :%d" % int(port)], capture_output=True, text=True)
        for line in out.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[3].endswith(":%d" % int(port)):
                for tok in line.replace(",", " ").split():
                    if tok.startswith("pid="):
                        pids.append(int(tok[4:]))
    if pids or ss:
        return pids
    # no lsof/ss: only tell whether something listens
    return [-1] if not port_free("127.0.0.1", int(port)) else []


def _is_our_api(pid):
    cmd = _pid_command(pid)
    return "uvicorn" in cmd and "chitram_api" in cmd


def stop(args):
    # Stop the chitram started on this port: the launcher, its API and its workers.
    port = int(args.port)
    st = _read_state(port)
    targets = []
    if st and st.get("repo") == config.REPO_ROOT and _pid_alive(st.get("pid", 0)) and "chitram" in _pid_command(st["pid"]):
        targets.append(int(st["pid"]))
    if not targets:
        for pid in _listener_pids(port):
            if _is_our_api(pid):
                targets.append(pid)
            else:
                _say("port %d is used by another program (pid %d), not stopping it" % (port, pid))
                return 1
    if not targets:
        _say("chitram is not running on port %d" % port)
        try:
            os.remove(state_path(port))
        except OSError:
            pass
        return 0
    for pid in targets:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.time() + 40
    while time.time() < deadline:
        if not [pid for pid in targets if _pid_alive(pid)] and not _listener_pids(port):
            break
        time.sleep(0.3)
    if [pid for pid in targets if _pid_alive(pid)] or _listener_pids(port):
        _say("chitram on port %d did not stop in time" % port)
        return 1
    try:
        os.remove(state_path(port))
    except OSError:
        pass
    _say("stopped chitram on port %d" % port)
    return 0


def service_status(args):
    port = int(args.port)
    st = _read_state(port)
    pids = _listener_pids(port)
    if pids:
        extra = ""
        if st and _pid_alive(st.get("pid", 0)):
            extra = " (launcher pid %s, started %s)" % (st.get("pid"), st.get("started", "?"))
        _say("chitram is running on http://127.0.0.1:%d, pid %s%s" % (port, ", ".join(map(str, pids)), extra))
        return 0
    _say("chitram is not running on port %d" % port)
    return 3


def start_background(args):
    port = int(args.port)
    if _listener_pids(port):
        _say("port %d is already in use; run chitram stop first" % port)
        return 1
    log_path = os.path.join(state_dir(), "chitram-%d.log" % port)
    argv = [sys.executable, "-m", "chitram", "start"] + [a for a in sys.argv[2:] if a not in ("--background", "-b")]
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([os.path.join(config.REPO_ROOT, "src"), API_ROOT] +
                                       ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    with open(log_path, "a", encoding="utf-8") as log:
        proc = subprocess.Popen(argv, cwd=config.REPO_ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True)
    deadline = time.time() + 120
    while time.time() < deadline:
        if proc.poll() is not None:
            _say("chitram did not start; see %s" % log_path)
            return 1
        st = _read_state(port)
        if st and st.get("pid") == proc.pid and _listener_pids(port):
            _say("Chitram is running in the background: http://127.0.0.1:%d (log %s). Stop it with: chitram stop" % (port, log_path))
            return 0
        time.sleep(0.4)
    _say("chitram did not become ready in 120 s; see %s" % log_path)
    return 1


def start(args):
    if getattr(args, "background", False):
        ensure_ssl_certificates()
        load_gemini_key_from_keychain()
        return start_background(args)
    return start_foreground(args)


def start_foreground(args):
    host = args.host
    py = _api_python()
    if not py:
        _say("the API dependencies are not installed. Run: pip install -e '.[web]'  (or pip install -r apps/api/requirements.txt)")
        return 1
    if not shutil.which("ffmpeg"):
        _say("warning: ffmpeg was not found; processing and export will fail")

    if ensure_ssl_certificates():
        _say("using certifi certificates for HTTPS (Python has no CA bundle)")
    if load_gemini_key_from_keychain():
        _say("loaded GEMINI_API_KEY from the macOS Keychain")
    if args.dev:
        if not os.path.isdir(os.path.join(WEB_ROOT, "node_modules")):
            npm = shutil.which("npm")
            if not npm:
                _say("Node.js/npm was not found; --dev needs it")
                return 1
            _say("installing frontend dependencies (npm install)...")
            if subprocess.run([npm, "install", "--no-audit", "--no-fund"], cwd=WEB_ROOT).returncode != 0:
                return 1
    elif not args.no_build:
        if not ensure_frontend_built(rebuild=args.rebuild):
            return 1
    elif not os.path.isfile(os.path.join(WEB_ROOT, "dist", "index.html")):
        _say("frontend is not built (apps/web/dist missing); run without --no-build")
        return 1

    api_port = pick_port(host, args.port)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([os.path.join(config.REPO_ROOT, "src"), API_ROOT] +
                                       ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    env.setdefault("PYTHONUNBUFFERED", "1")

    sup = Supervisor()

    def on_signal(signum, _frame):
        if not sup.stopping:
            _say("stopping...")
            sup.stopping = True

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)

    api_cmd = [py, "-m", "uvicorn", "chitram_api.main:app", "--host", host, "--port", str(api_port),
               "--no-access-log"]
    if args.api_workers > 1:
        api_cmd += ["--workers", str(args.api_workers)]
    api = sup.spawn("api", api_cmd, cwd=config.REPO_ROOT, env=env)
    if not _wait_http("http://%s:%d/api/ready" % ("127.0.0.1" if host in ("0.0.0.0", "::") else host, api_port), api):
        _say("the API did not become ready")
        sup.stop_all()
        return 1

    worker_cmd = [py, "-m", "chitram_api.worker", "--concurrency", str(args.worker_concurrency)]
    # slot -> {"proc", "restarts": [times], "down_since": None or time}
    slots = {}
    for i in range(max(0, args.workers)):
        slots[i] = {"proc": sup.spawn("worker", worker_cmd, cwd=config.REPO_ROOT, env=env),
                    "restarts": [], "down_since": None}

    url = "http://%s:%d" % ("127.0.0.1" if host in ("0.0.0.0", "::") else host, api_port)
    if args.dev:
        web_port = pick_port("127.0.0.1", args.web_port)
        vite_env = dict(env, CHITRAM_API_URL="http://127.0.0.1:%d" % api_port)
        npx = shutil.which("npx") or "npx"
        sup.spawn("web", [npx, "vite", "--host", "127.0.0.1", "--port", str(web_port), "--strictPort"],
                  cwd=WEB_ROOT, env=vite_env, own_session=True)
        web_url = "http://127.0.0.1:%d" % web_port
        _wait_http(web_url, sup.procs[-1][1])
        _say("Chitram (dev) is ready: %s   API: %s" % (web_url, url))
    else:
        _say("Chitram is ready: %s" % url)
    _say("API processes: %d, job workers: %d. Press Ctrl+C to stop." % (args.api_workers, len(slots)))
    _say("Gemini API key: %s" % ("available" if os.environ.get("GEMINI_API_KEY") else "not set (new uploads cannot be transcribed)"))
    try:
        _write_state(api_port, {"pid": os.getpid(), "port": api_port, "repo": config.REPO_ROOT,
                                "started": time.strftime("%Y-%m-%d %H:%M:%S")})
    except OSError:
        pass

    code = 0
    limit = max(0, args.worker_restart_limit)
    window = max(1.0, args.worker_restart_window)
    try:
        while not sup.stopping:
            worker_procs = {id(slot["proc"]) for slot in slots.values()}
            for name, p, _own in sup.procs:
                if id(p) in worker_procs:
                    continue
                rc = p.poll()
                if rc is not None:
                    _say("%s exited (code %s); shutting down" % (name, rc))
                    code = rc or 1
                    sup.stopping = True
                    break
            if sup.stopping:
                break
            now = time.time()
            for i, slot in slots.items():
                p = slot["proc"]
                rc = p.poll()
                if rc is None:
                    slot["down_since"] = None
                    continue
                if slot["down_since"] is None:
                    slot["down_since"] = now
                    _say("worker %d exited (code %s)" % (i + 1, rc))
                # give the dead process a moment so a crash loop does not spin
                if now - slot["down_since"] < 1.0:
                    continue
                slot["restarts"] = [t for t in slot["restarts"] if now - t < window]
                if len(slot["restarts"]) >= limit:
                    _say("worker %d died %d times in %.0f s; giving up and shutting down"
                         % (i + 1, len(slot["restarts"]) + 1, window))
                    code = rc or 1
                    sup.stopping = True
                    break
                slot["restarts"].append(now)
                slot["down_since"] = None
                new_p = subprocess.Popen(worker_cmd, cwd=config.REPO_ROOT, env=env)
                sup.procs = [(n, q, o) for (n, q, o) in sup.procs if q is not p]
                sup.procs.append(("worker", new_p, False))
                slot["proc"] = new_p
                _say("restarted worker %d (restart %d of %d allowed in %.0f s)"
                     % (i + 1, len(slot["restarts"]), limit, window))
            time.sleep(0.3)
    finally:
        sup.stop_all()
        try:
            st = _read_state(api_port)
            if st and st.get("pid") == os.getpid():
                os.remove(state_path(api_port))
        except OSError:
            pass
        _say("stopped")
    return code


def worker(args):
    py = _api_python() or sys.executable
    if API_ROOT not in sys.path:
        sys.path.insert(0, API_ROOT)
    from chitram_api import worker as worker_mod
    argv = []
    if args.concurrency:
        argv += ["--concurrency", str(args.concurrency)]
    return worker_mod.main(argv)


def add_parsers(sub):
    p = sub.add_parser("start", help="start the API, job workers and web app together")
    p.add_argument("--host", default=os.environ.get("CHITRAM_HOST", "127.0.0.1"))
    p.add_argument("--port", type=int, default=int(os.environ.get("CHITRAM_PORT", "8765")))
    p.add_argument("--dev", action="store_true", help="run the Vite dev server with the /api proxy")
    p.add_argument("--web-port", type=int, default=5173)
    p.add_argument("--workers", type=int, default=int(os.environ.get("CHITRAM_WORKERS", "1")),
                   help="job worker processes to start")
    p.add_argument("--worker-concurrency", type=int, default=int(os.environ.get("CHITRAM_WORKER_CONCURRENCY", "1")),
                   help="jobs each worker runs at once")
    p.add_argument("--api-workers", type=int, default=1, help="API processes (uvicorn workers)")
    p.add_argument("--worker-restart-limit", type=int,
                   default=int(os.environ.get("CHITRAM_WORKER_RESTART_LIMIT", "5")),
                   help="restart a dead job worker up to this many times per window before giving up")
    p.add_argument("--worker-restart-window", type=float,
                   default=float(os.environ.get("CHITRAM_WORKER_RESTART_WINDOW", "300")),
                   help="seconds over which worker restarts are counted")
    p.add_argument("--rebuild", action="store_true", help="rebuild the frontend even if it is up to date")
    p.add_argument("--no-build", action="store_true", help="do not build the frontend")
    p.add_argument("--background", "-b", action="store_true", help="start in the background and return")
    p = sub.add_parser("stop", help="stop the chitram started on this port")
    p.add_argument("--port", type=int, default=int(os.environ.get("CHITRAM_PORT", "8765")))
    p = sub.add_parser("worker", help="run a job worker process")
    p.add_argument("--concurrency", type=int, default=None)
