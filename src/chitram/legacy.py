"""Run the unmodified caption scripts, which hard-code /workspace/video-editor/projects/grok-bot-test.

Strategy (no byte of the original scripts is changed):
1. Build a private overlay directory that mirrors the legacy layout:
     overlay/projects/grok-bot-test/captions/...   (caption scripts, templates, this job's transcripts)
     overlay/projects/grok-bot-test/<job>/...      (this job's cut outputs)
2. If the overlay IS the legacy directory (job lives there), run directly.
3. Otherwise run the script inside a user+mount namespace (unshare -Urm) where the overlay is
   bind-mounted on /workspace/video-editor. Nothing on the real filesystem is changed.
4. If namespaces are unavailable, run a temporary copy in which only the literal path prefix
   "/workspace/video-editor/projects/grok-bot-test" is replaced by the overlay project path.
   Every replacement is logged.
"""
import os
import shutil
import subprocess
import tempfile

from . import config

LEGACY_PREFIX = config.LEGACY_VE_ROOT + "/projects/" + config.LEGACY_PROJECT


def namespace_available():
    try:
        p = subprocess.run(["unshare", "-Urm", "--propagation", "unchanged", "true"], capture_output=True, timeout=20)
        return p.returncode == 0
    except Exception:
        return False


def prepare_overlay(overlay_root, job_dir, romanized, devanagari, cut_video):
    """Create overlay/projects/grok-bot-test with caption scripts, templates, transcripts and job outputs."""
    proj = os.path.join(overlay_root, "projects", config.LEGACY_PROJECT)
    cap = os.path.join(proj, "captions")
    os.makedirs(cap, exist_ok=True)
    for name in ("build_captions.py", "build_captions_3to4.py", "build_captions_styles.py"):
        shutil.copy2(os.path.join(config.CAPTION_SCRIPTS, name), os.path.join(cap, name))
    for v in ("romanized", "devanagari"):
        dst = os.path.join(cap, "preview-25-fcbe11-3to4-" + v)
        if not os.path.exists(dst):
            shutil.copytree(os.path.join(config.TEMPLATE_DIR, "preview-25-fcbe11-3to4-" + v), dst)
    for v, src in (("romanized", romanized), ("devanagari", devanagari)):
        d = os.path.join(cap, v)
        os.makedirs(d, exist_ok=True)
        shutil.copy2(src, os.path.join(d, "transcript_%s_corrected.json" % v))
    legacy_job = os.path.join(proj, os.path.basename(os.path.normpath(job_dir)))
    if os.path.abspath(legacy_job) != os.path.abspath(job_dir):
        if os.path.lexists(legacy_job):
            if os.path.islink(legacy_job):
                os.unlink(legacy_job)
            else:
                shutil.rmtree(legacy_job)
        os.symlink(os.path.abspath(job_dir), legacy_job)
    if cut_video:
        dst = os.path.join(job_dir, config.LEGACY_CUT_NAME)
        if os.path.abspath(dst) != os.path.abspath(cut_video):
            if os.path.lexists(dst):
                os.remove(dst)
            try:
                os.link(os.path.abspath(cut_video), dst)
            except OSError:
                shutil.copy2(cut_video, dst)
    return proj, legacy_job


def run_caption_builder(overlay_root, legacy_job, python=None, log=None):
    python = python or config.plain_python()
    script = config.BUILD_CAPTIONS_CUT
    proj_overlay = os.path.join(os.path.abspath(overlay_root), "projects", config.LEGACY_PROJECT)
    if proj_overlay == LEGACY_PREFIX:
        cmd = [python, script, legacy_job]
        mode = "direct (overlay is the legacy path)"
    elif namespace_available() and os.path.isdir(config.LEGACY_VE_ROOT):
        inner = 'mount --bind "$1" "$2" && shift 2 && exec "$@"'
        cmd = ["unshare", "-Urm", "--propagation", "unchanged", "sh", "-c", inner, "sh",
               os.path.abspath(overlay_root), config.LEGACY_VE_ROOT, python, script, legacy_job]
        mode = "bind-mount namespace"
    else:
        tmp = tempfile.mkdtemp(prefix="chitram-captions-")
        replaced = []
        for name in ("build_captions.py", "build_captions_3to4.py", "build_captions_styles.py"):
            _rewrite(os.path.join(config.CAPTION_SCRIPTS, name), os.path.join(tmp, name), proj_overlay, replaced)
        _rewrite(script, os.path.join(tmp, "build_captions_cut.py"), proj_overlay, replaced)
        # the copied builder imports its siblings from CAP; point the overlay copies at the rewritten ones
        cap = os.path.join(proj_overlay, "captions")
        for name in ("build_captions.py", "build_captions_3to4.py", "build_captions_styles.py"):
            shutil.copy2(os.path.join(tmp, name), os.path.join(cap, name))
        cmd = [python, os.path.join(tmp, "build_captions_cut.py"), legacy_job]
        mode = "path-prefix rewrite fallback: " + "; ".join(replaced)
    if log is not None:
        log.append({"mode": mode, "cmd": cmd})
    p = subprocess.run(cmd, capture_output=True, text=True)
    return {"mode": mode, "returncode": p.returncode, "stdout": p.stdout, "stderr": p.stderr}


def _rewrite(src, dst, new_prefix, replaced):
    text = open(src, encoding="utf-8").read()
    n = text.count(LEGACY_PREFIX)
    if n:
        replaced.append("%s: %d occurrence(s) of %s" % (os.path.basename(src), n, LEGACY_PREFIX))
    open(dst, "w", encoding="utf-8").write(text.replace(LEGACY_PREFIX, new_prefix))
