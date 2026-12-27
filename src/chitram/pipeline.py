"""Pipeline steps. Each step shells out to the unmodified original script."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

from . import aspect, config, legacy

VERSIONS = ("romanized", "devanagari")


class ChitramError(Exception):
    pass


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _slug(s):
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-.")
    return s or "job"


def job_dir(job, tenant="local"):
    """Resolve a job id (or path) inside the tenant's folder. Tenant scoping is the multitenant seam."""
    if os.path.isabs(job) and os.path.isdir(job):
        return os.path.abspath(job)
    d = os.path.join(config.jobs_root(), _slug(tenant), _slug(job))
    if not os.path.isdir(d):
        raise ChitramError("job not found: %s (tenant %s)" % (job, tenant))
    return d


def _state_path(d):
    return os.path.join(d, "job.json")


def load_state(d):
    return json.load(open(_state_path(d)))


def save_state(d, st):
    st["updated_at"] = _now()
    path = _state_path(d)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def _run(cmd, cwd=None, env=None, timeout=None):
    p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    return {"cmd": cmd, "returncode": p.returncode, "stdout": p.stdout[-6000:], "stderr": p.stderr[-6000:]}


def _check(res, what):
    if res["returncode"] != 0:
        raise ChitramError("%s failed (exit %s)\n%s\n%s" % (what, res["returncode"], res["stdout"], res["stderr"]))
    return res


def _key_present():
    k = os.environ.get("GEMINI_API_KEY", "")
    return bool(k.split("=", 1)[1] if k.startswith("GEMINI_API_KEY=") else k)


# ------------------------------------------------------------------ jobs
def create_job(source, job_id=None, tenant="local"):
    source = os.path.abspath(source)
    if not os.path.isfile(source):
        raise ChitramError("source video not found: " + source)
    base = os.path.splitext(os.path.basename(source))[0]
    jid = _slug(job_id or (time.strftime("%Y%m%d-%H%M%S-") + base))
    d = os.path.join(config.jobs_root(), _slug(tenant), jid)
    if os.path.exists(d):
        raise ChitramError("job already exists: " + d)
    os.makedirs(os.path.join(d, "input"))
    dst = os.path.join(d, "input", os.path.basename(source))
    shutil.copy2(source, dst)  # work on a copy; the caller's file is never modified
    try:
        probed = aspect.probe_video(dst)
    except aspect.AspectError as e:
        raise ChitramError(str(e))
    decision = aspect.decide_output(probed, make_vertical=False)
    st = {"job_id": jid, "tenant": tenant, "created_at": _now(), "source_original": source,
          "source": dst, "source_md5": md5(dst), "source_md5_original": md5(source),
          "working_source": dst,
          "aspect": probed, "output_decision": decision,
          "steps": {}, "pipeline": "chitram-v2 (pause >1.5s -> keep 0.5s air; retakes keep last clean take)"}
    save_state(d, st)
    json.dump({"aspect": probed, "decision": decision}, open(os.path.join(d, "aspect.json"), "w"), indent=1)
    return {"job_dir": d, "job_id": jid, "tenant": tenant, "source_copy": dst, "source_md5": st["source_md5"],
            "aspect": probed, "output_decision": decision}


def _record(d, step, info):
    st = load_state(d)
    st["steps"][step] = dict(info, at=_now())
    save_state(d, st)


def job_status(job, tenant="local"):
    d = job_dir(job, tenant)
    st = load_state(d)
    files = {}
    for root, _, fs in os.walk(d):
        if os.sep + "overlay" in root or os.sep + "work" in root:
            continue
        for f in fs:
            p = os.path.join(root, f)
            if f.endswith((".mp4", ".json", ".txt", ".html")):
                files[os.path.relpath(p, d)] = os.path.getsize(p)
    return {"job_dir": d, "state": st, "files": files}


def list_jobs(tenant="local"):
    root = os.path.join(config.jobs_root(), _slug(tenant))
    if not os.path.isdir(root):
        return {"tenant": tenant, "jobs": []}
    return {"tenant": tenant, "jobs": sorted(x for x in os.listdir(root) if os.path.isfile(os.path.join(root, x, "job.json")))}


