"""Paths and runtime discovery. Nothing here changes processing logic."""
import os
import shutil
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ORIGINAL = os.path.join(REPO_ROOT, "pipeline", "original")
CUT_SCRIPT = os.path.join(ORIGINAL, "cut", "cut_video.py")
TRANSCRIBE_SERVER = os.path.join(ORIGINAL, "connectors", "gemini-transcribe", "server.py")
INTERACTIONS_SCRIPT = os.path.join(ORIGINAL, "connectors", "gemini-transcribe", "interactions_transcribe.py")
NORMALIZE_SCRIPT = os.path.join(ORIGINAL, "captions", "normalize_prompts.py")
CAPTION_SCRIPTS = os.path.join(ORIGINAL, "captions")
BUILD_CAPTIONS_CUT = os.path.join(ORIGINAL, "job1-v2", "build_captions_cut.py")
TEMPLATE_DIR = os.path.join(REPO_ROOT, "examples", "grok-bot-test", "hyperframes-template")
SKILL_FILE = os.path.join(REPO_ROOT, "skills", "chitram", "SKILL.md")

# The caption builder scripts hard-code this project directory (see docs/PROVENANCE.md).
LEGACY_VE_ROOT = "/workspace/video-editor"
LEGACY_PROJECT = "grok-bot-test"
# build_captions_cut.py reads "<job>/grok_bot_test_cut.mp4".
LEGACY_CUT_NAME = "grok_bot_test_cut.mp4"

HYPERFRAMES_VERSION = "0.10.46"


def jobs_root():
    return os.path.abspath(os.environ.get("CHITRAM_JOBS_DIR") or os.path.join(REPO_ROOT, "data", "jobs"))


def _can_import(python, module):
    try:
        p = subprocess.run([python, "-c", "import " + module], capture_output=True, timeout=60)
        return p.returncode == 0
    except Exception:
        return False


def cut_python():
    """Python that has numpy + faster_whisper (Silero VAD v6 onnx), as used for the approved cut."""
    env = os.environ.get("CHITRAM_CUT_PYTHON")
    if env:
        return env
    cands = [os.path.join(LEGACY_VE_ROOT, "venvs", "whisperx", "bin", "python"),
             os.path.join(REPO_ROOT, ".venv-cut", "bin", "python"), sys.executable, "python3"]
    for c in cands:
        if (os.path.isabs(c) and os.path.exists(c)) or (not os.path.isabs(c) and shutil.which(c)):
            if _can_import(c, "numpy, faster_whisper"):
                return c
    return sys.executable


def plain_python():
    return sys.executable or "python3"


def hyperframes_cmd():
    env = os.environ.get("CHITRAM_HYPERFRAMES")
    if env:
        return env.split()
    return ["npx", "--yes", "hyperframes@" + HYPERFRAMES_VERSION]
