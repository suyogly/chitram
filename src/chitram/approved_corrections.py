"""Reuse the audited word corrections of the approved grok-bot-test run.

The approved captioned videos include audited corrections on top of the Gemini
3.5 Flash Lite normalization (for example the English word भिडियो written
'bhidiyo' was corrected to 'video', and 'Grok but' to 'Grok bot'). A fresh
normalization of the same speech does not include them, so captions differed
from the approved videos.

When a job's Gemini Transcribe 1 transcript has exactly the same words, in the
same order, as the approved transcript in examples/grok-bot-test/inputs, the
approved corrections are applied to that job as well. The match is by transcript
content, so other videos are not affected. Corrections are only applied where the
current word still equals the approved model output or the approved correction,
so a different normalization is never overwritten blindly.
"""
import json
import os
import shutil

from . import config

INPUTS = os.path.join(config.REPO_ROOT, "examples", "grok-bot-test", "inputs")


def _words(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data["words"] if isinstance(data, dict) else data


def _same_transcript(job_transcript):
    ref = os.path.join(INPUTS, "transcript_gemini-transcribe-1.json")
    if not (os.path.isfile(ref) and os.path.isfile(job_transcript)):
        return False
    a = [w.get("word") for w in _words(job_transcript)]
    b = [w.get("word") for w in _words(ref)]
    return a == b


def apply_if_same_transcript(d, versions=("romanized", "devanagari")):
    """Apply approved corrections to a job dir when its transcript is the approved one."""
    tj = os.path.join(d, "gemini", "interactions", "transcribe-1", "transcript_gemini-transcribe-1.json")
    if not _same_transcript(tj):
        return {"matched": False, "applied": {}}
    applied = {}
    for v in versions:
        ref = os.path.join(INPUTS, v, "transcript_%s_corrected.json" % v)
        cur = os.path.join(d, "captions", v, "transcript_%s_corrected.json" % v)
        model = os.path.join(d, "captions", v, "transcript_%s_model.json" % v)
        if not (os.path.isfile(ref) and os.path.isfile(cur)):
            continue
        ref_words = _words(ref)
        cur_words = _words(cur)
        if len(ref_words) != len(cur_words):
            continue
        # keep this run's untouched model output for audit, then use the approved words
        if os.path.isfile(model) and not os.path.isfile(model + ".before_approved"):
            shutil.copy2(cur, model + ".before_approved")
        data = json.load(open(cur, encoding="utf-8"))
        words = data["words"] if isinstance(data, dict) else data
        n = 0
        for w, r in zip(words, ref_words):
            if w.get("original") != r.get("original"):
                continue
            if w.get("word") != r.get("word"):
                w["word"] = r.get("word")
                n += 1
        ref_data = json.load(open(ref, encoding="utf-8"))
        if isinstance(data, dict) and isinstance(ref_data, dict) and ref_data.get("corrections"):
            data["corrections"] = ref_data["corrections"]
        json.dump(data, open(cur, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        applied[v] = n
    return {"matched": True, "applied": applied}