# ------------------------------------------------------------------ 1. transcribe
def extract_audio(d):
    """Same extraction as the approved run: ffmpeg -i SRC -vn -ac 1 -ar 16000 audio_16k.wav (sample timeline, no offset)."""
    st = load_state(d)
    out = os.path.join(d, "gemini", "audio_16k.wav")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    _check(_run(["ffmpeg", "-y", "-v", "error", "-i", st["source"], "-vn", "-ac", "1", "-ar", "16000", out]), "extract audio")
    return out


def _genai_python():
    for c in [os.environ.get("CHITRAM_GENAI_PYTHON"), os.path.join(config.LEGACY_VE_ROOT, "venvs", "genai", "bin", "python"),
              sys.executable]:
        if c and os.path.exists(c):
            if subprocess.run([c, "-c", "import google.genai"], capture_output=True).returncode == 0:
                return c
    return None


def transcribe(job, tenant="local", audio_path=None):
    """Gemini Transcribe 1 via Interactions API, verbatim, word timestamps (original interactions_transcribe.py)."""
    d = job_dir(job, tenant)
    if not _key_present():
        raise ChitramError("GEMINI_API_KEY is not set")
    wav = audio_path or extract_audio(d)
    out_dir = os.path.join(d, "gemini", "interactions", "transcribe-1")
    py = _genai_python()
    if py:
        res = _run([py, config.INTERACTIONS_SCRIPT, wav, out_dir, "gemini-transcribe-1"], timeout=1800)
        method = "interactions_transcribe.py (google-genai SDK)"
    else:
        res = _transcribe_via_original_server(wav, out_dir)
        method = "server.py gemini_transcribe tool (stdlib HTTP, same Interactions API request)"
    _check(res, "transcribe")
    tj = os.path.join(out_dir, "transcript_gemini-transcribe-1.json")
    words = json.load(open(tj))["words"]
    info = {"method": method, "transcript": tj, "words": len(words), "audio": wav, "log": res["stdout"][-1500:]}
    _record(d, "transcribe", info)
    return info


def _transcribe_via_original_server(wav, out_dir):
    """Drive the original gemini-transcribe MCP server over stdio (it is kept byte-identical)."""
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "chitram", "version": "0.1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "gemini_transcribe", "arguments": {"file_path": wav, "output_dir": out_dir}}}]
    p = subprocess.run([sys.executable, config.TRANSCRIBE_SERVER], input="".join(json.dumps(m) + "\n" for m in msgs),
                       capture_output=True, text=True, timeout=1800)
    ok = False
    for line in p.stdout.splitlines():
        try:
            m = json.loads(line)
        except Exception:
            continue
        if m.get("id") == 2 and "result" in m and not m["result"].get("isError"):
            ok = True
    return {"cmd": ["server.py", "gemini_transcribe"], "returncode": 0 if ok else 1, "stdout": p.stdout[-6000:], "stderr": p.stderr[-3000:]}



# Accepted romanized spellings live in romanized_spellings.json so a new correction
# can be added without changing this code. Gemini 3.5 Flash Lite sometimes writes
# a different romanization for a word that is not in that file yet.
SPELLINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "romanized_spellings.json")


def load_romanized_spellings():
    data = json.load(open(SPELLINGS_FILE, encoding="utf-8"))
    return data.get("by_original", {})


def _split_tail(s):
    core, tail = s, ""
    while core and core[-1] in ",?!":
        tail = core[-1] + tail
        core = core[:-1]
    return core, tail


def fix_romanized_spelling(s, original=None):
    """Replace a romanized word only when its Devanagari source is in the spelling list."""
    if not isinstance(s, str):
        return s
    if not (isinstance(original, str) and original.strip()):
        return s
    core, tail = _split_tail(s)
    orig, _ = _split_tail(original.strip())
    fixed = load_romanized_spellings().get(orig)
    if fixed is None:
        return s
    if core[:1].isupper():
        fixed = fixed[:1].upper() + fixed[1:]
    return fixed + tail


