#!/usr/bin/env python3
"""Minimal stdio MCP server: transcribe a local audio/video file with Gemini Transcribe."""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request, urllib.error

MODELS = {"transcribe-1": "gemini-transcribe-1", "3.5-transcribe": "gemini-3.5-transcribe", "3.5-flash-lite": "gemini-3.5-flash-lite"}

def key():
    k = os.environ.get("GEMINI_API_KEY", "")
    return k.split("=", 1)[1] if k.startswith("GEMINI_API_KEY=") else k

def to_mp3(path, start=None, dur=None):
    fd, out = tempfile.mkstemp(suffix=".mp3"); os.close(fd)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    if start is not None: cmd += ["-ss", str(start)]
    if dur is not None: cmd += ["-t", str(dur)]
    cmd += ["-i", path, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "48k", out]
    subprocess.check_call(cmd)
    return out

def duration(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).decode())

GENAI_PY = "/workspace/video-editor/venvs/genai/bin/python"
INTERACTIONS_SCRIPT = "/workspace/video-editor/connectors/gemini-transcribe/interactions_transcribe.py"

def upload_and_interact(model, mp3):
    """Files API upload + POST /v1beta/interactions, verbatim + word timestamps."""
    import urllib.request
    data = open(mp3, "rb").read()
    start = urllib.request.Request(
        "https://generativelanguage.googleapis.com/upload/v1beta/files",
        data=json.dumps({"file": {"display_name": os.path.basename(mp3)}}).encode(),
        headers={
            "x-goog-api-key": key(),
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(len(data)),
            "X-Goog-Upload-Header-Content-Type": "audio/mp3",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(start, timeout=120) as r:
        upload_url = r.headers.get("X-Goog-Upload-URL")
    put = urllib.request.Request(
        upload_url, data=data,
        headers={"Content-Length": str(len(data)), "X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize"},
        method="POST",
    )
    with urllib.request.urlopen(put, timeout=300) as r:
        info = json.loads(r.read().decode())
    f = info.get("file", info)
    name, uri, mime, state = f.get("name"), f.get("uri"), f.get("mimeType") or "audio/mp3", f.get("state")
    for _ in range(60):
        if state == "ACTIVE": break
        if state == "FAILED": raise RuntimeError("file upload failed")
        time.sleep(2)
        g = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/{name}", headers={"x-goog-api-key": key()})
        with urllib.request.urlopen(g, timeout=60) as r:
            f = json.loads(r.read().decode())
        state, uri, mime = f.get("state"), f.get("uri"), f.get("mimeType") or mime
    body = {
        "model": model,
        "input": [{"type": "audio", "uri": uri, "mime_type": mime}],
        "generation_config": {"transcription_config": {"mode": {"type": "verbatim", "timestamp_granularities": ["word"]}}},
    }
    last = None
    for attempt in range(4):
        req = urllib.request.Request(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            data=json.dumps(body).encode(),
            headers={"x-goog-api-key": key(), "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                resp = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read().decode()[:400]}"
            if e.code in (400, 401, 403, 404): raise RuntimeError(last)
        except Exception as e:
            last = str(e)[:300]
        time.sleep(min(5 * (attempt + 1), 20))
    else:
        raise RuntimeError(last or "interactions request failed")
    if name:
        try:
            d = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/{name}", headers={"x-goog-api-key": key()}, method="DELETE")
            urllib.request.urlopen(d, timeout=30).read()
        except Exception:
            pass
    return resp

def words_from_interaction(resp, offset=0.0):
    words, texts = [], []
    if resp.get("output_text"): texts.append(resp["output_text"])
    for step in resp.get("steps") or []:
        for content in step.get("content") or []:
            if content.get("text") and content.get("text") not in texts:
                texts.append(content["text"])
            for ann in content.get("annotations") or []:
                if ann.get("type") == "word_info":
                    st, en = secs(ann.get("start_offset")), secs(ann.get("end_offset"))
                    words.append({"word": ann.get("text"), "start": None if st is None else round(offset + st, 3), "end": None if en is None else round(offset + en, 3)})
    return words, texts

def call(model, mp3, prompt=None):
    audio = {"inlineData": {"mimeType": "audio/mp3", "data": base64.b64encode(open(mp3, "rb").read()).decode()}}
    if "transcribe" in model:
        body = {"contents": [{"parts": [audio]}], "generationConfig": {"audioTranscriptionConfig": {"mode": "VERBATIM", "wordTimestamp": True}}}
    else:
        body = {"contents": [{"role": "user", "parts": [{"text": prompt or DEFAULT_PROMPT}, audio]}], "generationConfig": {"temperature": 0}}
    data = json.dumps(body).encode()
    last = None
    for attempt in range(6):
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", data=data,
                                     headers={"x-goog-api-key": key(), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read().decode()[:300]}"
            if e.code in (400, 401, 403, 404): break
        except Exception as e:
            last = str(e)[:300]
        time.sleep(min(5 * (attempt + 1), 30))
    raise RuntimeError(last or "request failed")

DEFAULT_PROMPT = ("Transcribe this audio verbatim in the original languages and scripts, with segment start and end times in seconds. "
                  "Do not translate or summarise. Return only the transcript.")

def secs(v):
    if v is None: return None
    if isinstance(v, (int, float)): return float(v)
    return float(str(v).rstrip("s"))

def transcribe(args):
    path = args["file_path"]
    model = MODELS.get(args.get("model", "transcribe-1"), args.get("model", "gemini-transcribe-1"))
    chunk = float(args.get("chunk_seconds", 30))
    out_dir = args.get("output_dir") or os.path.join(os.path.dirname(os.path.abspath(path)), "gemini_transcript")
    os.makedirs(out_dir, exist_ok=True)
    total = duration(path)
    words, texts, notes = [], [], []
    a = 0.0; i = 0
    if "transcribe" in model:
        mp3 = to_mp3(path)
        try:
            resp = upload_and_interact(model, mp3)
        finally:
            os.unlink(mp3)
        json.dump(resp, open(os.path.join(out_dir, f"raw_{model}_interactions.json"), "w"), ensure_ascii=False, indent=1)
        words, texts = words_from_interaction(resp)
        i = 1
        if not words and not texts:
            notes.append("interactions response had no transcript")
    while "transcribe" not in model and a < total - 0.3:
        b = min(a + chunk, total)
        mp3 = to_mp3(path, a, b - a)
        try:
            resp = call(model, mp3, args.get("prompt"))
        finally:
            os.unlink(mp3)
        json.dump(resp, open(os.path.join(out_dir, f"raw_{model}_{i:02d}.json"), "w"), ensure_ascii=False, indent=1)
        parts = resp["candidates"][0]["content"].get("parts", [])
        for p in parts:
            at = p.get("audioTranscription")
            if at:
                texts.append(at.get("text", ""))
                for w in at.get("words", []):
                    words.append({"word": w["word"], "start": round(a + secs(w.get("startOffset")), 3), "end": round(a + secs(w.get("endOffset")), 3)})
            elif p.get("text"):
                texts.append(p["text"])
        if not parts: notes.append(f"chunk {i} [{a:.1f}-{b:.1f}] returned no text")
        a = b; i += 1
    base = os.path.join(out_dir, f"transcript_{model}")
    with open(base + ".json", "w") as f:
        json.dump({"model": model, "source": path, "duration": total, "words": words, "text": "\n".join(texts)}, f, ensure_ascii=False, indent=1)
    with open(base + ".txt", "w") as f:
        if words:
            line, ls = [], None
            for w in words:
                if ls is None: ls = w["start"]
                line.append(w["word"])
                if w["word"].rstrip().endswith(("।", ".", "?", "!")) or len(line) >= 14:
                    f.write(f"[{int(ls//60):02d}:{ls%60:05.2f}] {' '.join(line)}\n"); line, ls = [], None
            if line: f.write(f"[{int(ls//60):02d}:{ls%60:05.2f}] {' '.join(line)}\n")
        else:
            f.write("\n".join(texts) + "\n")
    return {"model": model, "chunks": i, "words": len(words), "json": base + ".json", "txt": base + ".txt", "notes": notes,
            "preview": open(base + ".txt").read()[:1500]}

TOOLS = [{"name": "gemini_transcribe",
          "description": "Transcribe a local audio or video file. Extracts the audio track to mono 16 kHz mp3 first. Default model gemini-transcribe-1 uses the Interactions API (/v1beta/interactions) with mode.type verbatim and timestamp_granularities [word], as one request for the whole file. 3.5-flash-lite still uses generateContent in chunks. Writes transcript JSON and TXT and returns their paths.",
          "inputSchema": {"type": "object", "properties": {
              "file_path": {"type": "string", "description": "Absolute path to an audio or video file on this computer."},
              "model": {"type": "string", "description": "transcribe-1 (default), 3.5-transcribe, or 3.5-flash-lite."},
              "chunk_seconds": {"type": "number", "description": "Chunk length in seconds, default 30."},
              "output_dir": {"type": "string", "description": "Where to write outputs."},
              "prompt": {"type": "string", "description": "Prompt for 3.5-flash-lite only."}},
              "required": ["file_path"]}}]

def send(msg):
    sys.stdout.write(json.dumps(msg) + "\n"); sys.stdout.flush()

for line in sys.stdin:
    line = line.strip()
    if not line: continue
    req = json.loads(line)
    mid, method = req.get("id"), req.get("method")
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": req.get("params", {}).get("protocolVersion", "2024-11-05"),
              "capabilities": {"tools": {}}, "serverInfo": {"name": "gemini-transcribe", "version": "0.1.0"}}})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        try:
            res = transcribe(req["params"].get("arguments", {}))
            send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1)}]}})
        except Exception as e:
            send({"jsonrpc": "2.0", "id": mid, "result": {"isError": True, "content": [{"type": "text", "text": str(e)}]}})
    elif method == "ping":
        send({"jsonrpc": "2.0", "id": mid, "result": {}})
    elif mid is not None:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}})
