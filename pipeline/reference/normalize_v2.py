#!/usr/bin/env python3
import json, os, time, urllib.request, urllib.error

SRC = "/workspace/video-editor/projects/mastercard-test/gemini/interactions/transcribe-1/transcript_gemini-transcribe-1.json"
OUT = "/workspace/video-editor/projects/mastercard-test/gemini/normalize-v2"
MODEL = "gemini-3.5-flash-lite"
BATCH = 120

def key():
    k = os.environ.get("GEMINI_API_KEY", "")
    return k.split("=", 1)[1] if k.startswith("GEMINI_API_KEY=") else k

def build_prompt(indexed_payload):
    return (
        "You are a Nepali-English code-switching transcript normalizer.\n"
        "Rules:\n"
        "1. Convert any English word written phonetically in Devanagari into standard English Latin spelling "
        "(e.g., 'गेटवे' -> 'gateway', 'मिटिङ' -> 'meeting', 'भिडियो' -> 'video').\n"
        "2. NEVER Romanize Nepali grammatical suffixes/postpositions (-लाई, -मा, -को, -ले, -हरू, -बाट). "
        "If an English word has a Nepali suffix attached (e.g., 'videolai', 'videoharu', 'channellai', 'videoma', "
        "'freelancerको'), write the English root in Latin followed by a space and the Nepali suffix in Devanagari "
        "(e.g., 'video लाई', 'video हरू', 'channel लाई', 'video मा', 'freelancer को').\n"
        "3. Keep all native Nepali words in Devanagari.\n"
        "4. Return the exact same number of items with matching 'index' values—never merge or drop tokens.\n\n"
        f"Tokens:\n{json.dumps(indexed_payload, ensure_ascii=False)}"
    )

def call(batch):
    body = {
        "contents": [{"role": "user", "parts": [{"text": build_prompt(batch)}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    data = json.dumps(body).encode()
    last = None
    for attempt in range(6):
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
            data=data,
            headers={"x-goog-api-key": key(), "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                resp = json.loads(r.read().decode())
            text = "".join(p.get("text", "") for p in resp["candidates"][0]["content"].get("parts", []))
            return json.loads(text), resp, text
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}: {e.read().decode()[:240]}"
            print(f"attempt {attempt} {last}", flush=True)
            if e.code in (400, 401, 403, 404):
                break
        except Exception as e:
            last = str(e)[:240]
            print(f"attempt {attempt} {last}", flush=True)
        time.sleep(min(4 * (attempt + 1), 20))
    raise RuntimeError(last or "failed")

def item_index(item):
    if "index" in item:
        return item["index"]
    if "i" in item:
        return item["i"]
    return None

def main():
    src = json.load(open(SRC))
    words = src["words"]
    normalized = [None] * len(words)
    issues = []
    for start in range(0, len(words), BATCH):
        batch = [{"index": i, "word": words[i]["word"]} for i in range(start, min(start + BATCH, len(words)))]
        t0 = time.time()
        out, raw, text = call(batch)
        json.dump(raw, open(os.path.join(OUT, f"raw_{start:04d}.json"), "w"), ensure_ascii=False, indent=1)
        open(os.path.join(OUT, f"raw_{start:04d}.txt"), "w").write(text)
        if not isinstance(out, list):
            issues.append(f"batch {start}: not a list")
            print(issues[-1], flush=True)
            continue
        if len(out) != len(batch):
            issues.append(f"batch {start}: length {len(out)} != {len(batch)}")
        by_index = {}
        for item in out:
            idx = item_index(item) if isinstance(item, dict) else None
            if idx is None:
                issues.append(f"batch {start}: item missing index {item}")
                continue
            by_index[idx] = item.get("word")
        for orig in batch:
            if orig["index"] not in by_index:
                issues.append(f"missing index {orig['index']}")
            else:
                normalized[orig["index"]] = by_index[orig["index"]]
        print(f"batch {start}-{start+len(batch)-1} returned {len(out)} {time.time()-t0:.1f}s", flush=True)

    result = []
    changed = 0
    for i, w in enumerate(words):
        nw = {
            "index": i,
            "original": w["word"],
            "word": normalized[i],
            "start": w["start"],
            "end": w["end"],
        }
        result.append(nw)
        if normalized[i] != w["word"]:
            changed += 1
    json.dump({
        "source_model": src.get("model"),
        "normalization_model": MODEL,
        "prompt": "user prompt with suffix rules",
        "word_count_in": len(words),
        "word_count_out": sum(x["word"] is not None for x in result),
        "changed": changed,
        "issues": issues,
        "words": result,
    }, open(os.path.join(OUT, "transcript_normalization_raw.json"), "w"), ensure_ascii=False, indent=1)

    with open(os.path.join(OUT, "transcript_normalization_raw.txt"), "w") as f:
        line, ls = [], None
        for w in result:
            if ls is None:
                ls = w["start"] or 0
            line.append("" if w["word"] is None else w["word"])
            text = "" if w["word"] is None else w["word"]
            if text.rstrip().endswith(("।", ".", "?", "!", ",")) and len(line) >= 8 or len(line) >= 14:
                f.write(f"[{int(ls//60):02d}:{ls%60:05.2f}] {' '.join(line)}\n")
                line, ls = [], None
        if line:
            f.write(f"[{int(ls//60):02d}:{ls%60:05.2f}] {' '.join(line)}\n")
    with open(os.path.join(OUT, "changes.tsv"), "w") as f:
        for w in result:
            if w["word"] != w["original"]:
                f.write(f"{w['index']}\t{w['original']}\t{w['word']}\t{w['start']}\t{w['end']}\n")
    print(f"words={len(result)} changed={changed} missing={sum(x['word'] is None for x in result)} issues={len(issues)}")
    for s in issues[:20]:
        print("ISSUE", s)

if __name__ == "__main__":
    main()