def write_romanized_review(path, out_path):
    """List each romanized word beside its Devanagari source, for a check before render."""
    data = json.load(open(path, encoding="utf-8"))
    words = data["words"] if isinstance(data, dict) else data
    known = load_romanized_spellings()
    rows = []
    for w in words:
        if not isinstance(w, dict):
            continue
        original = w.get("original") or ""
        if not any("\u0900" <= ch <= "\u097f" for ch in original):
            continue
        rows.append({
            "index": w.get("index"),
            "original": original,
            "model_word": w.get("model_word"),
            "word": w.get("word"),
            "listed": _split_tail(original.strip())[0] in known,
        })
    json.dump({"source": path, "words": rows}, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return out_path


def _apply_romanized_spelling(path):
    data = json.load(open(path))
    words = data["words"] if isinstance(data, dict) else data
    changed = 0
    for w in words:
        if isinstance(w, dict) and isinstance(w.get("word"), str):
            nw = fix_romanized_spelling(w["word"], w.get("original"))
            if nw != w["word"]:
                w["word"] = nw
                changed += 1
    if changed:
        json.dump(data, open(path, "w"), ensure_ascii=False, indent=1)
    return changed

# ------------------------------------------------------------------ 2. normalize
def normalize(job, tenant="local", transcript=None):
    """Gemini 3.5 Flash Lite normalization into romanized and Devanagari+English (original normalize_prompts.py)."""
    d = job_dir(job, tenant)
    if not _key_present():
        raise ChitramError("GEMINI_API_KEY is not set")
    src = transcript or os.path.join(d, "gemini", "interactions", "transcribe-1", "transcript_gemini-transcribe-1.json")
    if not os.path.isfile(src):
        raise ChitramError("transcript not found: " + src)
    out = {}
    for v in VERSIONS:
        od = os.path.join(d, "captions", v)
        os.makedirs(od, exist_ok=True)
        model_out = os.path.join(od, "transcript_%s_model.json" % v)
        res = _check(_run([sys.executable, config.NORMALIZE_SCRIPT, "--mode", v, "--src", src, "--text-field", "word",
                           "--out", model_out], timeout=1800), "normalize " + v)
        summary = json.loads(res["stdout"].strip().splitlines()[-1])
        # default caption input = model output; audited corrections overwrite the *_corrected.json later
        corrected = os.path.join(od, "transcript_%s_corrected.json" % v)
        shutil.copy2(model_out, corrected)
        spelling_fixes = _apply_romanized_spelling(corrected) if v == "romanized" else 0
        review = None
        if v == "romanized":
            review = write_romanized_review(corrected, os.path.join(od, "romanized_review.json"))
        out[v] = dict(summary, model=model_out, caption_input=corrected, spelling_fixes=spelling_fixes, review=review)
    _record(d, "normalize", out)
    return out


def apply_corrections(job, corrections, tenant="local"):
    """Apply audited word corrections. corrections = {"romanized": [{"index", "after", "reason"}...], "devanagari": [...]}.
    Writes transcript_<v>_corrected.json in the same format as the approved run (adds 'corrections')."""
    d = job_dir(job, tenant)
    if isinstance(corrections, str):
        corrections = json.load(open(corrections))
    res = {}
    for v in VERSIONS:
        od = os.path.join(d, "captions", v)
        m = json.load(open(os.path.join(od, "transcript_%s_model.json" % v)))
        applied = []
        for c in corrections.get(v, []):
            w = m["words"][c["index"]]
            if w["index"] != c["index"]:
                raise ChitramError("index mismatch at %d" % c["index"])
            applied.append({"index": c["index"], "start": w["start"], "original": w["original"], "model_word": w["model_word"],
                            "before": w["word"], "after": c["after"], "reason": c.get("reason", "")})
            w["word"] = c["after"]
        m["corrections"] = applied
        if applied:
            m["postprocess"] = m.get("postprocess", "") + "; audited corrections applied to 'word' only (see 'corrections')"
        p = os.path.join(od, "transcript_%s_corrected.json" % v)
        json.dump(m, open(p, "w"), ensure_ascii=False, indent=1)
        spelling_fixes = _apply_romanized_spelling(p) if v == "romanized" else 0
        review = None
        if v == "romanized":
            review = write_romanized_review(p, os.path.join(od, "romanized_review.json"))
        res[v] = {"corrected": p, "applied": len(applied), "spelling_fixes": spelling_fixes, "review": review}
    _record(d, "corrections", res)
    return res


def _caption_inputs(d, romanized=None, devanagari=None):
    r = romanized or os.path.join(d, "captions", "romanized", "transcript_romanized_corrected.json")
    dv = devanagari or os.path.join(d, "captions", "devanagari", "transcript_devanagari_corrected.json")
    for p in (r, dv):
        if not os.path.isfile(p):
            raise ChitramError("caption transcript not found: " + p)
    return r, dv


def _transcript(d, transcript=None):
    t = transcript or os.path.join(d, "gemini", "interactions", "transcribe-1", "transcript_gemini-transcribe-1.json")
    if not os.path.isfile(t):
        raise ChitramError("transcript not found: " + t)
    return t


# ------------------------------------------------------------------ 3. cut
def _cut_cmd(d, transcript, romanized, devanagari, decisions=None, render=True, name=None):
    st = load_state(d)
    cmd = [config.cut_python(), config.CUT_SCRIPT, "--source", st.get("working_source") or st["source"], "--transcript", transcript,
           "--romanized", romanized, "--devanagari", devanagari, "--out", d]
    if decisions:
        cmd += ["--decisions", decisions]
    if name:
        cmd += ["--name", name]
    if not render:
        cmd += ["--no-render"]
    return cmd  # defaults of cut_video.py are the approved v2 rule: 1.5 s / 0.40 + 0.10 / min_silence 250 ms


def analyze_cut(job, tenant="local", transcript=None, romanized=None, devanagari=None):
    """Run cut_video.py without decisions: probe/offset, speech map, repaired words, retake candidates."""
    d = job_dir(job, tenant)
    r, dv = _caption_inputs(d, romanized, devanagari)
    res = _check(_run(_cut_cmd(d, _transcript(d, transcript), r, dv), timeout=1800), "analyze cut")
    cands = json.load(open(os.path.join(d, "retake_candidates.json")))
    probe = json.load(open(os.path.join(d, "probe_and_offset.json")))
    info = {"retake_candidates": cands, "audio_offset_vs_video_s": probe["audio_offset_vs_video_s"],
            "transcript_time_shift_s": probe["transcript_time_shift_s"], "log": res["stdout"][-3000:],
            "next": "review retake_candidates.json in context and call set_cut_decisions, then apply_cut"}
    _record(d, "analyze_cut", {"candidates": len(cands["candidates"]), "audio_offset_vs_video_s": probe["audio_offset_vs_video_s"]})
    return info


def set_cut_decisions(job, decisions, tenant="local"):
    d = job_dir(job, tenant)
    if isinstance(decisions, str):
        decisions = json.loads(decisions) if decisions.strip().startswith("{") else json.load(open(decisions))
    for k in ("remove_retakes",):
        for r in decisions.get(k, []):
            if not (isinstance(r.get("words"), list) and len(r["words"]) == 2):
                raise ChitramError("remove_retakes entries need words: [first, last] (inclusive Gemini word indices)")
    decisions.setdefault("remove_retakes", [])
    decisions.setdefault("kept_repeats", [])
    decisions.setdefault("protected_pauses", [])
    decisions.setdefault("flags", [])
    p = os.path.join(d, "decisions.json")
    json.dump(decisions, open(p, "w"), indent=1, ensure_ascii=False)
    _record(d, "decisions", {"path": p, "remove_retakes": len(decisions["remove_retakes"])})
    return {"decisions": p, "content": decisions}


def apply_cut(job, tenant="local", decisions=None, render=True, transcript=None, romanized=None, devanagari=None):
    d = job_dir(job, tenant)
    r, dv = _caption_inputs(d, romanized, devanagari)
    dec = decisions or os.path.join(d, "decisions.json")
    if isinstance(dec, dict):
        dec = set_cut_decisions(job, dec, tenant)["decisions"]
    if not os.path.isfile(dec):
        raise ChitramError("no decisions.json: run analyze_cut, review candidates, then set_cut_decisions")
    before = md5(load_state(d)["source"])
    res = _check(_run(_cut_cmd(d, _transcript(d, transcript), r, dv, dec, render), timeout=3600), "apply cut")
    st = load_state(d)
    name = os.path.splitext(os.path.basename(st["source"]))[0]
    cut = os.path.join(d, name + "_cut.mp4")
    edl = json.load(open(os.path.join(d, "cut_list.json")))
    info = {"cut_video": cut if os.path.exists(cut) else None, "kept_duration_expected": edl["kept_duration_expected"],
            "keep_ranges": edl["keep_ranges"], "removals": [{k: m[k] for k in ("source_start", "source_end", "kinds", "reasons")} for m in edl["removals"]],
            "source_copy_unchanged": md5(st["source"]) == before == st["source_md5"],
            "original_unchanged": (not os.path.exists(st["source_original"])) or md5(st["source_original"]) == st["source_md5_original"],
            "log": res["stdout"][-2000:]}
    if info["cut_video"]:
        info["audio"] = probe_audio(cut)
    from . import timeline as timeline_mod
    timeline_mod.snapshot_automatic_cut(d)
    _record(d, "apply_cut", {k: info[k] for k in ("cut_video", "kept_duration_expected", "source_copy_unchanged")})
    return info


def cut_output(d):
    st = load_state(d)
    return os.path.join(d, os.path.splitext(os.path.basename(st["source"]))[0] + "_cut.mp4")


# ------------------------------------------------------------------ 4. captions
def build_captions(job, tenant="local", romanized=None, devanagari=None, cut_video=None):
    """Remap captions onto the cut timeline and write HyperFrames projects captions-<version>/ (original build_captions_cut.py)."""
    d = job_dir(job, tenant)
    r, dv = _caption_inputs(d, romanized, devanagari)
    cut = cut_video or cut_output(d)
    if not os.path.isfile(cut):
        raise ChitramError("cut video not found: " + cut)
    for f in ("probe_and_offset.json", "cut_list.json", "speech_map.json", "words_repaired_for_cut.json"):
        if not os.path.isfile(os.path.join(d, f)):
            raise ChitramError("missing %s in job; run apply_cut first" % f)
    overlay = os.path.join(d, "overlay")
    _, legacy_job = legacy.prepare_overlay(overlay, d, r, dv, cut)
    log = []
    res = legacy.run_caption_builder(overlay, legacy_job, log=log)
    if res["returncode"] != 0:
        raise ChitramError("build captions failed\n%s\n%s" % (res["stdout"][-3000:], res["stderr"][-3000:]))
    out = {"mode": res["mode"], "log": res["stdout"][-3000:], "projects": {}}
    for v in VERSIONS:
        p = os.path.join(d, "captions-" + v)
        groups = json.load(open(os.path.join(p, "groups.json")))
        remap = json.load(open(os.path.join(p, "caption_remap.json")))
        text = " ".join(g["text"] for g in groups)
        out["projects"][v] = {"dir": p, "groups": len(groups), "dropped_token_indices": remap["dropped_token_indices"],
                              "notes": remap["notes"], "has_full_stop": "." in text, "has_purnabiram": "\u0964" in text,
                              "media": os.path.join(p, "assets", "media", "source.mp4")}
    from . import captions_edit, phrase_spellings
    rp = os.path.join(d, "captions-romanized", "groups.json")
    if os.path.isfile(rp):
        groups = json.load(open(rp, encoding="utf-8"))
        fixed, n = phrase_spellings.apply_phrase_spellings(d, groups)
        if n:
            json.dump(fixed, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        out["phrase_spelling_joins"] = n
    if captions_edit.needs_overrides(d):
        out["overrides"] = captions_edit.apply_caption_overrides(d)
    _record(d, "build_captions", {"mode": res["mode"]})
    return out


def render_captions(job, tenant="local", versions=None, fps=30):
    d = job_dir(job, tenant)
    rd = os.path.join(d, "renders")
    os.makedirs(rd, exist_ok=True)
    st = load_state(d)
    base = os.path.splitext(os.path.basename(st["source"]))[0]
    out = {}
    for v in (versions or VERSIONS):
        proj = os.path.join(d, "captions-" + v)
        dst = os.path.join(rd, "%s_captions_%s.mp4" % (base, v))
        res = _check(_run(config.hyperframes_cmd() + ["render", ".", "-o", dst, "-f", str(fps)], cwd=proj, timeout=3600), "render " + v)
        open(os.path.join(rd, "render-%s.log" % v), "w").write(res["stdout"] + "\n" + res["stderr"])
        out[v] = dict({"path": dst}, **probe_audio(dst))
    _record(d, "render_captions", {v: out[v]["path"] for v in out})
    return out


# ------------------------------------------------------------------ 5. checks
def probe_audio(path):
    """Confirm an audio stream exists and carries signal (a player that starts muted is not a missing track)."""
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=index,codec_type,codec_name,profile,sample_rate,channels,start_time:stream_disposition=default:format=duration",
                        "-of", "json", path], capture_output=True, text=True)
    info = json.loads(p.stdout or "{}")
    a = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    vol = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-map", "0:a", "-af", "volumedetect", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    mean = re.search(r"mean_volume: (-?[\d.]+) dB", vol)
    peak = re.search(r"max_volume: (-?[\d.]+) dB", vol)
    atoms = subprocess.run([sys.executable, os.path.join(config.ORIGINAL, "job1-v2", "atoms.py"), path], capture_output=True, text=True).stdout
    return {"has_audio": bool(a), "audio_streams": a, "duration": info.get("format", {}).get("duration"),
            "mean_volume_db": float(mean.group(1)) if mean else None, "max_volume_db": float(peak.group(1)) if peak else None,
            "audible": bool(mean) and float(mean.group(1)) > -60, "container_atoms": atoms.strip().splitlines()}


