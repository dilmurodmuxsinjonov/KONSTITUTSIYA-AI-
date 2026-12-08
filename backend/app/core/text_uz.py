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
    "munosabat", "tufayli", "narsa", "barcha", "hamma", "har", "kimdir", "inson",
    "shaxs", "fuqaro", "o'zbekiston", "respublikasi", "respublikasining", "konstitutsiya",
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
    first_pass = re.split(r"[.;?!]+|\s+(?:hamda|lekin|biroq|shuningdek|va\s+shu|agar)\s+|,\s+", norm, flags=re.I)
    parts: list[str] = []
    for seg in first_pass:
        seg_s = seg.strip()
        if len(seg_s) > 45 and re.search(r"(?:mi|qaysi|qanday|nima|kim|qancha|necha)\s+va\s+", seg_s, flags=re.I):
            sub_segs = [p.strip() for p in re.split(r"\s+va\s+", seg_s, maxsplit=1, flags=re.I)]
            if len(sub_segs) == 2 and all(len(s.split()) >= 3 for s in sub_segs):
                parts.extend(sub_segs)
                continue
        parts.append(seg_s)
    cleaned = [p for p in parts if len(p) >= 12]
    if not cleaned:
        return [norm]
    if norm not in cleaned:
        cleaned.insert(0, norm)
    return cleaned[:max_clauses]


# Common informal / typo / apostrophe-dropped Uzbek words -> canonical Latin forms
_COLLOQUIAL_WORD_MAP: dict[str, str] = {
    "agr": "agar",
    "agarda": "agar",
    "bolsam": "bo'lsam",
    "bolsang": "bo'lsang",
    "bolsangiz": "bo'lsangiz",
    "bolsa": "bo'lsa",
    "bolib": "bo'lib",
    "boladi": "bo'ladi",
    "bolgan": "bo'lgan",
    "bolmasa": "bo'lmasa",
    "bolish": "bo'lish",
    "bolishi": "bo'lishi",
    "bolim": "bo'lim",
    "bolimda": "bo'limda",
    "sotuchu": "sotuvchi",
    "sotuvchu": "sotuvchi",
    "sotuvci": "sotuvchi",
    "son": "so'ng",
    "song": "so'ng",
    "keyn": "keyin",
    "qolga": "qo'lga",
    "qolimda": "qo'limda",
    "qolidan": "qo'lidan",
    "qol": "qo'l",
    "ogirlagan": "o'g'irlagan",
    "ogirlangan": "o'g'irlangan",
    "ogirlangani": "o'g'irlangani",
    "ogirlanganligi": "o'g'irlanganligi",
    "ogirlik": "o'g'irlik",
    "ogri": "o'g'ri",
    "oz": "o'z",
    "ozim": "o'zim",
    "ozimni": "o'zimni",
    "ozini": "o'zini",
    "oziga": "o'ziga",
    "ozgarish": "o'zgarish",
    "ozgartirish": "o'zgartirish",
    "ozgartish": "o'zgartish",
    "ozbekiston": "o'zbekiston",
    "togri": "to'g'ri",
    "togrisida": "to'g'risida",
    "soroq": "so'roq",
    "sorov": "so'rov",
    "sorash": "so'rash",
    "soradi": "so'radi",
    "sorasa": "so'rasa",
    "tolash": "to'lash",
    "tolov": "to'lov",
    "tolamasa": "to'lamasa",
    "korsatma": "ko'rsatma",
    "korib": "ko'rib",
    "kora": "ko'ra",
    "otkazish": "o'tkazish",
    "qoyish": "qo'yish",
    "qoyilgan": "qo'yilgan",
    "malumot": "ma'lumot",
    "etibor": "e'tibor",
    "taminlash": "ta'minlash",
    "hibis": "hibs",
    "hibisga": "hibsga",
    "militsa": "militsiya",
    "militso": "militsiya",
    "pasportni": "pasportini",
    "xakda": "haqida",
    "haqda": "haqida",
    "kerek": "kerak",
    "kereg": "kerak",
    "mumkun": "mumkin",
    "mumkunmi": "mumkinmi",
    "qonuni": "qonuniy",
    "qonunimi": "qonuniymi",
    "uje": "allaqachon",
    "qamalamanmi": "qamalamanmi jinoiy javobgarlikka tortilamanmi qamoq jazosi bormi",
    "qamaladimi": "qamaladimi jinoiy javobgarlik va jazo bormi",
    "jinsiy": "jinsiy",
    "rozilik": "rozilik",
    "hohlagan": "xohlagan",
    "hoxlagan": "xohlagan",
    "xoxlagan": "xohlagan",
    "hohlasa": "xohlasa",
    "hoxlasa": "xohlasa",
    "etiqot": "e'tiqod",
    "etiqod": "e'tiqod",
    "e'tiqot": "e'tiqod",
    "hatta": "hatto",
    "xatto": "hatto",
    "satanz": "satanizm",
    "satanzga": "satanizmga",
    "satanga": "satanizmga",
    "tuxmat": "tuhmat",
    "xaqorat": "haqorat",
    "haqorat": "haqorat",
    "talim": "ta'lim",
    "pensiya": "pensiya",
    "pensia": "pensiya",
    "soliq": "soliq",
    "solig": "soliq",
    "uyjoy": "uy-joy",
    "ruhsat": "ruxsat",
    "ruhsa": "ruxsat",
    "rabotodatel": "ish beruvchi",
    "rabotodatelga": "ish beruvchiga",
    "shtraf": "jarima",
    "zaderjanniy": "ushlab turilgan",
    "zaderjannogo": "ushlab turilgan",
    "areste": "hibsga olish",
    "arest": "hibsga olish",
    "grajdanin": "fuqaro",
    "prava": "huquqlar",
    "konstitutsii": "konstitutsiya",
    "uzbekistana": "o'zbekiston",
    "zarplata": "ish haqi",
    "politsiya": "militsiya",
}

