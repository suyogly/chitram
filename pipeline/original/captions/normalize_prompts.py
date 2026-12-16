#!/usr/bin/env python3
"""Nepali-English transcript normalizer with two prompt versions, selectable by intent.

  --mode devanagari : Devanagari + English (suffix rules). English words written phonetically in
                      Devanagari become standard English spelling; Nepali stays in Devanagari.
  --mode romanized  : Full romanized (Latin) Nepali + English. Nepali words become Latin-letter
                      romanized Nepali; English words keep standard English spelling.

Both modes keep a strict 1-to-1 mapping (same number of items, same 'index' values) and keep the
source timestamps. Both strip full stops '.' and purnabiram '।' from the output words
(display-only strip; the untouched model text is kept in 'model_word').

Examples:
  python3 normalize_prompts.py --mode romanized \
      --src ../gemini/interactions/transcribe-1/transcript_gemini-transcribe-1.json --text-field word \
      --out romanized/transcript_romanized_raw.json
  python3 normalize_prompts.py --mode devanagari \
      --src ../gemini/interactions/transcribe-1/transcript_gemini-transcribe-1.json --text-field word \
      --out devanagari/transcript_devanagari_raw.json
  python3 normalize_prompts.py --mode romanized --print-prompts
"""
import argparse, json, os, sys, time, urllib.request, urllib.error

MODEL = "gemini-3.5-flash-lite"
BATCH = 120

def key():
    k = os.environ.get("GEMINI_API_KEY", "")
    return k.split("=", 1)[1] if k.startswith("GEMINI_API_KEY=") else k

# ---------------------------------------------------------------- prompt 1: Devanagari + English (Suyog's exact wording)
def prompt_devanagari(indexed_payload):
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

# ---------------------------------------------------------------- prompt 2: fully romanized (Suyog's exact wording)
def prompt_romanized(indexed_payload):
    return (
        "You are a Nepali-English Romanizer for video captions.\n"
        "Convert EVERY token into natural, readable Romanized Nepali (Latin script) while keeping "
        "English words in standard English spelling.\n"
        "Examples:\n"
        "- 'यदि' -> 'Yadi'\n"
        "- 'तपाईंले' -> 'tapaile'\n"
        "- 'मार्फत' -> 'marfat'\n"
        "- 'गर्नुहुन्छ' -> 'garnuhuncha'\n"
        "- 'videolai' / 'videoलाई' -> 'video lai'\n"
        "- 'channellai' -> 'channel lai'\n\n"
        "CRITICAL RULES:\n"
        "1. Use natural Nepali social-media/YouTube Romanization (e.g., 'chha' or 'cha', 'garnuhola', 'sakincha').\n"
        "2. Separate attached Nepali postpositions from English stems with a space ('video lai', 'video haru', 'video ma').\n"
        "3. Return the EXACT same number of items with matching 'index' values. Never merge, split, or drop any item.\n\n"
        f"Tokens:\n{json.dumps(indexed_payload, ensure_ascii=False)}"
    )

PROMPTS = {"devanagari": prompt_devanagari, "romanized": prompt_romanized}

def strip_stops(s):
    return None if s is None else s.replace(".", "").replace("।", "").strip()

def call(prompt_text):
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt_text}]}],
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
            try:
                return json.loads(text), resp, text
            except Exception:
                return None, resp, text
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
    if isinstance(item, dict):
        if "index" in item:
            return item["index"]
        if "i" in item:
            return item["i"]
    return None

def check_batch(out, batch):
    """Return (by_index, problems). 1-to-1 holds when problems is empty."""
    problems = []
    if not isinstance(out, list):
        return {}, ["response is not a JSON list"]
    if len(out) != len(batch):
        problems.append(f"length {len(out)} != {len(batch)}")
    by_index = {}
    for item in out:
        idx = item_index(item)
        if idx is None:
            problems.append(f"item missing index: {item}")
            continue
        if idx in by_index:
            problems.append(f"duplicate index {idx}")
        by_index[idx] = item.get("word")
    expected = {b["index"] for b in batch}
    for b in batch:
        if b["index"] not in by_index:
            problems.append(f"missing index {b['index']}")
        elif not isinstance(by_index[b["index"]], str):
            problems.append(f"index {b['index']} has no string word")
    extra = set(by_index) - expected
    if extra:
        problems.append(f"unexpected indices {sorted(extra)}")
    return by_index, problems