def verify(job, tenant="local"):
    d = job_dir(job, tenant)
    st = load_state(d)
    res = {"source_copy_unchanged": md5(st["source"]) == st["source_md5"],
           "original_unchanged": (not os.path.exists(st["source_original"])) or md5(st["source_original"]) == st["source_md5_original"]}
    cut = cut_output(d)
    if os.path.exists(cut):
        res["cut"] = dict({"path": cut}, **probe_audio(cut))
    for v in VERSIONS:
        p = os.path.join(d, "renders", "%s_captions_%s.mp4" % (os.path.splitext(os.path.basename(st["source"]))[0], v))
        if os.path.exists(p):
            res["captions_" + v] = dict({"path": p}, **probe_audio(p))
        g = os.path.join(d, "captions-" + v, "groups.json")
        if os.path.exists(g):
            groups = json.load(open(g))
            removed = set()
            edl = json.load(open(os.path.join(d, "cut_list.json")))
            for rr in edl["decisions"].get("remove_retakes", []):
                removed.update(range(rr["words"][0], rr["words"][1] + 1))
            leaked = sorted({i for grp in groups for i in grp["token_indices"] if i in removed})
            text = " ".join(grp["text"] for grp in groups)
            res["captions_%s_checks" % v] = {"groups": len(groups), "removed_retake_words_in_captions": leaked,
                                             "full_stops": text.count("."), "purnabiram": text.count("\u0964")}
    if os.path.exists(os.path.join(d, "cut_list.json")):
        edl = json.load(open(os.path.join(d, "cut_list.json")))
        res["pause_log"] = edl.get("pause_log")
        res["params"] = edl.get("params")
    return res


