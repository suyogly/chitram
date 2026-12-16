#!/workspace/video-editor/venvs/genai/bin/python
"""Transcribe an audio file with gemini-transcribe-1 via the Interactions API."""
import json, os, sys, time
from google import genai

def key():
    k = os.environ.get("GEMINI_API_KEY", "")
    return k.split("=", 1)[1] if k.startswith("GEMINI_API_KEY=") else k

def secs(v):
    if v is None: return None
    if isinstance(v, (int, float)): return float(v)
    return float(str(v).rstrip("s"))

def main():
    path, out_dir = sys.argv[1], sys.argv[2]
    model = sys.argv[3] if len(sys.argv) > 3 else "gemini-transcribe-1"
    os.makedirs(out_dir, exist_ok=True)
    client = genai.Client(api_key=key(), http_options={"api_version": "v1beta"})
    t0 = time.time()
    audio = client.files.upload(file=path)
    for _ in range(60):
        state = getattr(audio.state, "name", str(audio.state))
        if state == "ACTIVE": break
        if state == "FAILED": raise SystemExit("upload failed")
        time.sleep(2)
        audio = client.files.get(name=audio.name)
    print(f"uploaded in {time.time()-t0:.1f}s state={getattr(audio.state,'name',audio.state)} mime={audio.mime_type}", flush=True)
    t1 = time.time()
    resp = client.interactions.create(
        model=model,
        input=[{"type": "audio", "uri": audio.uri, "mime_type": audio.mime_type}],
        generation_config={"transcription_config": {"mode": {"type": "verbatim", "timestamp_granularities": ["word"]}}},
    )
    print(f"transcribed in {time.time()-t1:.1f}s status={getattr(resp,'status',None)}", flush=True)
    raw = resp.model_dump(mode="json") if hasattr(resp, "model_dump") else json.loads(resp.json())
    json.dump(raw, open(os.path.join(out_dir, f"raw_{model}.json"), "w"), ensure_ascii=False, indent=1)
    words = []
    for step in raw.get("steps") or []:
        for content in step.get("content") or []:
            for ann in content.get("annotations") or []:
                if ann.get("type") == "word_info":
                    words.append({"word": ann.get("text"), "start": secs(ann.get("start_offset")), "end": secs(ann.get("end_offset")), "speaker": ann.get("speaker"), "language": ann.get("language_code")})
    text = getattr(resp, "output_text", None) or raw.get("output_text") or ""
    base = os.path.join(out_dir, f"transcript_{model}")
    json.dump({"model": model, "api": "interactions", "source": path, "words": words, "text": text}, open(base + ".json", "w"), ensure_ascii=False, indent=1)
    with open(base + ".txt", "w") as f:
        if words:
            line, ls = [], None
            for w in words:
                if ls is None: ls = w["start"] or 0
                line.append(w["word"] or "")
                if (w["word"] or "").rstrip().endswith(("।", ".", "?", "!")) or len(line) >= 14:
                    f.write(f"[{int(ls//60):02d}:{ls%60:05.2f}] {' '.join(line)}\n"); line, ls = [], None
            if line: f.write(f"[{int(ls//60):02d}:{ls%60:05.2f}] {' '.join(line)}\n")
        else:
            f.write(text + "\n")
    print(f"words={len(words)} text_chars={len(text)} out={base}.txt", flush=True)
    try: client.files.delete(name=audio.name)
    except Exception as e: print("delete skipped", str(e)[:120])

if __name__ == "__main__":
    main()