def load_words(path, text_field):
    src = json.load(open(path))
    words = src["words"] if isinstance(src, dict) else src
    out = []
    for i, w in enumerate(words):
        text = w.get(text_field)
        if text is None:
            text = w.get("word") or w.get("original")
        out.append({"index": w.get("index", i), "text": text, "start": w.get("start"), "end": w.get("end"),
                    "original": w.get("original", w.get("word"))})
    return src, out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=sorted(PROMPTS), required=True, help="devanagari | romanized")
    ap.add_argument("--src", help="input transcript JSON (list or {'words': [...]})")
    ap.add_argument("--text-field", default="word", help="field holding the input text of each word")
    ap.add_argument("--out", help="output JSON path")
    ap.add_argument("--raw-dir", help="directory for raw batch responses (default: next to --out)")
    ap.add_argument("--batch", type=int, default=BATCH)
    ap.add_argument("--print-prompts", action="store_true", help="print both prompt texts and exit")
    a = ap.parse_args()

    if a.print_prompts:
        for m, f in PROMPTS.items():
            print(f"===== {m} =====\n" + f([{"index": 0, "word": "..."}]) + "\n")
        return
    if not a.src or not a.out:
        ap.error("--src and --out are required")
    out_dir = os.path.dirname(os.path.abspath(a.out))
    raw_dir = a.raw_dir or os.path.join(out_dir, f"raw_{a.mode}")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(raw_dir, exist_ok=True)

    src, words = load_words(a.src, a.text_field)
    result_text = [None] * len(words)
    issues, retried = [], []
    build = PROMPTS[a.mode]
    for start in range(0, len(words), a.batch):
        batch = [{"index": words[i]["index"], "word": words[i]["text"]} for i in range(start, min(start + a.batch, len(words)))]
        for attempt in (1, 2):
            t0 = time.time()
            out, raw, text = call(build(batch))
            tag = f"raw_{a.mode}_{start:04d}" + ("" if attempt == 1 else "_retry")
            json.dump(raw, open(os.path.join(raw_dir, tag + ".json"), "w"), ensure_ascii=False, indent=1)
            open(os.path.join(raw_dir, tag + ".txt"), "w").write(text)
            by_index, problems = check_batch(out, batch)
            print(f"batch {start}-{start+len(batch)-1} attempt {attempt}: returned "
                  f"{len(out) if isinstance(out, list) else 'non-list'} problems={len(problems)} {time.time()-t0:.1f}s", flush=True)
            if not problems:
                break
            if attempt == 1:
                retried.append({"batch_start": start, "problems": problems})
        if problems:
            issues.append({"batch_start": start, "problems_after_retry": problems})
        for pos, b in enumerate(batch):
            result_text[start + pos] = by_index.get(b["index"]) if isinstance(by_index.get(b["index"]), str) else None

    result, changed = [], 0
    for i, w in enumerate(words):
        mw = result_text[i]
        nw = {"index": w["index"], "original": w["original"], "input": w["text"], "model_word": mw,
              "word": strip_stops(mw), "start": w["start"], "end": w["end"]}
        result.append(nw)
        if mw != w["text"]:
            changed += 1
    summary = {
        "source": os.path.abspath(a.src),
        "mode": a.mode,
        "normalization_model": MODEL,
        "word_count_in": len(words),
        "word_count_out": sum(x["word"] is not None for x in result),
        "one_to_one": not issues and all(x["word"] is not None for x in result),
        "changed": changed,
        "retried_batches": retried,
        "issues": issues,
        "postprocess": "stripped '.' and '।' into 'word'; 'model_word' is the untouched model output",
        "words": result,
    }
    json.dump(summary, open(a.out, "w"), ensure_ascii=False, indent=1)
    txt = os.path.splitext(a.out)[0] + ".txt"
    with open(txt, "w") as f:
        line, ls = [], None
        for w in result:
            if ls is None:
                ls = w["start"] or 0
            t = w["word"] or ""
            line.append(t)
            if (t.endswith((",", "?", "!")) and len(line) >= 8) or len(line) >= 14:
                f.write(f"[{int(ls//60):02d}:{ls%60:05.2f}] {' '.join(line)}\n")
                line, ls = [], None
        if line:
            f.write(f"[{int(ls//60):02d}:{ls%60:05.2f}] {' '.join(line)}\n")
    print(json.dumps({k: summary[k] for k in ("mode", "word_count_in", "word_count_out", "one_to_one", "changed", "retried_batches", "issues")}, ensure_ascii=False))

if __name__ == "__main__":
    main()