_LEGAL_IDIOM_EXPANSIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(vijdon|dinga|\bdin\b|e'tiqod|satanizm|ibodat|sekta|oqim|missioner|ekstrem|diniy)", re.I),
        "vijdon erkinligi xohlagan dinga e'tiqod qilish 35-modda huquq va erkinliklarni cheklash ijtimoiy axloq jamoat tartibi 21-modda maxfiy jamiyat adovat 71-modda diniy tashkilot 75-modda g'ayriqonuniy diniy tashkilot sekta 216-modda 4-modda",
    ),
    (
        re.compile(r"(so'z\s+erkinligi|fikr\s+bildirish|tuhmat|haqorat|yolg'on\s+axborot|senzura|bloger)", re.I),
        "fikr va so'z erkinligi 33-modda ommaviy axborot vositalari 81-modda 82-modda boshqa shaxslarning sha'ni va qadr-qimmati cheklash 21-modda 26-modda",
    ),
    (
        re.compile(r"(miting|namoyish|yig'ilish|piketing|norozilik)", re.I),
        "tinch yig'ilishlar miting namoyish 38-modda jamoat xavfsizligi va jamoat tartibi cheklash 21-modda 71-modda",
    ),
    (
        re.compile(r"(qo'lga\s+ol|ushlab\s+tur|ushlash|olib\s+ket|hibs)", re.I),
        "shaxsiy daxlsizlik ushlab turish 48 soat ushlash sababi advokat gumon qilinuvchi",
    ),
    (
        re.compile(r"(o'g'irla|o'g'ri|birovning\s+mulk|soxta\s+sot|aldab\s+sot|insofli\s+egallovchi)", re.I),
        "aybsizlik prezumpsiyasi o'z aybsizligini isbotlashga majbur emas jinoiy yo'l bilan topilgan mulkni bila turib olish insofli egallovchi zararni undirish",
    ),
    (
        re.compile(r"(bo'ynimga\s+qo'y|majburlab\s+iqror|o'ziga\s+qarshi|guvohlik\s+ber|tan\s+olish|qiynoq)", re.I),
        "aybsizlik prezumpsiyasi o'ziga va yaqin qarindoshlariga qarshi ko'rsatma bermaslik qiynoq taqiqi iqrorlik yagona dalil",
    ),
    (
        re.compile(r"(uy.*buz|snos|ko'chir|uydan\s+chiqar|mulkni\s+tortib)", re.I),
        "uy-joy daxlsizligi sud qarorisiz mahrum etmaslik oldindan va teng qiymatda kompensatsiya",
    ),
    (
        re.compile(r"(ishdan\s+hayda|oylik\s+berma|majbur.*ish|pasport.*olib|homilador)", re.I),
        "mehnat huquqi majburiy mehnat taqiqi ish haqi homiladorlik sababli ishdan bo'shatish taqiqi",
    ),
    (
        re.compile(r"(telefon|sms|yozishma|telegram|chat|akkaunt|parol|so'zlashuv).*(tekshir|och|tintuv|ko'r|sir|parol|buz|tingla|eshit)", re.I),
        "shaxsiy hayot yozishmalar telefon orqali so'zlashuv siri sud qarori tintuv",
    ),
    (
        re.compile(r"(shartnoma|pulni\s+qaytar|firibgar|aldab|kartadan\s+yech|kredit|bank)", re.I),
        "xususiy mulk himoyasi insofli sotib oluvchi zararni qoplash sud orqali himoyalanish bank siri",
    ),
    (
        re.compile(r"(jinsiy\s+aloqa|nomus|nikoh\s+yosh|(?:14|15|16|17)\s+yoshli.*(?:qiz|bola|aloqa|nikoh|uylan|teg))", re.I),
        "o'n olti yoshga to'lmagan shaxs bilan jinsiy aloqa qilish 128-modda o'n olti yoshdan o'n sakkiz yoshgacha moddiy qimmatliklar berish 128¹-modda nomusga tegish 118-modda nikoh yoshi 18 yosh Oila kodeksi 15-modda bolaning huquqlari 78-modda",
    ),
)


def normalize_query_uz(text: str) -> str:
    """Normalize Cyrillic/apostrophes and repair common informal/typo Uzbek tokens for retrieval."""
    norm = normalize_uz(text)
    if not norm:
        return ""
    repaired_tokens: list[str] = []
    for tok in re.split(r"(\s+|[,.;:!?()]+)", norm):
        low = tok.lower()
        if low in _COLLOQUIAL_WORD_MAP:
            rep = _COLLOQUIAL_WORD_MAP[low]
            if tok[:1].isupper() and tok.isalpha():
                rep = rep.capitalize()
            repaired_tokens.append(rep)
        else:
            repaired_tokens.append(tok)
    repaired = "".join(repaired_tokens)
    repaired = re.sub(r"\s+([,.;:!?])", r"\1", repaired)
    return re.sub(r"\s+", " ", repaired).strip()


def expand_legal_idioms_uz(repaired_query: str) -> list[str]:
    """Return supplementary formal legal phrases triggered by everyday situational expressions."""
    expansions: list[str] = []
    for pat, phrase in _LEGAL_IDIOM_EXPANSIONS:
        if pat.search(repaired_query):
            expansions.append(phrase)
    return expansions