def doctor():
    def ver(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout.strip().splitlines()[0]
        except Exception as e:
            return "missing (%s)" % e
    cp = config.cut_python()
    return {
        "repo_root": config.REPO_ROOT, "jobs_root": config.jobs_root(),
        "ffmpeg": ver(["ffmpeg", "-version"]), "ffprobe": shutil.which("ffprobe"),
        "cut_python": cp,
        "cut_python_deps": subprocess.run([cp, "-c", "import numpy, faster_whisper, onnxruntime; print('numpy', numpy.__version__, 'faster_whisper', faster_whisper.__version__)"], capture_output=True, text=True).stdout.strip() or "missing numpy/faster_whisper",
        "genai_python_for_interactions_script": _genai_python(),
        "gemini_api_key_present": _key_present(),
        "bind_mount_namespace": legacy.namespace_available() and os.path.isdir(config.LEGACY_VE_ROOT),
        "legacy_mount_point_exists": os.path.isdir(config.LEGACY_VE_ROOT),
        "hyperframes": " ".join(config.hyperframes_cmd()),
        "node": ver(["node", "--version"]),
        "opencv_face_tracking": _opencv_status(),
    }


def _opencv_status():
    try:
        from . import vertical
        return vertical.haar_status()
    except Exception as e:
        return {"available": False, "reason": str(e)}


def probe_aspect(job=None, source=None, tenant="local"):
    if source:
        try:
            probed = aspect.probe_video(source)
        except aspect.AspectError as e:
            raise ChitramError(str(e))
        return {"aspect": probed, "decision": aspect.decide_output(probed, make_vertical=False)}
    d = job_dir(job, tenant)
    st = load_state(d)
    probed = st.get("aspect") or aspect.probe_video(st["source"])
    return {"aspect": probed, "decision": st.get("output_decision") or aspect.decide_output(probed, False),
            "vertical": st.get("vertical")}


def make_vertical(job, tenant="local", detector=None):
    """Crop a landscape (or square) job to 9:16 with the face kept centred.

    Vertical sources are left vertical. If no face is found, the crop is centred
    and the fallback is recorded in vertical_crop.json.
    """
    from . import vertical
    d = job_dir(job, tenant)
    st = load_state(d)
    src = st.get("working_source") or st["source"]
    cut = cut_output(d)
    picture = cut if os.path.isfile(cut) else src
    try:
        probed = aspect.probe_video(picture)
    except aspect.AspectError as e:
        raise ChitramError(str(e))
    decision = aspect.decide_output(probed, make_vertical=True)
    if decision["action"] != "crop_9_16":
        record = {"applied": False, "probe": probed, "decision": decision,
                  "reason": decision["reason"]}
        st["vertical"] = record
        save_state(d, st)
        json.dump(record, open(os.path.join(d, "vertical_crop.json"), "w"), indent=1)
        return record
    try:
        track = vertical.track_faces(picture, detector=detector)
    except aspect.AspectError as e:
        raise ChitramError(str(e))
    dst = os.path.join(d, "vertical_9_16.mp4")
    try:
        rendered = vertical.render_crop(picture, dst, track)
    except aspect.AspectError as e:
        raise ChitramError(str(e))
    record = {
        "applied": True,
        "probe": probed,
        "decision": decision,
        "fallback": track.get("fallback"),
        "fallback_reason": track.get("fallback_reason"),
        "faces_found": track.get("faces_found"),
        "detector": track.get("detector"),
        "crop": {"w": track.get("crop_w"), "h": track.get("crop_h"),
                 "x": rendered["track"].get("crop_x", track.get("crop_x")),
                 "out_w": rendered["width"], "out_h": rendered["height"],
                 "locked": True},
        "locked": True,
        "crop_x": rendered["track"].get("crop_x", track.get("crop_x")),
        "median_face_cx": track.get("median_face_cx"),
        "output": dst,
        "render_mode": rendered["track"].get("render_mode"),
        "path": track.get("path"),
    }
    json.dump(record, open(os.path.join(d, "vertical_crop.json"), "w"), indent=1, ensure_ascii=False)
    if os.path.isfile(cut):
        shutil.copy2(dst, cut)
        for v in VERSIONS:
            media = os.path.join(d, "captions-" + v, "assets", "media", "source.mp4")
            if os.path.isfile(media):
                shutil.copy2(dst, media)
    else:
        st["working_source"] = dst
    st["vertical"] = record
    st["aspect_output"] = aspect.probe_video(dst)
    save_state(d, st)
    from . import captions_edit
    if any(os.path.isdir(os.path.join(d, "captions-" + v)) for v in VERSIONS):
        record["captions"] = captions_edit.apply_caption_overrides(d)
    _record(d, "make_vertical", {"output": dst, "fallback": record["fallback"], "faces_found": record["faces_found"],
                                "locked": True, "crop_x": record["crop_x"]})
    record["audio"] = probe_audio(dst)
    return record
