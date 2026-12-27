"""Phrase spelling joins for romanized captions (for example "Suyog Lee" -> "suyogly").

romanized_spellings.json may hold "phrases": a list of
  {"original": [Devanagari words in a row], "replace": [displayed words]}
A phrase matches only when the consecutive caption tokens have exactly those
Devanagari originals, so "Suyog Dev Khanal" (सुयोग देव खनाल) is never touched.
The joined words become one displayed word that starts when the first word
started and carries all their token indices. A phrase may cross a caption
boundary; its words are then pulled into the caption where it starts.
"""
import json
import os

SPELLINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "romanized_spellings.json")


def _align(words, toks, rom):
    """For each displayed word, (token, is_first_word_of_token)."""
    owner = []
    wi = 0
    for t in toks:
        if wi >= len(words):
            break
        parts = _strip_words(rom.get(t, ""))
        n = 1
        if len(parts) > 1 and wi + len(parts) <= len(words) and \
                [_norm(x) for x in words[wi:wi + len(parts)]] == [_norm(x) for x in parts]:
            n = len(parts)
        for j in range(n):
            if wi < len(words):
                owner.append((t, j == 0))
                wi += 1
    while len(owner) < len(words):
        owner.append((None, False))
    # if alignment failed (counts do not add up), fall back to positional mapping
    if len(toks) == len(words):
        owner = [(t, True) for t in toks]
    return owner


def _norm(s):
    return _strip(s).lower()


def load_phrases():
    try:
        data = json.load(open(SPELLINGS_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for p in data.get("phrases") or []:
        orig = [str(x).strip() for x in (p.get("original") or [])]
        rep = [str(x) for x in (p.get("replace") or [])]
        if len(orig) >= 2 and rep:
            out.append((orig, rep))
    out.sort(key=lambda x: -len(x[0]))
    return out


def _originals(d):
    for rel in ("captions/romanized/transcript_romanized_corrected.json", "words_repaired_for_cut.json"):
        p = os.path.join(d, rel)
        if os.path.isfile(p):
            data = json.load(open(p, encoding="utf-8"))
            words = data["words"] if isinstance(data, dict) else data
            return {int(w.get("index", i)): (w.get("original") or w.get("word") or "") for i, w in enumerate(words)}
    return {}


def _romanized(d):
    p = os.path.join(d, "captions/romanized/transcript_romanized_corrected.json")
    if os.path.isfile(p):
        data = json.load(open(p, encoding="utf-8"))
        words = data["words"] if isinstance(data, dict) else data
        return {int(w.get("index", i)): (w.get("word") or "") for i, w in enumerate(words)}
    return {}


def _strip_words(s):
    return [x for x in (s or "").split() if x]


def _strip(s):
    return (s or "").strip().strip(",?!.;:।\"'")


def apply_phrase_spellings(d, groups):
    """Return (groups, changed) with phrase joins applied to romanized caption groups."""
    phrases = load_phrases()
    if not phrases or not groups:
        return groups, 0
    orig = _originals(d)
    rom = _romanized(d)
    if not orig:
        return groups, 0
    # flat list of displayed words with their group and token. A token can show as
    # two words ("barsa dekhi"); such words are never part of a phrase match.
    flat = []
    spans = {}
    for gi, g in enumerate(groups):
        words = (g.get("text") or "").split()
        toks = [int(t) for t in (g.get("token_indices") or [])]
        starts = list(g.get("word_starts") or [])
        owner = _align(words, toks, rom)
        for wi, w in enumerate(words):
            t, first = owner[wi]
            flat.append({"g": gi, "wi": wi, "w": w, "t": t, "ok": first and t is not None,
                         "s": starts[wi] if wi < len(starts) else None})
    changed = 0
    out = []
    k = 0
    while k < len(flat):
        hit = None
        for po, pr in phrases:
            L = len(po)
            seq = flat[k:k + L]
            if len(seq) == L and all(x["ok"] for x in seq) \
                    and all(_strip(orig.get(x["t"])) == po[j] for j, x in enumerate(seq)) \
                    and all(_norm(x["w"]) == _norm(rom.get(x["t"], "")) for x in seq) \
                    and all(seq[j + 1]["t"] == seq[j]["t"] + 1 for j in range(L - 1)):
                hit = (L, pr, seq)
                break
        if not hit:
            out.append(dict(flat[k], members=[flat[k]["t"]] if flat[k]["t"] is not None else []))
            k += 1
            continue
        L, pr, seq = hit
        # keep trailing punctuation of the last word
        tail = ""
        last = seq[-1]["w"]
        while last and last[-1] in ",?!":
            tail = last[-1] + tail
            last = last[:-1]
        reps = list(pr)
        reps[-1] = reps[-1] + tail
        for j, rw in enumerate(reps):
            out.append({"g": seq[0]["g"], "w": rw, "t": seq[0]["t"], "s": seq[0]["s"],
                        "members": [x["t"] for x in seq], "joined": True,
                        "moved": any(x["g"] != seq[0]["g"] for x in seq)})
            for x in seq:
                if x["g"] != seq[0]["g"]:
                    x["moved"] = True
        changed += 1
        k += L
    if not changed:
        return groups, 0
    touched = set(x["g"] for x in out if x.get("moved") or x.get("joined"))
    touched |= set(x["g"] for x in flat if x.get("moved"))
    new_groups = []
    for gi, g in enumerate(groups):
        if gi not in touched:
            new_groups.append(g)
            continue
        items = [x for x in out if x["g"] == gi]
        if not items:
            continue
        ng = dict(g)
        ng["words"] = [x["w"] for x in items]
        ng["text"] = " ".join(ng["words"])
        toks = []
        for x in items:
            for t in x["members"]:
                if t not in toks:
                    toks.append(t)
        ng["token_indices"] = toks
        if g.get("word_starts") is not None:
            ng["word_starts"] = [x["s"] for x in items]
        if "displayed_words" in ng:
            ng["displayed_words"] = len(ng["words"])
        if ng.get("word_starts") and items[0].get("wi", 0) != 0 and "first_word_start" in ng and items[0]["s"] is not None:
            ng["first_word_start"] = items[0]["s"]
        new_groups.append(ng)
    return new_groups, changed
