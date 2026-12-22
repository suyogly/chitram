"""Split caption text into grapheme clusters.

Letter-by-letter animation must not break Devanagari: a consonant plus virama
plus the next consonant, a dependent vowel, nukta, or other combining mark stays
one cluster. Latin text splits into characters, keeping combining accents with
their base letter.
"""
import unicodedata

VIRAMA = "\u094d"
ZWJ = "\u200d"
ZWNJ = "\u200c"
NUKTA = "\u093c"

# Dependent vowels, anusvara, chandrabindu, visarga, and related marks.
_DEVA_MARKS = set(
    [VIRAMA, NUKTA, ZWJ, ZWNJ]
    + [chr(c) for c in range(0x0900, 0x0904)]  # chandrabindu, anusvara, visarga
    + [chr(c) for c in range(0x093A, 0x094F)]  # vowel signs, virama, extras
    + [chr(c) for c in range(0x0951, 0x0958)]
    + [chr(c) for c in range(0x0962, 0x0964)]
    + ["\u094d"]
)


def _is_devanagari(ch):
    o = ord(ch)
    return 0x0900 <= o <= 0x097F or 0xA8E0 <= o <= 0xA8FF


def _is_extend(ch):
    if ch in _DEVA_MARKS or ch in (ZWJ, ZWNJ):
        return True
    cat = unicodedata.category(ch)
    if cat in ("Mn", "Mc", "Me"):
        return True
    return False


def split_graphemes(text):
    """Return grapheme clusters for `text` (never empty strings)."""
    if not text:
        return []
    clusters = []
    i = 0
    n = len(text)
    while i < n:
        start = i
        i += 1
        # Absorb extending marks, and Devanagari conjuncts joined by virama.
        while i < n:
            ch = text[i]
            prev = text[i - 1]
            if _is_extend(ch):
                i += 1
                continue
            if prev == VIRAMA and (_is_devanagari(ch) or ch in (ZWJ, ZWNJ)):
                i += 1
                continue
            if prev in (ZWJ, ZWNJ) and _is_devanagari(ch):
                i += 1
                continue
            break
        clusters.append(text[start:i])
    return clusters
