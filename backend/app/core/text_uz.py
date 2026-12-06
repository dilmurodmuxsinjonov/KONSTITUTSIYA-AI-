"""Uzbek language normalization, Cyrillic-to-Latin transliteration, apostrophe unification, and agglutinative stemming."""

from __future__ import annotations

import re

# Complete Uzbek Cyrillic -> Standard Latin transliteration mapping
_CYR_MULTI: dict[str, str] = {
    "Ў": "O'", "ў": "o'",
    "Ғ": "G'", "ғ": "g'",
    "Қ": "Q",  "қ": "q",
    "Ҳ": "H",  "ҳ": "h",
    "Ш": "Sh", "ш": "sh",
    "Ч": "Ch", "ч": "ch",
    "Ё": "Yo", "ё": "yo",
    "Ю": "Yu", "ю": "yu",
    "Я": "Ya", "я": "ya",
    "Щ": "Sh", "щ": "sh",
    "Ц": "Ts", "ц": "ts",
    "Ъ": "'",  "ъ": "'",
    "Ь": "",   "ь": "",
    "Э": "E",  "э": "e",
}

_CYR_SINGLE: dict[str, str] = {
    "А": "A", "а": "a", "Б": "B", "б": "b", "В": "V", "в": "v",
    "Г": "G", "г": "g", "Д": "D", "д": "d", "Е": "E", "е": "e",
    "Ж": "J", "ж": "j", "З": "Z", "з": "z", "И": "I", "и": "i",
    "Й": "Y", "й": "y", "К": "K", "к": "k", "Л": "L", "л": "l",
    "М": "M", "м": "m", "Н": "N", "н": "n", "О": "O", "о": "o",
    "П": "P", "п": "p", "Р": "R", "р": "r", "С": "S", "с": "s",
    "Т": "T", "т": "t", "У": "U", "у": "u", "Ф": "F", "ф": "f",
    "Х": "X", "х": "x", "Ы": "I", "ы": "i",
}

_CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")

# Ordered longest-first Uzbek suffixes for BM25/FTS5 root normalization
_UZ_SUFFIXES: tuple[str, ...] = (
    "larimizning", "larimizdan", "larimizga", "larimizni", "larimizda",
    "larining", "laridan", "lariga", "larini", "larida", "lardagi",
    "dagilar", "chilik", "larimiz", "larning", "lardan", "larga", "larni", "larda",
    "ning", "dagi", "dan", "ga", "ka", "qa", "ni", "da", "lar",
    "lik", "siz", "chi", "imiz", "ingiz",
)

# Stopwords excluded from lexical search weighting
UZ_STOPWORDS: frozenset[str] = frozenset({
    "va", "ham", "hamda", "yoki", "yoxud", "bilan", "uchun", "ko'ra", "bo'yicha",
    "haqida", "to'g'risida", "bu", "shu", "u", "ular", "kim", "nima", "qanday",
    "qaysi", "qancha", "nechta", "necha", "mumkin", "mumkinmi", "kerak", "shart",
    "lozim", "emas", "bor", "yo'q", "bo'lsa", "agar", "holatda", "holda",
    "o'zbekiston", "respublikasi", "respublikasining", "konstitutsiya",
    "konstitutsiyasi", "konstitutsiyasining", "konstitutsiyasida",
})


def contains_cyrillic(text: str) -> bool:
    return bool(_CYRILLIC_RE.search(text))


def cyrillic_to_latin(text: str) -> str:
    if not contains_cyrillic(text):
        return text
    out: list[str] = []
    n = len(text)
    for i, ch in enumerate(text):
        if ch in ("Е", "е"):
            prev = text[i - 1] if i > 0 else " "
            if i == 0 or not (prev.isalpha() and _CYRILLIC_RE.match(prev)):
                out.append("Ye" if ch == "Е" else "ye")
            else:
                out.append("E" if ch == "Е" else "e")
            continue
        if ch in ("Ц", "ц"):
            prev = text[i - 1] if i > 0 else " "
            if i == 0 or not prev.isalpha():
                out.append("S" if ch == "Ц" else "s")
            else:
                out.append("Ts" if ch == "Ц" else "ts")
            continue
        if ch in _CYR_MULTI:
            out.append(_CYR_MULTI[ch])
        elif ch in _CYR_SINGLE:
            out.append(_CYR_SINGLE[ch])
        else:
            out.append(ch)
    return "".join(out)


def normalize_apostrophes(text: str) -> str:
    # Unify all 7+ apostrophe/modifier variants into standard ASCII '
    text = re.sub(r"([OoGg])[\u02BB\u02BC\u2018\u2019`´ʹʼʻ‘’']", r"\1'", text)
    text = re.sub(r"[\u02BB\u02BC\u2018\u2019`´ʹʼʻ‘’]", "'", text)
    return text


def normalize_uz(text: str) -> str:
    """Transliterate Cyrillic->Latin, unify apostrophes, collapse whitespace."""
    if not text:
        return ""
    text = cyrillic_to_latin(text)
    text = normalize_apostrophes(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def stem_word_uz(word: str) -> str:
    w = word.lower().strip("'")
    if len(w) <= 4:
        return w
    for suf in _UZ_SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def stem_text_uz(text: str) -> str:
    norm = normalize_uz(text).lower()
    tokens = re.findall(r"[a-z0-9']+", norm)
    stems = [stem_word_uz(t) for t in tokens if len(t) >= 2]
    return " ".join(stems)


def split_clauses_uz(query: str, max_clauses: int = 4) -> list[str]:
    """Split multi-part situational legal queries into meaningful sub-clauses."""
    norm = normalize_uz(query)
    parts = re.split(r"[.;?!]+|\s+(?:hamda|lekin|biroq|shuningdek|va\s+shu|agar)\s+|,\s+", norm, flags=re.I)
    cleaned = [p.strip() for p in parts if len(p.strip()) >= 12]
    if not cleaned:
        return [norm]
    if norm not in cleaned:
        cleaned.insert(0, norm)
    return cleaned[:max_clauses]
