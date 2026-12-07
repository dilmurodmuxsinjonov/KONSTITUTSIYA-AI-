"""
Build SFT v2 dataset for Qwen/Qwen3.5-2B with:
- Expanded multi-Code coverage (all 8 Codes + 20 active organic/constitutional laws)
- Deep logical, numerical-boundary, counterfactual, and multi-issue compound reasoning
- Official 100-question book commentary & 2026 O'RQ-1158 updates + 1992/missing-article traps
- Realistic RAG distractors inside KONSTITUTSIYA KONTEKSTI so model learns retrieval filtering
- Strict group-based 3-way split (train / val / ood_test) & zero-leakage check vs etalon_benchmark_40.json
- TRL conversational prompt+completion format matching runtime prompts.py & completion_only_loss=True
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import random
import re
import sqlite3
import sys
from collections import Counter
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.agent.prompts import SYSTEM_PROMPT  # noqa: E402
from app.core.text_uz import UZ_STOPWORDS, cyrillic_to_latin, normalize_query_uz, normalize_uz  # noqa: E402

DB_PATH = ROOT / "data" / "db" / "konstitutsiya_2026.db"
LIB_DIR = ROOT / "data" / "legal_library"
BOOK_PATH = ROOT / "data" / "books" / "constitution_book_edition.txt"
FACTS_PATH = ROOT / "data" / "enriched" / "constitutional_facts_matrix.json"
CONCEPTS_PATH = ROOT / "data" / "enriched" / "situational_concepts_uz.json"
ETALON_PATH = ROOT / "data" / "enriched" / "etalon_benchmark_40.json"
OUT_DIR = ROOT / "data" / "training"

RNG = random.Random(20260725)

INST_FACTUAL = (
    "(Ko‘rsatma: Savol matnini qayta yozma va moddani to‘liq ko‘chirma! "
    "Avval <tahlil> ichida 1–2 qisqa gap bilan mos moddani tekshir, "
    "so‘ng <javob> ichida 2–3 aniq gap va oxirida 'Huquqiy asos: <raqam>-modda' ni yoz.)"
)
INST_SITUATIONAL = (
    "(Ko‘rsatma: Vaziyatli savol! "
    "Avval <tahlil> ichida 1–2 qisqa gap bilan shaxs yoshi, muddati yoki huquqiy shartini KONTEKST va YORDAMCHI KODEKS bilan solishtir. "
    "So‘ng <javob> ichida modda matnini ko‘chirmasdan 3–4 aniq, ravon gapda amaliy xulosa ber va oxirida tegishli Konstitutsiya va Kodeks moddalarini 'Huquqiy asos: ...' ko‘rinishida ko‘rsat.)"
)
INST_COMPOUND = (
    "(Ko‘rsatma: Savolda bir nechta huquqiy masala bor! "
    "Avval <tahlil> ichida 1–2 qisqa gap bilan har bir masalaga mos moddani aniqla. "
    "So‘ng <javob> ichida moddalar matnini so‘zma-so‘z ko‘chirmasdan, har bir masalaga 1–2 tushunarli gap bilan aniq javob ber va oxirida barcha tegishli Konstitutsiya va Kodeks moddalarini 'Huquqiy asos: ...' ko‘rinishida yoz.)"
)

# Short, authoritative Uzbek titles + Constitutional anchor articles for every Code/Law
# Balanced caps keep rich 8-Code + 18-Law coverage (~275 rows) without drowning Constitutional & Logical depth
LAW_META: dict[str, dict[str, Any]] = {
    "jinoyat_kodeksi": {"label": "Jinoyat kodeksi", "anchors": [25, 26, 28, 59], "cap": 18},
    "jinoyat_protsessual_kodeksi": {"label": "Jinoyat-protsessual kodeksi", "anchors": [27, 28, 29, 31, 55], "cap": 20},
    "fuqarolik_kodeksi_1_qism": {"label": "Fuqarolik kodeksi", "anchors": [41, 65, 66, 68], "cap": 16},
    "fuqarolik_kodeksi_2_qism": {"label": "Fuqarolik kodeksi", "anchors": [41, 55, 65], "cap": 14},
    "mamuriy_javobgarlik_kodeksi": {"label": "Ma'muriy javobgarlik to'g'risidagi kodeks", "anchors": [20, 27, 55, 59], "cap": 18},
    "mehnat_kodeksi_2022": {"label": "Mehnat kodeksi", "anchors": [42, 43, 44, 45], "cap": 20},
    "oila_kodeksi": {"label": "Oila kodeksi", "anchors": [76, 77, 78, 80], "cap": 18},
    "saylov_kodeksi": {"label": "Saylov kodeksi", "anchors": [128, 129, 92], "cap": 16},
    "istemolchilar_huquqlari_qonun": {"label": "Iste'molchilarning huquqlarini himoya qilish to'g'risidagi Qonun", "anchors": [65, 55], "cap": 10},
    "murojaatlar_togrisida_qonun": {"label": "Jismoniy va yuridik shaxslarning murojaatlari to'g'risidagi Qonun", "anchors": [40, 55], "cap": 10},
    "shaxsga_doir_malumotlar_qonun": {"label": "Shaxsga doir ma'lumotlar to'g'risidagi Qonun", "anchors": [31, 33], "cap": 10},
    "advokatura_togrisida_qonun": {"label": "Advokatura to'g'risidagi Qonun", "anchors": [29, 141, 142], "cap": 9},
    "ichki_ishlar_organlari_qonun": {"label": "Ichki ishlar organlari to'g'risidagi Qonun", "anchors": [27, 31, 55], "cap": 9},
    "ombudsman_togrisida_qonun": {"label": "Oliy Majlisning Inson huquqlari bo'yicha vakili (ombudsman) to'g'risidagi Qonun", "anchors": [56, 98, 93], "cap": 9},
    "fuqarolik_togrisida_qonun": {"label": "O'zbekiston Respublikasining fuqaroligi to'g'risidagi Qonun", "anchors": [22, 23, 109], "cap": 9},
    "vijdon_erkinligi_qonun": {"label": "Vijdon erkinligi va diniy tashkilotlar to'g'risidagi Qonun", "anchors": [35, 1, 75], "cap": 8},
    "orq_1158_maxsus_huquqiy_rejim_2026": {"label": "O'RQ-1158 Konstitutsiyaviy Qonun (Toshkent xalqaro moliya markazi)", "anchors": [15, 109, 131, 134, 151], "cap": 12},
    "orq_982_vazirlar_mahkamasi_2024": {"label": "O'RQ-982 Vazirlar Mahkamasi to'g'risidagi Konstitutsiyaviy Qonun", "anchors": [114, 115, 118, 119], "cap": 8},
    "orq_687_konstitutsiyaviy_sud": {"label": "O'RQ-687 Konstitutsiyaviy sud to'g'risidagi Konstitutsiyaviy Qonun", "anchors": [132, 133, 15], "cap": 10},
    "orq_737_favqulodda_holat": {"label": "O'RQ-737 Favqulodda holat to'g'risidagi Konstitutsiyaviy Qonun", "anchors": [93, 109, 131], "cap": 8},
    "sudlar_togrisida_qonun": {"label": "Sudlar to'g'risidagi Qonun", "anchors": [130, 134, 136, 138], "cap": 8},
    "prokuratura_togrisida_qonun": {"label": "Prokuratura to'g'risidagi Qonun", "anchors": [143, 144, 145], "cap": 7},
    "referendum_togrisida_qonun": {"label": "Referendum to'g'risidagi Qonun", "anchors": [9, 154, 128], "cap": 7},
    "mahalla_ozini_ozi_boshqarish_qonun": {"label": "Fuqarolarning o'zini o'zi boshqarish organlari to'g'risidagi Qonun", "anchors": [127, 74], "cap": 6},
    "jamoatchilik_nazorati_qonun": {"label": "Jamoatchilik nazorati to'g'risidagi Qonun", "anchors": [36, 69, 49], "cap": 6},
    "markaziy_bank_togrisida_qonun": {"label": "Markaziy bank to'g'risidagi Qonun", "anchors": [150, 151, 95], "cap": 8},
}


def latin_to_cyrillic_uz(text: str) -> str:
    """Convert standard Latin Uzbek text to clean Uzbek Cyrillic for cross-script query robustness."""
    s = text.replace("ʻ", "'").replace("ʼ", "'").replace("‘", "'").replace("’", "'")
    multi = [
        ("O'", "Ў"), ("o'", "ў"),
        ("G'", "Ғ"), ("g'", "ғ"),
        ("Sh", "Ш"), ("SH", "Ш"), ("sh", "ш"),
        ("Ch", "Ч"), ("CH", "Ч"), ("ch", "ч"),
        ("Yo", "Ё"), ("YO", "Ё"), ("yo", "ё"),
        ("Yu", "Ю"), ("YU", "Ю"), ("yu", "ю"),
        ("Ya", "Я"), ("YA", "Я"), ("ya", "я"),
        ("Ye", "Е"), ("YE", "Е"), ("ye", "е"),
        ("Ts", "Ц"), ("ts", "ц"),
    ]
    for src, dst in multi:
        s = s.replace(src, dst)
    single = {
        "A": "А", "a": "а", "B": "Б", "b": "б", "D": "Д", "d": "д", "E": "Э", "e": "е",
        "F": "Ф", "f": "ф", "G": "Г", "g": "г", "H": "Ҳ", "h": "ҳ", "I": "И", "i": "и",
        "J": "Ж", "j": "ж", "K": "К", "k": "к", "L": "Л", "l": "л", "M": "М", "m": "м",
        "N": "Н", "n": "н", "O": "О", "o": "о", "P": "П", "p": "п", "Q": "Қ", "q": "қ",
        "R": "Р", "r": "р", "S": "С", "s": "с", "T": "Т", "t": "т", "U": "У", "u": "у",
        "V": "В", "v": "в", "X": "Х", "x": "х", "Y": "Й", "y": "й", "Z": "З", "z": "з",
    }
    return "".join(single.get(ch, ch) for ch in s)


def latin_clean(text: str) -> str:
    s = cyrillic_to_latin(text or "")
    s = s.replace("ʻ", "‘").replace("ʼ", "’")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def load_articles(conn: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    rows = conn.execute(
        "SELECT article_number, section_number, chapter_number, section_title, chapter_title, "
        "full_text, amendments_json, commentaries_json FROM articles ORDER BY article_number"
    ).fetchall()
    out: dict[int, dict[str, Any]] = {}
    for r in rows:
        out[int(r[0])] = {
            "article_number": int(r[0]),
            "section_number": int(r[1] or 0),
            "chapter_number": int(r[2] or 0),
            "section_title": r[3],
            "chapter_title": r[4],
            "full_text": r[5],
            "amendments": json.loads(r[6] or "[]"),
            "commentaries": json.loads(r[7] or "[]"),
        }
    return out


def format_article_block(art: dict[str, Any], cap: int = 850) -> str:
    body = art["full_text"]
    if len(body) > cap:
        body = body[:cap].rsplit(" ", 1)[0] + "..."
    amend_tag = f"\n[2026 O‘RQ-1158 O‘ZGARTISH]: {art['amendments'][0]}" if art["amendments"] else ""
    return f"[{art['section_title']} | {art['chapter_title']} | {art['article_number']}-modda]\n{body}{amend_tag}"


def build_rag_prompt(
    question: str,
    articles_dict: dict[int, dict[str, Any]],
    gold_arts: list[int],
    instruction: str,
    *,
    code_notes: list[str] | None = None,
    structural_summary: str = "",
    add_distractors: bool = True,
    distractor_first_prob: float = 0.25,
    forced_distractors: list[int] | None = None,
    out_distractors: list[int] | None = None,
) -> str:
    ctx_parts: list[str] = ["KONSTITUTSIYA KONTEKSTI (2026-yil amaldagi rasmiy tahrir):"]
    if structural_summary:
        ctx_parts.append(structural_summary[:900])

    # Assemble candidate articles: gold + 1 realistic distractor (keeps 2-3 crisp blocks within fast GPU memory budget)
    selected_nums: list[int] = [n for n in gold_arts if n in articles_dict][:3]
    target_total = 2 if len(selected_nums) == 1 else min(3, len(selected_nums))
    distractors: list[int] = []
    if forced_distractors:
        distractors = [d for d in forced_distractors if d in articles_dict and d not in selected_nums][:1]
    elif add_distractors and len(selected_nums) < target_total + 1 and len(selected_nums) < 3:
        pool = [n for n in range(1, 156) if n not in selected_nums]
        distractors = RNG.sample(pool, 1)
    if out_distractors is not None:
        out_distractors.extend(distractors)

    if distractors and RNG.random() < distractor_first_prob and selected_nums:
        ordered = [distractors[0]] + selected_nums
    else:
        ordered = selected_nums + distractors

    for idx, n in enumerate(ordered[:3]):
        cap = 380 if idx == 0 else (280 if idx == 1 else 220)
        ctx_parts.append(format_article_block(articles_dict[n], cap=cap))

    if code_notes:
        notes_block = "YORDAMCHI KODEKS VA QONUN NORMALARI:\n" + "\n".join(code_notes[:2])
        ctx_parts.append(notes_block[:400])

    ctx_parts.append(f"\nSAVOL: {question.strip()}\n{instruction}")
    return "\n\n".join(ctx_parts)


def make_example(
    ex_id: str,
    group_id: str,
    category: str,
    user_prompt: str,
    tahlil: str,
    javob: str,
    question_raw: str,
) -> dict[str, Any]:
    return {
        "id": ex_id,
        "group_id": group_id,
        "category": category,
        "question_raw": question_raw,
        "prompt": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "completion": [
            {"role": "assistant", "content": f"<tahlil>\n{tahlil.strip()}\n</tahlil>\n<javob>\n{javob.strip()}\n</javob>"}
        ],
    }


_DANGLING_RE = re.compile(
    r"\b(?:ning|dagi|uchun|bilan|va|hamda|yoki|yoxud|bo‘lgan|bo'lgan|etib|qilib)\.\s*$",
    flags=re.I,
)


def first_sentences(text: str, max_chars: int = 440, skip_prefix: bool = True) -> str:
    """Return 1-2 grammatically COMPLETE sentences cleanly; never chop mid-sentence."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    sents = re.split(r"(?<=[.!?])\s+", cleaned)
    picked: list[str] = []
    total = 0
    for idx, s in enumerate(sents):
        if skip_prefix and idx == 0 and len(sents) > 1 and (
            "ushbu kodeks" in s.lower() or "ushbu qonun" in s.lower()
        ) and len(s) < 105:
            continue
        if len(s) < 22:
            continue
        if len(s) > max_chars:
            if picked:
                break
            # Take list-intro sentence BEFORE ':' cleanly (e.g. "... vakolatlarga ega.") instead of slicing mid-item
            if ":" in s and 45 <= s.index(":") <= max_chars - 10:
                intro = s[: s.index(":")].strip().rstrip(",;")
                if intro and not _DANGLING_RE.search(intro + "."):
                    return intro + "."
            return ""
        if total + len(s) > max_chars and picked:
            break
        picked.append(s)
        total += len(s) + 1
        if len(picked) >= 2:
            break
    out = " ".join(picked).strip()
    if out and out[-1] not in ".!?":
        out += "."
    if out and _DANGLING_RE.search(out):
        return ""
    return out


def summarize_article_nonverbatim(art_num: int, full_text: str) -> str:
    """Create a concise, grammatically complete summary of an article without mid-sentence chopping."""
    core = first_sentences(full_text, max_chars=460, skip_prefix=False)
    if not core:
        # Fallback cleanly across longer articles (e.g. 95, 109, 115) using bullet intro or clean sentences
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", full_text).strip()) if 25 <= len(s.strip()) <= 520]
        core = sents[0] if sents else "mazkur sohadagi asosiy vakolat va kafolatlarni mustahkamlaydi."
        if ":" in core and core.index(":") > 40:
            core = core[: core.index(":")].strip().rstrip(",;") + "."
    prefixes = [
        f"Konstitutsiyaviy normaga muvofiq ({art_num}-modda),",
        f"Amaldagi tahrir talabiga ko‘ra ({art_num}-modda),",
        f"Mazkur qoidaga binoan,",
    ]
    lead = prefixes[art_num % len(prefixes)]
    first_char = core[0].lower() if core and not core[:4].isupper() else core[0]
    return f"{lead} {first_char}{core[1:]}"


def gen_constitution_core(articles: dict[int, dict[str, Any]], conn: sqlite3.Connection) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    # 1. All 155 articles + Preamble (0) — 1 clean analytical example + 1 varied phrasing/commentary for key articles
    q_templates = [
        "O‘zbekiston Konstitutsiyasining {n}-moddasida qanday asosiy huquqiy qoida belgilangan va uning mazmuni nima?",
        "{n}-modda mazmunini amaliy jihatdan qisqacha tushuntirib bering.",
        "Konstitutsiya ({chap}) bo‘yicha {n}-moddada qaysi kafolat yoki vakolat mustahkamlangan?",
    ]
    for n, art in articles.items():
        if n == 0:
            q = "Konstitutsiya Muqaddimasining asosiy g‘oyalari va davlatchilik maqsadi nimadan iborat?"
            p = build_rag_prompt(q, articles, [1, 2], INST_FACTUAL, structural_summary="[MUQADDIMA]: " + art["full_text"][:550])
            items.append(make_example(
                "const_preamble_0",
                "const:preamble",
                "konstitutsiya_muqaddima",
                p,
                "Muqaddima insonparvar demokratik davlat barpo etish, xalqaro huquq va uch ming yildan ziyod davlatchilik tajribasiga tayanish prinsiplarini belgilaydi.",
                "Muqaddimada inson hayoti, sha’ni va qadr-qimmati oliy qadriyat sifatida e’tirof etilib, ochiq va adolatli jamiyat qurish, tabiiy boyliklar va ekologiyani asrash hamda qo‘shni davlatlar bilan tinch hamkorlik maqsad qilingan.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasi Muqaddimasi.",
                q,
            ))
            continue

        gid = f"const:art_{n}"
        q = q_templates[n % len(q_templates)].format(n=n, chap=art["chapter_title"])
        summary = summarize_article_nonverbatim(n, art["full_text"])
        amend_note = ""
        if art["amendments"]:
            amend_note = f" 2026-yil 13-iyuldagi O‘RQ-1158-sonli Konstitutsiyaviy Qonun bilan {n}-moddaga maxsus huquqiy rejim yoki institutsional aniqlik kiritilgan."
        dist_list: list[int] = []
        prompt = build_rag_prompt(q, articles, [n], INST_FACTUAL, distractor_first_prob=0.45, out_distractors=dist_list)
        if dist_list:
            tahlil = (
                f"Kontekstda {n}-modda va chalg‘ituvchi {dist_list[0]}-modda keltirilgan; "
                f"{dist_list[0]}-modda bu masalaga oid emas, savolga aynan {n}-modda ({art['chapter_title']}) javob beradi."
            )
        else:
            tahlil = f"Kontekstda berilgan {n}-modda ({art['chapter_title']}) ushbu masalani bevosita tartibga soladi."
        javob = f"{summary}{amend_note}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {n}-moddasi."
        items.append(make_example(f"const_art_{n}", gid, "konstitutsiya_modda", prompt, tahlil, javob, q))

        # Add clean Cyrillic cross-script paraphrase (with distinct phrasing) for every 7th article inside SAME group_id
        if n % 7 == 0:
            q_cyr = latin_to_cyrillic_uz(f"Amaldagi qonunchilik nuqtai nazaridan, {n}-modda mazmuni va maqsadi nimada?")
            d_cyr: list[int] = []
            p_cyr = build_rag_prompt(q_cyr, articles, [n], INST_FACTUAL, distractor_first_prob=0.45, out_distractors=d_cyr)
            t_cyr = (
                f"Kirillcha savol mazmuni bo‘yicha {n}-modda mos keladi"
                + (f"; {d_cyr[0]}-modda esa chalg‘ituvchi kontekst sifatida chiqarib tashlandi." if d_cyr else ".")
            )
            items.append(make_example(f"const_art_{n}_cyr", gid, "konstitutsiya_modda_kirill", p_cyr, t_cyr, javob, q_cyr))

        # Commentary / cross-ref expansion where available
        comms = art.get("commentaries") or []
        if comms:
            comm_texts = [
                (c.get("text", "") if isinstance(c, dict) else str(c)).strip()
                for c in comms[:2]
            ]
            c_txt = re.sub(r"\s+", " ", " ".join(t for t in comm_texts if t)).strip()
            if len(c_txt) >= 35:
                q2 = f"Konstitutsiyaning {n}-moddasi boshqa qaysi qonun hujjatlari yoki normalar bilan uzviy bog‘langan?"
                t2 = f"{n}-modda yuzasidan LexUZ sharhi mazkur konstitutsiyaviy normaning tarmoq qonunlari bilan bog‘liqligini ko‘rsatadi."
                j2 = f"{n}-moddadagi konstitutsiyaviy qoida tarmoq qonunlari orqali amalga oshiriladi. Xususan, rasmiy sharhda ta’kidlanishicha: {first_sentences(c_txt, 220)}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {n}-moddasi."
                p2 = build_rag_prompt(q2, articles, [n], INST_FACTUAL, code_notes=[f"LexUZ sharhi ({n}-modda): {c_txt[:240]}"])
                items.append(make_example(f"const_comm_{n}", gid, "konstitutsiya_sharh", p2, t2, j2, q2))

    # 2. Structural queries (6 bo'lim, 27 bob)
    secs = conn.execute("SELECT section_number, full_header, chapter_count, start_article, end_article, article_count FROM sections ORDER BY section_number").fetchall()
    for sec in secs:
        sn, hdr, ch_cnt, sa, ea, ac = sec
        q = f"Konstitutsiyaning {sn}-bo‘limi nima haqida va u nechta bob hamda qaysi moddalarni qamrab oladi?"
        struct = f"[SO'RALGAN BO'LIM ANIQ MA'LUMOTI]\n{hdr} | Boblar soni: {ch_cnt} | Moddalar: {sa}–{ea}-moddalar (jami {ac} ta modda)."
        p = build_rag_prompt(q, articles, [sa], INST_FACTUAL, structural_summary=struct)
        items.append(make_example(
            f"struct_sec_{sn}",
            f"struct:sec_{sn}",
            "tuzilish",
            p,
            f"Tuzilish ma’lumotiga ko‘ra, {sn}-bo‘lim {sa}–{ea}-moddalar oralig‘ini va {ch_cnt} ta bobni o‘z ichiga oladi.",
            f"Konstitutsiyaning {sn}-bo‘limi («{hdr}») {ch_cnt} ta bobdan va jami {ac} ta moddadan ({sa}–{ea}-moddalar) tashkil topgan.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {sa}–{ea}-moddalari.",
            q,
        ))

    chaps = conn.execute("SELECT chapter_number, roman_title, title, start_article, end_article, article_count FROM chapters ORDER BY chapter_number").fetchall()
    for ch in chaps:
        cn, rom, ttl, sa, ea, ac = ch
        q = f"Konstitutsiyaning {rom} bobi («{ttl}») qaysi moddalarni o‘z ichiga oladi?"
        struct = f"[SO'RALGAN BOB ANIQ MA'LUMOTI]\n{rom} bob. {ttl} | Moddalar: {sa}–{ea}-moddalar (jami {ac} ta modda)."
        p = build_rag_prompt(q, articles, [sa], INST_FACTUAL, structural_summary=struct)
        items.append(make_example(
            f"struct_chap_{cn}",
            f"struct:chap_{cn}",
            "tuzilish",
            p,
            f"{rom} bob ({ttl}) jami {ac} ta moddani — {sa}-moddadan {ea}-moddagacha bo‘lgan normalarni qamrab oladi.",
            f"Konstitutsiyaning {rom} bobi («{ttl}») {sa}–{ea}-moddalarni (jami {ac} ta moddani) birlashtiradi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {sa}–{ea}-moddalari.",
            q,
        ))

    return items


def gen_book_commentary(articles: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    if not BOOK_PATH.exists():
        return []
    raw = BOOK_PATH.read_text(encoding="utf-8")
    raw = re.sub(r"\s*---\s*PAGE\s*---\s*\n+\d+\s*\n", "\n", raw)
    # Join PDF line-break hyphenated words cleanly before flattening
    raw = re.sub(r"(?<=[A-Za-zА-Яа-яЎўҚқҒғҲҳ])-\s*\n\s*(?=[a-zа-яўқғҳ])", "", raw)
    idx = raw.find("САВОЛ ВА ЖАВОБЛАР")
    if idx < 0:
        return []
    body = raw[idx:]
    blocks = re.split(r"(?m)^(?=\d{1,3}\s*-\s*савол\s*:)", body)
    items: list[dict[str, Any]] = []
    for b in blocks:
        m = re.match(r"^(\d{1,3})\s*-\s*савол\s*:\s*(.*?)\n\s*Жавоб\s*:\s*(.*)", b, flags=re.S)
        if not m:
            continue
        qnum = int(m.group(1))
        q_lat = latin_clean(m.group(2))
        a_lat = latin_clean(m.group(3))
        # Filter OCR word-split glitches like "fo iz i" or "at r of"
        if len(re.findall(r"\b[a-z]{1,2}\s+[a-z]{1,2}\s+[a-z]{1,2}\b", a_lat.lower())) >= 2:
            # Keep only first clean paragraphs/sentences free of broken spacing
            sents = [s for s in re.split(r"(?<=[.!?])\s+", a_lat) if not re.search(r"\b[a-z]\s+[a-z]\b", s.lower())]
            if not sents:
                continue
            a_lat = " ".join(sents)
        # Normalize 2023 draft wording into active 2026 constitutional wording
        for src, dst in [
            ("Konstitutsiya loyihasida", "amaldagi Konstitutsiyada"),
            ("Konstitutsiyamiz loyihasida", "amaldagi Konstitutsiyada"),
            ("Konstitutsiyamiz loyihasining", "amaldagi Konstitutsiyaning"),
            ("Konstitutsiya loyihasining", "amaldagi Konstitutsiyaning"),
            ("belgilanmoqda", "belgilangan"),
            ("mustahkamlanmoqda", "mustahkamlangan"),
            ("kiritilmoqda", "kiritilgan"),
            ("kafolatlanmoqda", "kafolatlangan"),
        ]:
            q_lat = re.sub(re.escape(src), dst, q_lat, flags=re.I)
            a_lat = re.sub(re.escape(src), dst, a_lat, flags=re.I)

        art_hits = [int(x) for x in re.findall(r"\b(\d{1,3})\s*-\s*modda", a_lat) if 1 <= int(x) <= 155]
        if not art_hits:
            art_hits = [int(x) for x in re.findall(r"\b(\d{1,3})\s*-\s*modda", q_lat) if 1 <= int(x) <= 155]
        if not art_hits:
            art_hits = [1]
        gold = list(dict.fromkeys(art_hits))[:2]
        # Prefer substantive norm sentences over rhetorical introductory lines
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", a_lat) if 35 <= len(s.strip()) <= 360]
        norm_sents = [
            s for s in sents
            if any(k in s.lower() for k in ("modda", "kafolat", "huquq", "majbur", "taqiq", "mumkin emas", "belgilan", "sud", "erkin", "vazifa"))
        ]
        if norm_sents:
            ans_short = " ".join(norm_sents[:2])
        else:
            ans_short = first_sentences(a_lat, 400, skip_prefix=False)
        if len(ans_short) < 55:
            continue
        if ans_short[-1] not in ".!?":
            ans_short += "."
        tahlil = f"Rasmiy konseptual sharhga ko‘ra, mazkur prinsipial yangilik Konstitutsiyaning {gold[0]}-moddasi mazmun-mohiyatini ochib beradi."
        javob = f"{ans_short}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {', '.join(f'{x}-moddasi' for x in gold)}."
        prompt = build_rag_prompt(q_lat, articles, gold, INST_FACTUAL, code_notes=[f"Rasmiy sharh: {a_lat[:260]}"])
        items.append(make_example(f"book_qa_{qnum}", f"book:qa_{qnum}", "kitob_sharh", prompt, tahlil, javob, q_lat))
    return items


def gen_codes_and_laws(articles: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    q_styles = [
        "{label}ning {hdr_clean} bo‘yicha amaldagi tartib qanday va bu qaysi konstitutsiyaviy normaga tayanadi?",
        "Amaliyotda {label} ({mod}-modda) talabi qanday qo‘llaniladi hamda Konstitutsiya bilan qanday bog‘lanadi?",
        "{label} bo‘yicha {hdr_topic} masalasida qanday huquqiy qoida belgilangan?",
    ]
    for slug, meta in LAW_META.items():
        fpath = LIB_DIR / f"{slug}.json"
        if not fpath.exists():
            continue
        data = json.loads(fpath.read_text(encoding="utf-8"))
        clauses = data.get("clauses", [])
        usable = []
        for c in clauses:
            hdr = latin_clean(c.get("header", ""))
            paras = [latin_clean(p) for p in c.get("paragraphs", []) if len(p.strip()) >= 35]
            if not hdr or not paras:
                continue
            body = " ".join(paras)
            if len(body) < 110:
                continue
            m_mod = re.match(r"^(\d+(?:[¹²³⁴⁵⁶⁷⁸⁹]+|-\d+)?)\s*-\s*modda", hdr, flags=re.I)
            if not m_mod:
                continue
            usable.append((m_mod.group(1), hdr, body))

        # Sample evenly across the whole Code (General + Special parts), avoiding only tiny chapter stubs
        cap = int(meta["cap"])
        if len(usable) > cap:
            step = len(usable) / cap
            picked = [usable[int(i * step)] for i in range(cap)]
        else:
            picked = usable

        anchors = meta["anchors"]
        label = meta["label"]
        for idx, (mod_num, hdr, body) in enumerate(picked):
            anchor = anchors[idx % len(anchors)]
            hdr_topic = re.sub(r"^\d+[^\s]*\s*-\s*modda[.\s]*", "", hdr, flags=re.I).strip()
            if not hdr_topic:
                hdr_topic = hdr
            q = q_styles[idx % len(q_styles)].format(
                label=label, hdr_clean=hdr, mod=mod_num, hdr_topic=hdr_topic.lower()
            )
            distilled = first_sentences(body, max_chars=430, skip_prefix=True)
            if not distilled or len(distilled) < 50:
                continue
            code_note = f"[{label} | {hdr}]\n{body[:360]}"
            d_code: list[int] = []
            prompt = build_rag_prompt(
                q,
                articles,
                [anchor],
                INST_SITUATIONAL if idx % 3 == 0 else INST_FACTUAL,
                code_notes=[code_note],
                distractor_first_prob=0.40,
                out_distractors=d_code,
            )
            tahlil_styles = [
                f"{label} {mod_num}-moddasi amaliy tartibni, Konstitutsiyaning {anchor}-moddasi esa uning asosiy konstitutsiyaviy kafolatini belgilaydi"
                + (f" ({d_code[0]}-modda esa bu savolga tegishli emas)." if d_code else "."),
                f"Yordamchi qonunchilikdan {label}ning {mod_num}-moddasi hamda Konstitutsiyaning {anchor}-moddasi birgalikda qo‘llaniladi.",
                f"Huquqiy tahlil: {anchor}-modda umumiy tamoyilni mustahkamlaydi, {label} {mod_num}-moddasi esa aniq mexanizmni ko‘rsatadi.",
            ]
            tahlil = tahlil_styles[idx % len(tahlil_styles)]
            javob = (
                f"{hdr_topic} yuzasidan amaldagi norma aniq mezonlarni belgilaydi. "
                f"Xususan, {distilled[0].lower() + distilled[1:] if len(distilled) > 1 else distilled}\n\n"
                f"Huquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {anchor}-moddasi hamda {label}ning {mod_num}-moddasi."
            )
            items.append(
                make_example(
                    f"law_{slug}_{idx}",
                    f"law:{slug}:{mod_num}",
                    f"kodeks_qonun_{slug}",
                    prompt,
                    tahlil,
                    javob,
                    q,
                )
            )
    return items


# Hand-crafted multi-hop logical, numerical-boundary, compound & adversarial scenario templates
LOGICAL_SCENARIOS: list[dict[str, Any]] = [
    # --- Boundary / Math / Age / Term scenarios ---
    {
        "group": "logic:detention_over_48",
        "cat": "mantiqiy_chegara",
        "gold": [27, 29],
        "code": "JPK 226-modda: Ushlab turish muddati 48 soatdan oshmasligi shart.",
        "q": "Gumonlanuvchi tuman IIB binosida sud sanksiyasisiz 54 soatdan beri ushlab turilibdi va advokat chaqirishga ruxsat berilmayapti. Bu qonuniymi?",
        "t": "Hisob-kitob: 54 soat > 48 soat chegarasi; sud qarorisiz ushlab turish muddati buzilgan (27-modda) va advokat huquqi cheklangan (29-modda).",
        "j": "Yo‘q, mutlaqo noqonuniy. Shaxs sudning qarorisiz 48 soatdan ortiq ushlab turilishi mumkin emas, shuning uchun 54 soatlik ushlab turish konstitutsiyaviy huquqni buzadi va shaxs darhol ozod qilinishi kerak. Bundan tashqari, shaxs qo‘lga olingan paytdan boshlab malakali advokat yordamidan foydalanish huquqiga ega.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 27-moddasi 3–4-qismlari, 29-moddasi va JPKning 226-moddasi.",
    },
    {
        "group": "logic:detention_under_48_no_miranda",
        "cat": "mantiqiy_chegara",
        "gold": [27, 29],
        "code": "JPK 224-modda: Ushlash vaqtida tushunarli tilda huquq va asoslar e'lon qilinishi shart.",
        "q": "Fuqaro qo‘lga olinganiga endigina 12 soat bo‘lgan, lekin unga nima uchun ushlangani tushuntirilmagan va oilasiga ham xabar berishga qo‘yilmagan. Muddat 48 soatdan kam bo‘lsa ham buzilish bormi?",
        "t": "12 soat < 48 soat bo‘lsa-da, 27-modda 4-qism ushlash chog‘idayoq asoslarni va huquqlarni tushuntirishni majburiy qiladi; 29-modda esa himoyachi huquqini darhol beradi.",
        "j": "Ha, muddat 48 soatga yetmagan bo‘lsa ham konstitutsiyaviy kafolatlar buzilgan. Shaxsni ushlash chog‘idayoq unga tushunarli tilda huquqlari va ushlab turish asoslari tushuntirilishi shart, shuningdek u qo‘lga olingan paytdan e’tiboran advokat yordamidan foydalanishga haqli.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 27-moddasi 4-qismi va 29-moddasi, JPKning 224-moddasi.",
    },
    {
        "group": "logic:age_president_34",
        "cat": "mantiqiy_chegara",
        "gold": [106],
        "code": "Saylov kodeksi: Prezidentlikka nomzodga qo'yiladigan yosh va muqim yashash senzlari Konstitutsiya bilan belgilanadi.",
        "q": "O‘zbekiston fuqarosi 34 yoshda, oxirgi 12 yil davomida Toshkentda doimiy yashab kelmoqda va davlat tilini mukammal biladi. U Prezidentlikka nomzod bo‘la oladimi?",
        "t": "Tekshiruv: 12 yil >= 10 yil talabiga mos, biroq 34 yosh < 35 yosh minimal yosh chegarasi (106-modda 2-qism).",
        "j": "Yo‘q, hozircha nomzod bo‘la olmaydi. Garchi 10 yillik muqim yashash va davlat tilini bilish talablari bajarilgan bo‘lsa-da, O‘zbekiston Respublikasi Prezidenti lavozimiga 35 yoshdan kichik bo‘lmagan fuqaro saylanishi mumkin.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 106-moddasi 2-qismi.",
    },
    {
        "group": "logic:age_deputy_24",
        "cat": "mantiqiy_chegara",
        "gold": [92, 128],
        "code": "Saylov kodeksi 37-modda: Qonunchilik palatasi deputatligiga nomzodga qo'yiladigan talablar.",
        "q": "24 yoshli O‘zbekiston fuqarosi 6 yildan beri Samarqandda yashaydi. U saylovda ovoz berishi va Qonunchilik palatasiga deputatlikka nomzodini qo‘yishi mumkinmi?",
        "t": "Ikki bosqichli tekshiruv: ovoz berish 18 yoshdan (24 >= 18 -> ha, 128-modda); deputatlik 25 yoshdan (24 < 25 -> yo‘q, 92-modda).",
        "j": "U saylovda ovoz berishi mumkin, chunki faol saylov huquqi 18 yoshdan boshlanadi. Biroq u hozircha Qonunchilik palatasi deputatligiga saylana olmaydi, chunki deputatlikka 25 yoshga to‘lgan va kamida 5 yil muqim yashayotgan fuqarolar saylanadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 128-moddasi va 92-moddasi 4-qismi.",
    },
    {
        "group": "logic:innocent_buyer_stolen",
        "cat": "mantiqiy_jinoyat",
        "gold": [28, 29, 65],
        "code": "JK 171-modda: Jinoiy yo'l bilan topilgan mulkni oldindan bilmay sotib olish jinoiy javobgarlikka tortilmaydi; FK 229-modda: insofli egallovchi va sotuvchidan zarar undirish.",
        "q": "Fuqaro bozordan hujjatli deb o‘ylab noutbuk sotib oldi, ammo keyinchalik noutbuk o‘g‘irlangan bo‘lib chiqdi. Tergovchi uni ham o‘g‘rilikda ayblamoqchi. Uning huquqiy holati qanday?",
        "t": "Xaridor mulkning jinoiy yo‘l bilan topilganini oldindan bilmagan bo‘lsa, JK 171-moddaga ko‘ra jinoyat tarkibi yo‘q; 28-modda aybsizlik prezumpsiyasini himoya qiladi.",
        "j": "Agar xaridor buyumning o‘g‘irlanganini oldindan bilmagan bo‘lsa, u o‘g‘rilik yoki jinoiy mol-mulkni olishda aybdor hisoblanmaydi. Aybsizlik prezumpsiyasiga ko‘ra, uning aybsizligini isbotlashga majbur emas, aybini tergov organlari isbotlashi shart va shaxs o‘ziga qarshi ko‘rsatma bermaslik hamda advokat olish huquqiga ega. Noutbuk qonuniy egasiga qaytarilgan taqdirda ham, xaridor to‘lagan puli va zararini aldagan sotuvchidan fuqarolik sudi orqali undirishga haqli.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 28-, 29-, 55-, 65-moddalari hamda Jinoyat kodeksining 171-moddasi.",
    },
    {
        "group": "logic:relative_conviction_job",
        "cat": "mantiqiy_jinoyat",
        "gold": [28, 42],
        "code": "Mehnat kodeksi 4-modda va 119-modda: Ishga qabul qilishda qarindoshlarning sudlanganligiga ko'ra kamsitish taqiqlanadi.",
        "q": "Korxona kadrlar bo‘limi nomzodning amakisi ilgari sudlanganini bahona qilib, uni ishga olishdan bosh tortdi. Bu Konstitutsiyaga to‘g‘ri keladimi?",
        "t": "28-modda 6-qism shaxsning sudlanganligi va undan kelib chiqadigan oqibatlar qarindoshlari huquqlarini cheklashga asos bo‘lmasligini belgilaydi; 42-modda mehnat huquqini kafolatlaydi.",
        "j": "Yo‘q, bu mutlaqo noqonuniy. Konstitutsiyaga ko‘ra, shaxsning sudlanganligi va undan kelib chiqadigan huquqiy oqibatlar uning qarindoshlari huquqlarini cheklash uchun asos bo‘lishi mumkin emas. Shuningdek, har kim munosib mehnat qilish va kamsitishsiz ishga kirish huquqiga ega bo‘lib, rad javobi ustidan sudga shikoyat qilish mumkin.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 28-moddasi 6-qismi, 42-moddasi hamda Mehnat kodeksi.",
    },
    {
        "group": "logic:confession_only_conviction",
        "cat": "mantiqiy_jinoyat",
        "gold": [28, 26],
        "code": "JPK 112-modda: Ayblanuvchining iqrorligi boshqa dalillar majmui bilan tasdiqlanmasa, ayblov asosi bo'la olmaydi.",
        "q": "Gumonlanuvchi bosim ostida aybiga iqrorlik xati yozib bergan, lekin ishda boshqa hech qanday dalil yo‘q va u sudda iqroridan qaytdi. Sud faqat shu iqror bilan hukm chiqara oladimi?",
        "t": "28-modda 5-qism shaxsning o‘z aybini tan olishi boshqa dalillar bilan tasdiqlanmaguncha aybdorlikka yagona asos bo‘lmasligini belgilaydi.",
        "j": "Yo‘q, chiqara olmaydi. Shaxsning o‘z aybini tan olganligi unga qarshi yagona dalil bo‘lsa, u aybdor deb topilishi yoki jazoga tortilishi mumkin emas. Qolaversa, qiynoq yoki bosim ostida olingan ko‘rsatmalar haqiqiy emas va aybdorlikka oid barcha shubhalar gumon qilinuvchi foydasiga hal qilinadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 28-moddasi 3- va 5-qismlari hamda 26-moddasi.",
    },
    {
        "group": "logic:family_witness_refusal",
        "cat": "mantiqiy_jinoyat",
        "gold": [28],
        "code": "JPK 116-modda: Yaqin qarindoshlar guvohlik berishdan bosh tortish huquqiga ega.",
        "q": "Tergovchi fuqaroni o‘z tug‘ishgan akasiga qarshi guvohlik berishga majburlab, rad etsa javobgarlikka tortaman deb qo‘rqityapti. Tergovchining talabi qonuniymi?",
        "t": "28-modda 4-qism hech kim o‘ziga va yaqin qarindoshlariga qarshi guvohlik berishga majbur emasligini kafolatlaydi.",
        "j": "Yo‘q, tergovchining talabi qonuniy emas. Hech kim o‘ziga va yaqin qarindoshlariga qarshi guvohlik berishga majbur emas va bu huquqdan foydalanganlik uchun javobgarlikka tortish mumkin emas.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 28-moddasi 4-qismi.",
    },
    {
        "group": "logic:phone_search_no_warrant",
        "cat": "mantiqiy_shaxsiy",
        "gold": [31],
        "code": "JPK 158-169-moddalar: Shaxsiy yozishmalar va elektron qurilmalarni ko'zdan kechirish/tinglash faqat sud sanksiyasi asosida amalga oshiriladi.",
        "q": "Yo‘l-patrul xodimi hujjatlarni tekshirish bahonasida haydovchining smartfonini ochib, Telegram yozishmalari va galereyasini ko‘rmoqchi bo‘ldi. Bu qonuniymi?",
        "t": "31-modda shaxsiy hayot va yozishmalar daxlsizligini kafolatlaydi; telefon yozishmalari bilan tanishishga faqat sud qarori asosida ruxsat etiladi.",
        "j": "Yo‘q, bu qonunga zid. Telefon va elektron yozishmalar shaxsiy sir hisoblanib, ularni egasining roziligisiz va sud qarorisiz tekshirish taqiqlanadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 31-moddasi.",
    },
    {
        "group": "logic:pregnant_dismissal_passport",
        "cat": "mantiqiy_mehnat",
        "gold": [42, 43, 45],
        "code": "Mehnat kodeksi 408-modda: Homilador ayollarni ish beruvchi tashabbusi bilan ishdan bo'shatish taqiqlanadi; hujjatlarni ushlab qolish majburiy mehnat belgisi.",
        "q": "Xususiy firma direktori homilador xodimani ishdan bo‘shatishga qaror qildi va avvalgi oylik maoshini ham bermayapti. Direkturning harakatlari qonuniymi?",
        "t": "42-modda homiladorligi tufayli ishdan bo‘shatishni taqiqlaydi; haq to‘lanmaydigan mehnat va ish haqidan mahrum qilish 42 va 43-moddalarga zid.",
        "j": "Yo‘q, direktorning harakatlari ikki tomonlama noqonuniy. Homiladorligi yoki bolasi borligi sababli ayollarni ishga qabul qilishni rad etish va ishdan bo‘shatish qat’iyan taqiqlanadi. Shuningdek, bajarilgan ish uchun haq to‘lanmasligi mehnat huquqining buzilishi bo‘lib, xodima mehnat inspeksiyasi va sud orqali ishga tiklanish hamda maoshini undirish huquqiga ega.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 42-moddasi 3-qismi, 43-, 55-moddalari hamda Mehnat kodeksining 408-moddasi.",
    },
    {
        "group": "logic:minor_work_hours",
        "cat": "mantiqiy_mehnat",
        "gold": [44, 50],
        "code": "Mehnat kodeksi 411-417-moddalar: 18 yoshga to'lmaganlarni tungi va zararli ishlarga jalb qilish taqiqlanadi.",
        "q": "15 yoshli maktab o‘quvchisini tungi smenada omborxonada yuk tashishga majburlash va maktabga borishiga to‘sqinlik qilish mumkinmi?",
        "t": "44-modda majburiy mehnat hamda bolaning sog‘lig‘i va ta’lim olishiga xavf soladigan bolalar mehnatini taqiqlaydi; 50-modda ta’lim huquqini himoya qiladi.",
        "j": "Yo‘q, mutlaqo taqiqlanadi. Majburiy mehnat hamda bolalarning sog‘lig‘iga, xavfsizligiga, axloqiy va ta’limiy rivojlanishiga zarar yetkazadigan har qanday mehnat shakli man etiladi. 15 yoshli o‘quvchini tungi og‘ir ishga jalb qilish ham Konstitutsiya, ham Mehnat kodeksiga ziddir.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 44-, 50-moddalari va Mehnat kodeksi.",
    },
    {
        "group": "logic:eviction_without_compensation",
        "cat": "mantiqiy_mulk",
        "gold": [47, 41],
        "code": "FK va Uy-joy kodeksi: Buzilayotgan uy-joy uchun oldindan va teng qiymatda bozor bahosida kompensatsiya to'lanishi shart.",
        "q": "Tuman hokimligi yangi yo‘l qurish uchun fuqaroning kadastrli uyini sud qarorisiz buzib tashladi va kompensatsiyani 'keyinroq beramiz' dedi. Bu to‘g‘rimi?",
        "t": "47-modda 2–3-qismlari sud qarorisiz uy-joydan mahrum qilishni taqiqlaydi hamda buzilayotgan uy uchun oldindan va teng qiymatda kompensatsiya shart qiladi.",
        "j": "Yo‘q, bu qo‘pol qonunbuzarlik. Hech kim sudning qarorisiz va qonunga zid tarzda uy-joyidan mahrum etilishi mumkin emas. Uy-joyidan mahrum etilgan mulkdorga uy-joy qiymati va ko‘rilgan zararlarning o‘rni qonunda belgilangan tartibda oldindan hamda teng qiymatda qoplanishi shart.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 47-moddasi 2–3-qismlari va 41-moddasi.",
    },
    {
        "group": "logic:inclusive_school_disabled_child",
        "cat": "mantiqiy_talim",
        "gold": [50],
        "code": "Ta'lim to'g'risidagi Qonun: Alohida ta'lim ehtiyojiga ega bolalar uchun inklyuziv ta'lim tashkil etiladi.",
        "q": "Maktab direktori tayanch-harakat tizimida nogironligi bor bolani 'bizning oddiy maktabda sharoit yo‘q, maxsus internatga boring' deb qabul qilmadi. Bu qonuniymi?",
        "t": "50-modda 6-qismi ta’lim tashkilotlarida alohida ta’lim ehtiyojlariga ega bolalar uchun inklyuziv ta’lim va tarbiyani ta’minlashni majburiy qiladi.",
        "j": "Yo‘q, direktorning rad etishi noqonuniy. Konstitutsiyaga muvofiq, davlat barcha bolalar uchun umumiy o‘rta ta’limni bepul ta’minlaydi hamda alohida ta’lim ehtiyojlariga ega bo‘lgan bolalar uchun ta’lim tashkilotlarida inklyuziv ta’lim va tarbiya tashkil etilishini kafolatlaydi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 50-moddasi 2- va 6-qismlari.",
    },
    {
        "group": "logic:adult_child_parent_care",
        "cat": "mantiqiy_oila",
        "gold": [80, 76],
        "code": "Oila kodeksi 109-110-moddalari: Voyaga yetgan mehnatga layoqatli farzandlar muhtoj ota-onasiga g'amxo'rlik qilishga va aliment to'lashga majbur.",
        "q": "Yaxshi daromad topadigan 28 yoshli farzand keksa va mehnatga layoqatsiz otasiga yordam berishdan bosh tortyapti. Qonun bunga qanday qaraydi?",
        "t": "Konstitutsiyaning 80-moddasi voyaga yetgan mehnatga layoqatli farzandlarni o‘z ota-onalari haqida g‘amxo‘rlik qilishga majbur etadi.",
        "j": "Voyaga yetgan, mehnatga layoqatli farzandlar o‘z ota-onalari haqida g‘amxo‘rlik qilishga konstitutsiyaviy jihatdan majburdirlar. Ota-ona Oila kodeksiga muvofiq sud orqali aliment va ta’minot undirish huquqiga ega.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 80-moddasi hamda Oila kodeksining 109–110-moddalari.",
    },
    {
        "group": "logic:age_consent_16_18_compound",
        "cat": "mantiqiy_jinoyat_oila",
        "gold": [78, 76],
        "code": "JK 128-modda (16 yoshga to'lmagan), JK 128¹-modda (16-18 yosh moddiy manfaat), JK 118-modda (zo'rlik), Oila kodeksi 15-modda (nikoh yoshi 18 yosh).",
        "q": "17 yoshli shaxs bilan o‘zaro rozilik asosida, lekin pul yoki sovg‘a va’da qilib jinsiy aloqa qilish va 17 yoshda nikoh tuzishga qonun qanday qaraydi?",
        "t": "Tahlil: 17 yosh >= 16 bo‘lgani uchun oddiy rozilik JK 128 emas, lekin moddiy manfaat bilan bog‘liq bo‘lsa JK 128¹ javobgarlikka sabab bo‘ladi; nikoh yoshi esa Oila kodeksi 15-moddada 18 yosh.",
        "j": "O‘zbekistonda nikoh tuzish yoshi erkaklar va ayollar uchun 18 yosh etib belgilangan (istisno holatda hokim 1 yilgacha kamaytirishi mumkin). Jinsiy aloqa masalasida esa, agar 16 yoshga to‘lgan, ammo 18 yoshga yetmagan shaxs bilan moddiy qimmatliklar berish yoki mulkiy manfaatdor etish orqali jinsiy aloqa qilinsa, bu Jinoyat kodeksining 128¹-moddasi bo‘yicha jinoiy javobgarlikka olib keladi; zo‘rlik ishlatilsa JK 118-modda qo‘llanadi. Davlat 18 yoshgacha bo‘lgan bolalar huquqlarini alohida muhofaza qiladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 76-, 78-moddalari, Jinoyat kodeksining 128¹-moddasi hamda Oila kodeksining 15-moddasi.",
    },
    {
        "group": "logic:blogger_censorship",
        "cat": "mantiqiy_oav",
        "gold": [33, 81, 82],
        "code": "OAV to'g'risidagi Qonun: Senzura taqiqlangan; JK 139/140 tuhmat va haqorat chegarasi bilan fikr erkinligi ajratiladi.",
        "q": "Mahalliy hokimlik xodimi tuman yo‘llari holatini tanqid qilgan blogerni chaqirib, 'postni o‘chirmasang seni senzura qilamiz' deb bosim o‘tkazdi. Bu qonuniymi?",
        "t": "33-modda fikr va axborot erkinligini, 81-modda OAV erkinligi va senzura taqiqini, 82-modda esa jurnalistlar faoliyatiga to‘sqinlik uchun javobgarlikni belgilaydi.",
        "j": "Yo‘q, senzura o‘rnatish va asosli tanqidiy axborot tarqatishga to‘sqinlik qilish qonunga zid. O‘zbekistonda ommaviy axborot vositalari erkindir va senzuraga yo‘l qo‘yilmaydi; OAV va jurnalistlar faoliyatiga to‘sqinlik qilish qonun bo‘yicha javobgarlikka sabab bo‘ladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 33-, 81- va 82-moddalari.",
    },
    {
        "group": "logic:consumer_defect_refund",
        "cat": "mantiqiy_fuqarolik",
        "gold": [65, 55],
        "code": "Iste'molchilar huquqlari Qonuni 13-14-moddalar & FK 434-modda: Nuqsonli tovarni almashtirish yoki pulni qaytarish talab qilinishi mumkin.",
        "q": "Do‘kondan sotib olingan maishiy texnika uch kundan keyin ishlamay qoldi, sotuvchi esa 'kassa cheki bo‘lmasa ham, ochib ko‘rdingiz, almashtirmaymiz' deb rad etdi. Xaridorning huquqlari qanday?",
        "t": "Xususiy tadbirkorlik va shartnoma munosabatlari (65-modda) hamda sud himoyasi (55-modda) Iste'molchilar huquqlari qonuni bilan himoyalangan.",
        "j": "Xaridor nuqsonli tovarni sifatlisiga almashtirishni, bepul ta’mirlashni yoki shartnomani bekor qilib to‘langan pulni to‘liq qaytarishni talab qilishga haqli. Sotuvchi rad etsa, iste’molchilar huquqlarini himoya qilish organlariga yoki sudga murojaat qilib zararni undirish mumkin.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 55-, 65-moddalari, Fuqarolik kodeksining 434-moddasi va Iste’molchilar huquqlarini himoya qilish to‘g‘risidagi Qonunning 13–14-moddalari.",
    },
    {
        "group": "logic:personal_data_leak",
        "cat": "mantiqiy_shaxsiy",
        "gold": [31, 55],
        "code": "Shaxsga doir ma'lumotlar Qonuni 18-24-moddalari: Shaxsiy ma'lumotlarni subyekt roziligisiz tarqatish taqiqlanadi.",
        "q": "Klinika xodimi bemorning tashxisi va telefon raqamini uning ruxsatisiz uchinchi shaxsga berib yubordi. Bemor qaysi huquqlariga tayanib da’vo qila oladi?",
        "t": "31-modda shaxsiy hayot siri va shaxsga doir ma’lumotlar himoyasini kafolatlaydi; 55-56-moddalar zarar va ma’naviy ziyonni undirish huquqini beradi.",
        "j": "Klinika bemorning shaxsiy hayot daxlsizligi hamda shaxsga doir ma’lumotlarini himoya qilish huquqini buzgan. Bemor ma’lumotlarni o‘chirishni talab qilish va yetkazilgan moddiy hamda ma’naviy zararni sud tartibida undirish huquqiga ega.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 31-, 55-moddalari va Shaxsga doir ma’lumotlar to‘g‘risidagi Qonun.",
    },
    {
        "group": "logic:orq_1158_financial_center",
        "cat": "mantiqiy_2026_islohot",
        "gold": [15, 131, 134, 151],
        "code": "O'RQ-1158 (2026): Toshkent xalqaro moliya markazi hududida Konstitutsiyaviy qonun asosida maxsus huquqiy rejim va ixtisoslashgan sudlar faoliyat ko'rsatishi mumkin.",
        "q": "2026-yilgi Konstitutsiyaviy Qonunga ko‘ra maxsus huquqiy rejim hududida ixtisoslashgan sudlar tashkil etilishi Oliy sud va Markaziy bank vakolatlariga qanday ta’sir qiladi?",
        "t": "O‘RQ-1158 (2026-yil 13-iyul) 15, 109, 131, 134 va 151-moddalarga maxsus huquqiy rejim doirasida istisnolarni kiritgan.",
        "j": "Alohida hududda Konstitutsiyaviy Qonun bilan yagona huquqiy makon doirasida maxsus huquqiy rejim o‘rnatilganda, o‘sha hududda ixtisoslashgan sudlar tuzilishi mumkin (131-modda 2-qism). Shunga muvofiq, 134-moddada Oliy sudning umumiy yurisdiksiyasi hamda 151-moddada Markaziy bank vakolatlari ushbu maxsus huquqiy rejim bilan bog‘liq konstitutsiyaviy istisnolar doirasida amal qiladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 15-, 131-, 134- va 151-moddalari (2026-yil 13-iyuldagi O‘RQ-1158-sonli Konstitutsiyaviy Qonun tahriri).",
    },
    {
        "group": "logic:senate_pardon_vs_amnesty",
        "cat": "mantiqiy_hokimiyat",
        "gold": [95, 109],
        "code": "JPK / JK: Amnistiya umumiy guruhga nisbatan qabul qilinadi, afv etish esa muayyan shaxsga individual qo'llanadi.",
        "q": "Mahkumning oilasi umumiy amnistiya so‘rab Prezidentga, shaxsiy afv so‘rab esa Senatga murojaat qilmoqchi. Vakolatlar bo‘yicha qayerda xato ketmoqda?",
        "t": "Vakolatlarni ajratish: Amnistiya aktini Prezident taqdimiga ko‘ra Senat qabul qiladi (95-modda 14-band); individual afv etishni esa Prezident amalga oshiradi (109-modda 23-band).",
        "j": "Murojaat manzillari almashib qolgan. Umumiy amnistiya to‘g‘risidagi hujjatni O‘zbekiston Respublikasi Prezidentining taqdimiga binoan Senat qabul qiladi. Aniq bir shaxsga nisbatan afv etish (kechirish) vakolati esa bevosita O‘zbekiston Respublikasi Prezidentiga tegishli.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 95-moddasi 14-bandi va 109-moddasi 23-bandi.",
    },
    {
        "group": "logic:veto_2_3_math",
        "cat": "mantiqiy_chegara",
        "gold": [99, 92],
        "code": "Qonunchilik palatasi (150 deputat) va Senat (65 senator) da 2/3 ovoz mos ravishda kamida 100 deputat va 44 senatorni tashkil qiladi.",
        "q": "Prezident qonunni e’tirozlari bilan parlamentga qaytardi. Qonunchilik palatasida 92 deputat (150 dan), Senatda 40 senator (65 dan) avvalgi tahrirni yoqlab ovoz berdi. Prezident uni imzolashga majburmi?",
        "t": "2/3 hisob-kitobi: 150 * 2/3 = 100 deputat (92 < 100), 65 * 2/3 = 43.33 -> 44 senator (40 < 44). Har ikki palatada yetarli ovoz yig‘ilmagan.",
        "j": "Yo‘q, Prezident qonunni imzolashga majbur emas. Qaytarilgan qonunni yengib o‘tish uchun Qonunchilik palatasi deputatlari (150 dan kamida 100 ta) hamda Senat a’zolari (65 dan kamida 44 ta) umumiy sonining kamida uchdan ikki qismi ovozi talab etiladi. Shundan keyingina Prezident 14 kun ichida imzolashi shart bo‘lardi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 99-moddasi va 92-moddasi.",
    },
    {
        "group": "logic:constitutional_amendment_immortality",
        "cat": "mantiqiy_chegara",
        "gold": [154, 155, 1],
        "code": "Konstitutsiya 154-modda 2-qismi va 155-modda: o'zgarmas qoidalar va 6 oy / 1 yil muddatlari.",
        "q": "Referendum yo‘li bilan Konstitutsiyaning 1-moddasidagi respublika boshqaruv shaklini monarxiyaga o‘zgartirish mumkinmi?",
        "t": "154-modda 2-qismi 1-modda va 154-modda 2-qismi qoidalari qayta ko‘rib chiqilishi mumkin emasligini mutlaq taqiq sifatida belgilaydi.",
        "j": "Yo‘q, bu mutlaqo mumkin emas. Konstitutsiyaning 154-moddasi 2-qismiga ko‘ra, 1-modda (suveren, demokratik, huquqiy, ijtimoiy, dunyoviy respublika) hamda 154-modda ikkinchi qismining o‘zi qayta ko‘rib chiqilishi mumkin emas.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 154-moddasi 2-qismi va 1-moddasi.",
    },
    {
        "group": "logic:constitutional_proposal_rejected_1yr",
        "cat": "mantiqiy_chegara",
        "gold": [155],
        "code": "155-modda: Rad etilgan taklif kamida 1 yil o'tgandan keyingina qayta kiritilishi mumkin.",
        "q": "Oliy Majlis Konstitutsiyaga o‘zgartirish kiritish to‘g‘risidagi taklifni rad etdi. Tashabbuskorlar 4 oydan keyin shu taklifni yana qayta kirita oladimi?",
        "t": "Muddat solishtiruvi: 4 oy < 1 yil minimal kutish muddati (155-modda).",
        "j": "Yo‘q, kirita olmaydi. Agar Oliy Majlis Konstitutsiyani o‘zgartirish to‘g‘risidagi taklifni rad etsa, taklif kamida bir yil o‘tgandan keyingina qayta kiritilishi mumkin.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 155-moddasi.",
    },
    {
        "group": "logic:emergency_dissolution_blocked",
        "cat": "mantiqiy_hokimiyat",
        "gold": [95, 104, 111],
        "code": "Favqulodda holat to'g'risidagi Qonun: Favqulodda holat amal qilayotgan davrda parlament palatalari tarqatib yuborilmaydi.",
        "q": "Mamlakatda favqulodda holat joriy etilgan davrda Qonunchilik palatasini tarqatib yuborish to‘g‘risida qaror qabul qilish mumkinmi?",
        "t": "104-modda va 111-moddaga ko‘ra, favqulodda holat joriy etilgan davrda Qonunchilik palatasi va Senat tarqatib yuborilishi mumkin emas.",
        "j": "Yo‘q, mumkin emas. Konstitutsiya favqulodda holat amal qilayotgan davrda Oliy Majlis palatalarining o‘zini o‘zi tarqatib yuborishi hamda ularning tarqatib yuborilishini qat’iyan taqiqlaydi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 104-, 111- va 95-moddalari.",
    },
    {
        "group": "logic:inmate_voting_right_distinction",
        "cat": "mantiqiy_saylov",
        "gold": [128],
        "code": "Saylov kodeksi 5-modda: Og'ir va o'ta og'ir jinoyatlar sodir etganlik uchun ozodlikdan mahrum etilganlarning saylov huquqi cheklanishi mumkin.",
        "q": "Ijtimoiy xavfi katta bo‘lmagan jinoyat uchun jazo o‘tayotgan mahkum saylovda ovoz berishga haqlimi? Og‘ir jinoyat uchun qamalgan shaxsdan farqi nimada?",
        "t": "128-modda 3-qismi saylov huquqidan faqat muomalaga layoqatsizlar hamda og‘ir va o‘ta og‘ir jinoyatlar sodir etib ozodlikdan mahrum etilganlargina qonunga ko‘ra cheklanishini belgilaydi.",
        "j": "Ha, ijtimoiy xavfi katta bo‘lmagan yoki uncha og‘ir bo‘lmagan jinoyat uchun qamoqda saqlanayotgan fuqaro saylovda ovoz berish huquqini saqlab qoladi. Faqat sud tomonidan muomalaga layoqatsiz deb topilganlar, shuningdek og‘ir va o‘ta og‘ir jinoyatlar sodir etganligi uchun sud hukmi bilan ozodlikdan mahrum etish joylarida saqlanayotgan shaxslargina qonunga muvofiq saylovda ishtirok etmaydi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 128-moddasi 3-qismi va Saylov kodeksining 5-moddasi.",
    },
    {
        "group": "logic:hokim_kengash_2026_rule",
        "cat": "mantiqiy_hokimiyat",
        "gold": [120, 121],
        "code": "O'RQ-837 6-modda: 2026-yil 1-yanvardan tuman va shaharlarda ham hokim Kengash raisi bo'la olmaydi.",
        "q": "2026-yilda tuman hokimi bir vaqtning o‘zida xalq deputatlari tuman Kengashi raisi ham bo‘lishi mumkinmi? Kengash uning qarorini bekor qila oladimi?",
        "t": "120-modda 3-qism hokim va Kengash raisi lavozimini qo‘shib egallashni taqiqlaydi (2026-yildan barcha darajada amal qiladi); 123-modda Kengash nazoratini belgilaydi.",
        "j": "Yo‘q, 2026-yilda na viloyat, na tuman yoki shahar hokimi bir vaqtda xalq deputatlari Kengashi raisi lavozimini egallashi mumkin emas. Vakillik va ijro hokimiyati ajratilgani sababli Kengash hokimning hisobotini eshitish va qonunga zid qarorlari yuzasidan nazorat olib borish vakolatiga ega.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 120-moddasi 3-qismi va 121-moddasi.",
    },
    {
        "group": "logic:conflict_of_laws_favorable",
        "cat": "mantiqiy_ustunlik",
        "gold": [15, 16, 20],
        "code": "Normativ-huquqiy hujjatlar to'g'risidagi Qonun: Konstitutsiya va qonunlar vazirlik idoraviy buyruqlaridan ustun; noaniqlik inson foydasiga hal etiladi.",
        "q": "Vazirlikning ichki yo‘riqnomasi fuqaroning qonun bilan berilgan huquqini cheklamoqda, shuningdek normada ikki xil talqin bor. Qaysi qoida qo‘llaniladi?",
        "t": "15-modda Konstitutsiya va qonunlar ustunligini, 20-modda 3-qismi esa qonunchilikdagi bartaraf etib bo‘lmaydigan barcha ziddiyatlar inson foydasiga talqin etilishini belgilaydi.",
        "j": "Idoraviy yo‘riqnoma qonun va Konstitutsiyaga zid bo‘lsa qo‘llanilmaydi, chunki Konstitutsiya oliy yuridik kuchga ega va to‘g‘ridan-to‘g‘ri amal qiladi. Bundan tashqari, inson bilan davlat organlari munosabatlarida yuzaga keladigan barcha noaniqlik va ziddiyatlar inson foydasiga talqin etiladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 15-, 16- va 20-moddasi 3-qismi.",
    },
    {
        "group": "logic:citizen_constitutional_complaint",
        "cat": "mantiqiy_sud",
        "gold": [133, 55],
        "code": "O'RQ-687 Konstitutsiyaviy sud Qonuni: Fuqaro o'z ishida qo'llanilgan qonunning Konstitutsiyaga muvofiqligi yuzasidan shikoyat bera oladi.",
        "q": "Oddiy fuqaro sudda uning ishiga tatbiq etilgan qonun Konstitutsiyaga zid deb hisoblasa, bevosita Konstitutsiyaviy sudga shikoyat qila oladimi?",
        "t": "133-modda 4-qismi fuqarolarga sudda ko‘rilgan muayyan ishda qo‘llanilgan qonunning Konstitutsiyaga muvofiqligini tekshirish to‘g‘risida Konstitutsiyaviy sudga shikoyat kiritish huquqini beradi.",
        "j": "Ha, agar fuqaroning sudda ko‘rilgan aniq ishida qo‘llanilgan qonun Konstitutsiyaga zid bo‘lsa va sud himoyasining boshqa barcha vositalaridan foydalanib bo‘lingan bo‘lsa, u Konstitutsiyaviy sudga shikoyat bilan murojaat qilishi mumkin.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 133-moddasi 4-qismi va 55-moddasi.",
    },
    {
        "group": "logic:state_harm_compensation",
        "cat": "mantiqiy_sud",
        "gold": [55, 56],
        "code": "FK 991-modda: Tergov, prokuratura yoki mansabdor shaxsning qonunga xilof harakati natijasida yetkazilgan zarar davlat tomonidan qoplanadi.",
        "q": "Tuman soliq inspeksiyasi tadbirkorga asossiz jarima qo‘llab hisobvarag‘ini bloklab qo‘ydi, sud esa harakatni noqonuniy deb topdi. Ko‘rilgan zararni kim to‘laydi?",
        "t": "55-modda 4-qismi davlat organlari va mansabdor shaxslarning qonunga xilof qaror va harakatlari oqibatida yetkazilgan zararning davlat tomonidan o‘rni qoplanishini kafolatlaydi.",
        "j": "Davlat organlari yoki ularning mansabdor shaxslari qonunga xilof harakati natijasida yetkazgan zarar qonunga muvofiq davlat tomonidan to‘liq qoplanishi shart. Tadbirkor sud qarori asosida moddiy zarar va boy berilgan foydani undirishga haqli.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 55-moddasi 4-qismi va Fuqarolik kodeksining 991-moddasi.",
    },
    # --- Compound Multi-Issue Citizen Cases (Diverse balanced domains, avoiding single-code bias) ---
    {
        "group": "comp:labor_and_privacy",
        "cat": "murakkab_kop_masala",
        "gold": [42, 31],
        "code": "Mehnat kodeksi 158-modda (xodim shaxsiy ma'lumotlari), Shaxsga doir ma'lumotlar Qonuni.",
        "q": "Ish beruvchi xodimning shaxsiy telefon yozishmalarini ruxsatsiz tekshirdi va buning ustiga haq to‘lamasdan qo‘shimcha smenada ishlashga majbur qilyapti. Bu yerda qaysi ikki huquq buzilgan?",
        "t": "Masala 1: shaxsiy yozishmalar siri (31-modda). Masala 2: majburiy va haqsiz mehnat (42-, 44-moddalar).",
        "j": "Birinchidan, xodimning shaxsiy telefon yozishmalarini uning roziligisiz va sud qarorisiz tekshirish shaxsiy hayot hamda yozishmalar sirining daxlsizligini buzadi. Ikkinchidan, haq to‘lamasdan ortiqcha ishlashga majbur qilish taqiqlangan majburiy mehnat va munosib mehnat sharoiti huquqining buzilishidir.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 31-, 42- va 44-moddalari hamda Mehnat kodeksi.",
    },
    {
        "group": "comp:consumer_and_court",
        "cat": "murakkab_kop_masala",
        "gold": [65, 55, 40],
        "code": "Iste'molchilar huquqlari Qonuni 13-modda, Murojaatlar Qonuni 28-modda (15 kun/1 oy ko'rib chiqish).",
        "q": "Fuqaro sifatsiz telefon xarid qildi, do‘kon almashtirmadi, yozgan rasmiy arizasiga esa davlat nazorat organi bir oydan oshiq vaqt javob bermayapti. Nima qilish kerak?",
        "t": "Masala 1: iste’molchi huquqi va shartnoma buzilishi (65-modda). Masala 2: murojaatga javob olish (40-modda) va sud himoyasi (55-modda).",
        "j": "Birinchidan, sotuvchi nuqsonli tovarni almashtirishi yoki pulni qaytarishi shart, chunki iste’molchi huquqlari qonun bilan himoyalangan. Ikkinchidan, murojaatga belgilangan muddatda asosli javob berilmasligi ham murojaat qilish huquqini buzadi va fuqaro har ikki holat yuzasidan bevosita sudga da’vo kiritishi mumkin.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 40-, 55-, 65-moddalari hamda Iste’molchilar huquqlari va Murojaatlar to‘g‘risidagi qonunlar.",
    },
    {
        "group": "comp:housing_and_child_edu",
        "cat": "murakkab_kop_masala",
        "gold": [47, 50, 78],
        "code": "Uy-joy kodeksi va Ta'lim Qonuni: sud qarorisiz ko'chirib chiqarish taqiqlanadi; bola ta'limdan chetlatilmaydi.",
        "q": "Ijara muddati tugagan oilani uy egasi qish o‘rtasida sud qarorisiz ko‘chaga chiqarib yubordi, mahalliy maktab esa vaqtincha yashash manzili yo‘q deb bolani darsga kiritmadi. Ikkala harakat qonuniymi?",
        "t": "Masala 1: sud qarorisiz uy-joydan chiqarib yuborish (47-modda). Masala 2: bolaning bepul umumiy o‘rta ta’lim olish huquqini cheklash (50-, 78-moddalar).",
        "j": "Yo‘q, har ikkala harakat ham noqonuniy. Birinchidan, ijara nizosi bo‘lsa ham hech kimni sudning qarorisiz majburan uy-joydan chiqarib yuborish mumkin emas. Ikkinchidan, yashash manzili yoki ro‘yxatga olish bilan bog‘liq bahonalar bilan bolani bepul umumiy o‘rta ta’limdan mahrum qilish Konstitutsiyaga ziddir.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 47-, 50- va 78-moddalari.",
    },
    {
        "group": "comp:detention_and_property",
        "cat": "murakkab_kop_masala",
        "gold": [27, 29, 41],
        "code": "JPK 226-modda (48 soat), JK/JPK: mulkni sud qarorisiz musodara qilish mumkin emas.",
        "q": "Fuqaroni tergovchi sud qarorisiz 65 soat ushlab turdi va advokatsiz holda mashinasini ham garov sifatida tortib oldi. Bu vaziyatda qanday normalar buzilgan?",
        "t": "Masala 1: 65 > 48 soat ushlab turish va advokatsiz qoldirish (27-, 29-moddalar). Masala 2: sud qarorisiz mulkdan mahrum qilish (41-, 65-moddalar).",
        "j": "Mazkur vaziyatda uchta asosiy konstitutsiyaviy huquq buzilgan: shaxs sud qarorisiz 48 soatdan ortiq ushlab turilgan (65 soat noqonuniy), ushlash paytidan boshlab advokat yordamidan mahrum etilgan hamda hech kim sudning qarorisiz mulkidan mahrum etilmasligi prinsipiga zid ravishda avtomobil olib qo‘yilgan.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 27-, 29- va 41-moddalari.",
    },
    {
        "group": "comp:ecology_and_rally",
        "cat": "murakkab_kop_masala",
        "gold": [49, 38, 40],
        "code": "Shaharsozlik kodeksi va Murojaatlar Qonuni: daraxtlar kesilishiga qarshi jamoatchilik muhokamasi va murojaat huquqi.",
        "q": "Qurilish kompaniyasi mahalla bog‘idagi daraxtlarni jamoatchilik muhokamasisiz kesib tashladi, norozi aholiga esa tinch yig‘ilish va jamoaviy shikoyat yozish taqiqlanmoqda. Qaysi huquqlar buzildi?",
        "t": "Masala 1: shaharsozlik hujjatlarini jamoatchilik muhokamasidan o‘tkazish va qulay atrof-muhit (49-modda). Masala 2: tinch yig‘ilish (38-modda) va murojaat (40-modda).",
        "j": "Birinchidan, aholining qulay atrof-muhitga bo‘lgan huquqi hamda shaharsozlik loyihalarining jamoatchilik muhokamasidan o‘tkazilishi talabi buzilgan. Ikkinchidan, fuqarolarning qonun doirasida tinch yig‘ilishlar o‘tkazish hamda davlat organlariga jamoaviy ariza va shikoyat kiritish konstitutsiyaviy huquqlariga to‘sqinlik qilish mumkin emas.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 38-, 40- va 49-moddalari.",
    },
    {
        "group": "comp:citizenship_extradition",
        "cat": "murakkab_kop_masala",
        "gold": [22, 23, 29],
        "code": "O'zbekiston Respublikasining fuqaroligi to'g'risidagi Qonun: O'zbekiston fuqarosi boshqa davlatga berib yuborilmaydi.",
        "q": "Xorijiy davlat O‘zbekiston fuqarosini u yerda sodir etilgan iqtisodiy huquqbuzarlik uchun topshirishni (ekstraditsiyani) talab qilyapti va elchixona yordamisiz sud qilmoqchi. Konstitutsiya bu fuqaroni qanday himoya qiladi?",
        "t": "22-modda O‘zbekiston fuqarosini boshqa davlatga berib yuborish va fuqarolikdan mahrum qilishni taqiqlaydi; 23-modda xorijdagi himoyani kafolatlaydi.",
        "j": "O‘zbekiston Respublikasi fuqarosi fuqarolikdan mahrum etilishi yoki boshqa davlatga berib yuborilishi mumkin emas. Shuningdek, O‘zbekiston davlati o‘z hududida ham, uning tashqarisida ham fuqarolarini huquqiy himoya qilishni va advokat orqali himoyalanishini kafolatlaydi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 22-, 23- va 29-moddalari hamda Fuqarolik to‘g‘risidagi Qonun.",
    },
    {
        "group": "comp:healthcare_medical_trial",
        "cat": "murakkab_kop_masala",
        "gold": [48, 26],
        "code": "Fuqarolar sog'lig'ini saqlash to'g'risidagi Qonun: roziliksiz tibbiy tajriba va shoshilinch yordamni rad etish taqiqlanadi.",
        "q": "Shifoxona shoshilinch kelgan bemorga bepul tez tibbiy yordam ko‘rsatishni kechiktirdi va undan rozilik olmay yangi preparatni sinovdan o‘tkazmoqchi bo‘ldi. Qaysi moddalar buzilgan?",
        "t": "Masala 1: qonunda belgilangan hajmda bepul tibbiy yordam (48-modda). Masala 2: roziligisiz tibbiy/ilmiy tajriba taqiqi (26-modda 3-qism).",
        "j": "Birinchidan, fuqarolarga qonunda belgilangan kafolatlangan hajmda bepul tibbiy yordam olish huquqi buzilgan. Ikkinchidan, hech kimda uning roziligisiz tibbiy yoki ilmiy tajribalar o‘tkazilishi qat’iyan taqiqlanadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 26-moddasi 3-qismi va 48-moddasi.",
    },
    # --- 1992 Traps & Missing >155 Rejection ---
    {
        "group": "trap:1992_count_128",
        "cat": "eski_tahrir_rad",
        "gold": [1, 155],
        "code": "O'RQ-837 (2023) va O'RQ-1158 (2026): Amaldagi Konstitutsiya 6 bo'lim, 27 bob, 155 moddadan iborat.",
        "q": "O‘zbekiston Konstitutsiyasi 128 ta moddadan iborat va Prezident 5 yilga saylanadi, degan ma’lumot to‘g‘rimi?",
        "t": "Foydalanuvchi 1992-yilgi eski tahrir raqamlarini keltirmoqda. 2023/2026 amaldagi tahrirda 155 modda va Prezident muddati 7 yil (106-modda).",
        "j": "Bu da’vo noto‘g‘ri, chunki u 1992-yilgi bekor bo‘lgan eski tahrirga taalluqli. Amaldagi O‘zbekiston Respublikasi Konstitutsiyasi (2023-yil 30-aprel referendumi, 2026-yilgi O‘RQ-1158 o‘zgartishlari bilan) 6 ta bo‘lim, 27 ta bob va 155 ta moddadan iborat, Prezident esa 7 yil muddatga saylanadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 106-moddasi 2-qismi hamda 154–155-moddalari.",
    },
    {
        "group": "trap:1992_senate_100",
        "cat": "eski_tahrir_rad",
        "gold": [92],
        "code": "Saylov kodeksi / 92-modda: Senat 65 a'zodan (56 + 9) iborat.",
        "q": "Oliy Majlis Senati hanuz 100 nafar a’zodan (har viloyatdan 6 kishidan va 16 nafar Prezident tayinlaydigan senatorlardan) iboratmi?",
        "t": "Eski 1992-tahrirda 100 nafar (6x14+16) bo‘lgan; amaldagi 92-modda 3-qismda 65 nafar (4x14=56 + 9 tayinlanadigan) etib belgilangan.",
        "j": "Yo‘q, bu ma’lumot eski tahrirga oid bo‘lib, hozir noto‘g‘ri. Amaldagi Konstitutsiyaga binoan Oliy Majlis Senati 65 nafar a’zodan iborat: Qoraqalpog‘iston Respublikasi, viloyatlar va Toshkent shahridan teng miqdorda — 4 kishidan (56 nafar) saylanadi va 9 nafari Prezident tomonidan tayinlanadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 92-moddasi 3-qismi.",
    },
    {
        "group": "trap:1992_detention_death",
        "cat": "eski_tahrir_rad",
        "gold": [25, 27],
        "code": "Amaldagi Konstitutsiya: o'lim jazosi taqiqlangan (25-modda), sud qarorisiz ushlab turish chegarasi 48 soat (27-modda).",
        "q": "Alohida og‘ir jinoyatlar uchun o‘lim jazosini tiklash yoki sud qarorisiz 72 soatgacha hibsda ushlab turish mumkinmi?",
        "t": "25-modda 2-qism o‘lim jazosini qat’iy taqiqlaydi; 27-modda 3-qism sud qarorisiz ushlab turishni ko‘pi bilan 48 soat bilan cheklaydi.",
        "j": "Yo‘q, ikkalasi ham mumkin emas. O‘zbekiston Respublikasida o‘lim jazosi qat’iyan taqiqlanadi va sudning qarorisiz shaxsni 48 soatdan ortiq (masalan, 72 soat) ushlab turishga yo‘l qo‘yilmaydi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 25-moddasi 2-qismi va 27-moddasi 3-qismi.",
    },
    {
        "group": "trap:missing_article_172",
        "cat": "mavjud_emas_rad",
        "gold": [154, 155],
        "code": "Konstitutsiya 155-modda bilan yakunlanadi; 156 va undan yuqori moddalar Konstitutsiyada mavjud emas.",
        "q": "O‘zbekiston Respublikasi Konstitutsiyasining 172-moddasi nimani tartibga soladi?",
        "t": "Tekshiruv: 172 > 155. Amaldagi Konstitutsiya jami 155 ta moddadan iborat bo‘lgani uchun 172-modda mavjud emas.",
        "j": "O‘zbekiston Respublikasi Konstitutsiyasida 172-modda mavjud emas. Amaldagi Konstitutsiya jami 6 ta bo‘lim, 27 ta bob va 155 ta moddadan iborat bo‘lib, Oltinchi bo‘lim 154–155-moddalar bilan yakunlanadi. Agar siz boshqa kodeks (masalan, Jinoyat yoki Mehnat kodeksi) moddasini nazarda tutayotgan bo‘lsangiz, kodeks nomini aniqlashtiring.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 154–155-moddalari.",
    },
    {
        "group": "trap:missing_article_160",
        "cat": "mavjud_emas_rad",
        "gold": [154, 155],
        "code": "Konstitutsiya faqat 1–155-moddalardan iborat.",
        "q": "Konstitutsiyaning 160-moddasida soliq imtiyozlari haqida nima yozilgan?",
        "t": "Tekshiruv: 160 > 155. Konstitutsiyada 160-modda mavjud emas; soliq to‘lash burchi 63-moddada berilgan.",
        "j": "O‘zbekiston Respublikasi Konstitutsiyasida 160-modda mavjud emas, chunki Asosiy Qonun jami 155 ta moddadan iborat. Soliqlar va yig‘imlarni to‘lash majburiyati hamda soliqlarning adolatliligi prinsipi esa Konstitutsiyaning 63-moddasida belgilangan.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 154–155-moddalari va 63-moddasi.",
    },
]

COMPOUND_MODULES: list[dict[str, Any]] = [
    {
        "key": "det48",
        "art": 27,
        "code": "JPK 226-modda: sud qarorisiz ushlab turish 48 soatdan oshmasligi shart.",
        "issue_q": "fuqaro sud qarorisiz 52 soat ushlab turildi",
        "t": "52 > 48 soat chegarasi buzilgan (27-modda 3-qism)",
        "j": "sud qarorisiz 48 soatdan ortiq ushlab turish noqonuniy bo‘lib, shaxs darhol ozod qilinishi shart",
        "cite": "27-modda 3-qism",
    },
    {
        "key": "silence",
        "art": 28,
        "code": "JPK 112/116-moddalar: o'ziga va qarindoshlarga qarshi guvohlik bermaslik.",
        "issue_q": "tergovchi uni yaqin qarindoshiga qarshi ko‘rsatma berishga majburlamoqda",
        "t": "yaqin qarindoshga qarshi ko‘rsatma majburiy emas (28-modda 4-qism)",
        "j": "hech kim o‘zi va yaqin qarindoshlariga qarshi guvohlik berishga majbur qilinishi mumkin emas",
        "cite": "28-modda 4-qism",
    },
    {
        "key": "lawyer",
        "art": 29,
        "code": "Advokatura Qonuni & JPK 49-modda: ushlangan paytdan advokat kafolati.",
        "issue_q": "ushlangan zahoti davlat hisobidan yoki o‘z advokati bilan uchrashish rad etildi",
        "t": "ushlangan paytdan boshlab advokat yordami rad etilgan (29-modda)",
        "j": "har bir shaxs ushlangan paytdan boshlab malakali advokat yordamidan foydalanish huquqiga ega",
        "cite": "29-modda",
    },
    {
        "key": "privacy_msg",
        "art": 31,
        "code": "Shaxsga doir ma'lumotlar Qonuni: telefon va yozishmalar siri faqat sud qarori bilan cheklanadi.",
        "issue_q": "xodimning shaxsiy telefon yozishmalari sud ruxsatisiz tekshirildi",
        "t": "yozishmalar siri sud qarorisiz buzilgan (31-modda)",
        "j": "telefon va elektron yozishmalar siri daxlsiz bo‘lib, ularni sud qarorisiz ko‘zdan kechirish taqiqlanadi",
        "cite": "31-modda",
    },
    {
        "key": "forced_work",
        "art": 44,
        "code": "Mehnat kodeksi 5-modda: majburiy mehnat taqiqlangan.",
        "issue_q": "ish beruvchi xodimni ish haqisiz majburan qo‘shimcha ishga jalb qildi",
        "t": "haqsiz va majburiy mehnatga jalb qilish (42-, 44-modda)",
        "j": "majburiy mehnat taqiqlanadi hamda har bir bajarilgan mehnat uchun adolatli haq to‘lanishi shart",
        "cite": "42- va 44-moddalar",
    },
    {
        "key": "eviction",
        "art": 47,
        "code": "Uy-joy kodeksi: sud qarorisiz uy-joydan mahrum qilish mumkin emas.",
        "issue_q": "oila sud qarorisiz uy-joyidan majburan chiqarib yuborildi",
        "t": "sud qarorisiz uy-joydan mahrum etish taqiqlangan (47-modda 2-qism)",
        "j": "hech kim sudning qarorisiz va qonunga zid ravishda uy-joyidan mahrum etilishi mumkin emas",
        "cite": "47-modda 2-qism",
    },
    {
        "key": "inclusive_edu",
        "art": 50,
        "code": "Ta'lim to'g'risidagi Qonun: alohida ta'lim ehtiyojli bolalar uchun inklyuziv ta'lim.",
        "issue_q": "maktab nogironligi bor bolani inklyuziv ta’limga qabul qilishni rad etdi",
        "t": "inklyuziv ta’lim huquqi cheklangan (50-modda 6-qism)",
        "j": "alohida ta’lim ehtiyojiga ega bolalar uchun umumiy ta’lim tashkilotlarida inklyuziv ta’lim kafolatlanadi",
        "cite": "50-modda 6-qism",
    },
    {
        "key": "petition",
        "art": 40,
        "code": "Murojaatlar Qonuni 28-modda: ariza va shikoyatlarga asosli javob berish majburiy.",
        "issue_q": "davlat organi rasmiy yozma murojaatni ko‘rib chiqmay javobsiz qoldirdi",
        "t": "murojaatga asosli javob olish huquqi buzilgan (40-modda)",
        "j": "fuqarolar davlat organlariga murojaat qilish va asoslantirilgan javob olish huquqiga ega",
        "cite": "40-modda",
    },
    {
        "key": "state_harm",
        "art": 55,
        "code": "FK 991-modda: mansabdor shaxs noqonuniy harakati bilan yetkazgan zararni davlat qoplaydi.",
        "issue_q": "mansabdor shaxsning noqonuniy qarori oqibatida moddiy zarar yetkazildi",
        "t": "noqonuniy davlat qaroridan zarar undirish (55-modda 4-qism)",
        "j": "davlat organlari va mansabdor shaxslarning qonunga xilof harakati bilan yetkazilgan zarar davlat tomonidan qoplanadi",
        "cite": "55-modda 4-qism",
    },
    {
        "key": "censorship",
        "art": 81,
        "code": "OAV Qonuni: senzura va jurnalistga bosim taqiqlanadi.",
        "issue_q": "mahalliy amaldor jurnalist maqolasini senzura qilib chiqarishni to‘xtatdi",
        "t": "senzura taqiqi va axborot erkinligi (33-, 81-moddalar)",
        "j": "ommaviy axborot vositalari erkindir, senzura taqiqlanadi va jurnalist faoliyatiga to‘sqinlik javobgarlikka sabab bo‘ladi",
        "cite": "33-, 81- va 82-moddalar",
    },
    {
        "key": "ecology_discuss",
        "art": 49,
        "code": "Shaharsozlik kodeksi: loyihalar jamoatchilik muhokamasidan o'tkazilishi shart.",
        "issue_q": "yashil hudud jamoatchilik muhokamasisiz qurilish uchun buzib tashlandi",
        "t": "qulay atrof-muhit va shaharsozlik jamoatchilik muhokamasi (49-modda)",
        "j": "fuqarolar qulay atrof-muhitga ega hamda shaharsozlik hujjatlari jamoatchilik muhokamasidan o‘tkazilishi shart",
        "cite": "49-modda",
    },
    {
        "key": "hokim_kengash",
        "art": 120,
        "code": "O'RQ-837 6-modda: 2026-yilda hokim bir vaqtda Kengash raisi bo'la olmaydi.",
        "issue_q": "tuman hokimi o‘zini xalq deputatlari Kengashi raisi ham deb e’lon qildi",
        "t": "hokim va Kengash raisi lavozimini qo‘shib egallash taqiqi (120-modda 3-qism)",
        "j": "viloyat, tuman va shahar hokimi bir vaqtning o‘zida xalq deputatlari Kengashi raisi lavozimini egallashi mumkin emas",
        "cite": "120-modda 3-qism",
    },
]

PART_BAND_SCENARIOS: list[tuple[str, list[int], str, str, str]] = [
    (
        "O‘RQ-1158-sonli Konstitutsiyaviy Qonunga ko‘ra Prezident Administratsiyasi Rahbarini tayinlash Konstitutsiyaning aynan qaysi moddasi va bandida belgilangan?",
        [109],
        "O‘RQ-1158-sonli Qonun 109-moddaga 24¹-bandni qo‘shib, Prezident Administratsiyasi Rahbarini tayinlash va lavozimidan ozod etish vakolatini mustahkamlagan.",
        "O‘zbekiston Respublikasi Prezidenti Prezident Administratsiyasini shakllantiradi hamda uning Rahbarini tayinlaydi va lavozimidan ozod qiladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 109-moddasi 24- va 24¹-bandlari (2026-yilgi O‘RQ-1158 tahriri).",
        "part_band:109_24_1",
    ),
    (
        "Maxsus huquqiy rejim hududida ixtisoslashgan sudlar tuzilishi va Markaziy bank vakolatlari istisnosi qaysi moddalar bilan tartibga solingan?",
        [15, 131, 134, 151],
        "O‘RQ-1158 (2026) 15-modda 2-qismda maxsus huquqiy rejimni, 131-modda 2-qismda ixtisoslashgan sudlarni, 134 va 151-moddalarda Oliy sud va Markaziy bank istisnolarini belgilagan.",
        "Alohida hududlarda Konstitutsiyaviy Qonun asosida maxsus huquqiy rejim joriy etilganda ixtisoslashgan sudlar tuzilishi mumkin hamda Oliy sud va Markaziy bank vakolatlari shu maxsus rejim istisnosini hisobga olgan holda amalga oshiriladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 15-moddasi 2-qismi, 131-moddasi 2-qismi, 134-moddasi 1-qismi va 151-moddasi 3-qismi.",
        "part_band:131_151_2026",
    ),
    (
        "Saylov huquqiga ega fuqarolar Qonunchilik palatasiga qonunchilik taklifi kiritishi uchun kamida nechta imzo kerak va bu qaysi moddada belgilangan?",
        [98],
        "98-modda 2-qismi saylov huquqiga ega kamida 100 000 nafar fuqaro, Senat, Ombudsman va Markaziy saylov komissiyasiga qonunchilik taklifi huquqini beradi.",
        "Kamida yuz ming (100 000) nafar saylov huquqiga ega fuqaro Qonunchilik palatasiga qonunchilik takliflarini qonunchilik tashabbusi tartibida kiritish huquqiga ega.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 98-moddasi 2-qismi.",
        "part_band:98_100k",
    ),
    (
        "Konstitutsiyaviy sud sudyalari qaysi organ tomonidan, necha yilga va qayta saylanish huquqi bilanmi yoki yo‘qmi?",
        [132, 95],
        "132-modda va 95-moddaga ko‘ra Konstitutsiyaviy sud sudyalari Senat tomonidan 10 yil muddatga qayta saylanish huquqisiz saylanadi.",
        "Konstitutsiyaviy sud sudyalari O‘zbekiston Respublikasi Prezidentining taqdimiga binoan Senat tomonidan o‘n yil muddatga, qayta saylanish huquqisiz saylanadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 132-moddasi va 95-moddasi.",
        "part_band:132_10yr",
    ),
    (
        "Prezident favqulodda holat joriy etsa, farmonni necha soat/sutka ichida parlament tasdig‘iga kiritishi shart?",
        [109, 93],
        "109-modda 19-bandiga binoan Prezident favqulodda holat to‘g‘risidagi farmonni uch sutka (72 soat) ichida Oliy Majlis palatalari tasdig‘iga kiritadi.",
        "Prezident favqulodda holat joriy etish to‘g‘risida qabul qilgan qarorini uch sutka (72 soat) ichida Oliy Majlis palatalarining tasdig‘iga kiritishi shart.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 109-moddasi 19-bandi va 93-moddasi.",
        "part_band:109_emergency",
    ),
    (
        "Qoraqalpog‘iston Respublikasining O‘zbekiston tarkibidan chiqish masalasi qanday huquqiy tartibda hal etiladi?",
        [85, 86, 87],
        "85-modda 2-qismi Qoraqalpog‘istonning O‘zbekiston tarkibidan xalqi umumiy referendumi asosida ajralib chiqish huquqini, 86–87-moddalar o‘zaro munosabatlarni belgilaydi.",
        "Qoraqalpog‘iston Respublikasi O‘zbekiston Respublikasi tarkibida suveren respublika bo‘lib, u Qoraqalpog‘iston Respublikasi xalqining umumiy referendumi asosida O‘zbekiston Respublikasi tarkibidan ajralib chiqish huquqiga ega.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 85-moddasi 2-qismi.",
        "part_band:85_qqr",
    ),
    (
        "Yangi tahrirdagi Konstitutsiya qaysi sanada qabul qilingan va qachondan kuchga kirgan, shuningdek 2026-yilgi O‘RQ-1158 qonuni necha-moddalarni qamrab oladi?",
        [1, 15, 109, 131, 134, 151],
        "O‘RQ-837 (2023-yil 30-aprel referendumi) 2023-yil 1-maydan kuchga kirgan; 2026-yil 13-iyuldagi O‘RQ-1158-sonli Qonun esa 15, 109, 131, 134 va 151-moddalarga o‘zgartirish kiritgan (25.07.2026 dan kuchda).",
        "Yangi tahrirdagi O‘zbekiston Respublikasi Konstitutsiyasi 2023-yil 30-apreldagi umumxalq referendumida qabul qilinib, 2023-yil 1-maydan kuchga kirgan. 2026-yil 13-iyuldagi O‘RQ-1158-sonli Konstitutsiyaviy Qonun bilan esa 15-, 109-, 131-, 134- va 151-moddalarga o‘zgartish va qo‘shimchalar kiritilgan.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 15-, 109-, 131-, 134- va 151-moddalari (O‘RQ-837 va O‘RQ-1158).",
        "part_band:timeline_orq1158",
    ),
    (
        "Fuqarolarning konstitutsiyaviy burchlari qaysi bo‘lim va bobda, nechanchi moddalarda belgilangan?",
        [59, 60, 61, 62, 63, 64],
        "Ikkinchi bo‘limning XI bobi ('Fuqarolarning burchlari') 59–64-moddalarni qamrab oladi.",
        "Fuqarolarning konstitutsiyaviy burchlari Konstitutsiya Ikkinchi bo‘limining XI bobi («Fuqarolarning burchlari»)da — 59, 60, 61, 62, 63 va 64-moddalarda belgilangan.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining XI bobi 59–64-moddalari.",
        "part_band:chap11_duties",
    ),
    (
        "Maxsus huquqiy rejim hududidagi banklar ustidan Markaziy bankning tartibga solish vakolati qay darajada cheklanishi mumkin?",
        [151, 15],
        "151-modda 3-qismiga binoan maxsus huquqiy rejim o‘rnatilgan hududlarda banklar faoliyati Konstitutsiyaviy Qonun bilan boshqacha tartibda tartibga solinishi mumkin.",
        "Yo‘q, barcha banklarga bir xil umumiy tartib qo‘llanmaydi. 151-modda 3-qismiga ko‘ra, alohida hududda Konstitutsiyaviy Qonun bilan maxsus huquqiy rejim o‘rnatilganda o‘sha hududdagi banklar faoliyatini tartibga solish va nazorat qilishning alohida tartibi belgilanishi mumkin.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 151-moddasi 3-qismi va 15-moddasi 2-qismi.",
        "part_band:151_cb_regime",
    ),
]


def gen_plenum_16(articles: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    plenum_path = LIB_DIR / "oliy_sud_plenum_16_konstitutsiya_sharh_2023.json"
    if not plenum_path.exists():
        return []
    plenum_qas = [
        (
            "Sud ishni ko‘rishda tegishli tarmoq qonuni yoki qonunosti hujjati hali qabul qilinmaganligini bahona qilib Konstitutsiya normasini qo‘llashni rad etishi mumkinmi?",
            [15, 55],
            "Oliy sud Plenumining 16-sonli qarori 1-bandiga ko‘ra, Konstitutsiya to‘g‘ridan-to‘g‘ri amal qiladi va quyi qonun yo‘qligi vaji bilan uni qo‘llamaslik taqiqlanadi.",
            "Yo‘q, rad etishi mumkin emas. Oliy sud Plenumining 16-sonli qaroriga binoan, Konstitutsiya oliy yuridik kuchga ega bo‘lib to‘g‘ridan-to‘g‘ri amal qiladi; sudlar qonun yoki boshqa hujjat qabul qilinmaganligi bahonasi bilan Konstitutsiya normasini qo‘llashdan bosh tortishi mumkin emas.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 15-, 55-moddalari va Oliy sud Plenumi 16-sonli qarorining 1-bandi.",
            "plenum16:direct_app",
        ),
        (
            "Agar O‘zbekiston Respublikasi qonuni bilan ratifikatsiya qilingan xalqaro shartnoma o‘rtasida tafovut bo‘lsa, sud qaysi hujjatni ustun qo‘yadi?",
            [15],
            "15-modda 4-qismi va Plenum 16 qarorining 2-bandiga ko‘ra, ratifikatsiya qilingan xalqaro shartnomada qonundagidan boshqacha qoida bo‘lsa, xalqaro shartnoma qoidalari qo‘llaniladi.",
            "Ratifikatsiya qilingan va kuchga kirgan xalqaro shartnoma O‘zbekiston Respublikasi qonunidan boshqacha qoida belgilagan bo‘lsa, sud xalqaro shartnoma qoidalarini ustun qo‘yadi va qarorida unga bevosita havola keltiradi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 15-moddasi 3–4-qismlari va Oliy sud Plenumi 16-sonli qarorining 2-bandi.",
            "plenum16:treaty_primacy",
        ),
        (
            "Rasmiy manbalarda e’lon qilinmagan idoraviy qaror yoki qonun asosida fuqaroni javobgarlikka tortish yoki mulkidan mahrum qilish mumkinmi?",
            [30, 99],
            "30-modda 1-qismi va Plenum 16 qarorining 3-bandi rasmiy e’lon qilinmagan qonun asosida hukm qilish va huquqdan mahrum etishni qat’iy taqiqlaydi.",
            "Yo‘q, mutlaqo mumkin emas. Hech kim rasmiy e’lon qilinmagan qonun asosida hukm qilinishi, jazoga tortilishi, mol-mulkidan yoki biror huquqidan mahrum etilishi mumkin emas; normativ hujjatni rasmiy e’lon qilish uning qo‘llanilishining majburiy shartidir.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 30-moddasi 1-qismi, 99-moddasi va Oliy sud Plenumi 16-sonli qarorining 3-bandi.",
            "plenum16:unpublished_law",
        ),
        (
            "Tergovda gumonlanuvchiga advokat olish huquqi tushuntirilmay turib olingan ko‘rsatma yoki tintuv dalilidan sud hukmida foydalanish mumkinmi?",
            [29, 27, 31],
            "29-modda 4-qism va Plenum 16 qarorining 9–11-bandlariga ko‘ra, qonun va konstitutsiyaviy huquqlarni buzib olingan dalillar maqbul emas (yaroqsiz) deb topiladi.",
            "Yo‘q, bunday dalillardan sudda foydalanishga yo‘l qo‘yilmaydi. Konstitutsiya va protsessual tartibni buzgan holda, jumladan advokat huquqini tushuntirmay yoki sud sanksiyasisiz tintuv natijasida to‘plangan dalillar maqbul emas (yaroqsiz) deb e’tirof etiladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 29-moddasi 4-qismi, 31-moddasi va Oliy sud Plenumi 16-sonli qarorining 9–11-bandlari.",
            "plenum16:illegal_evidence",
        ),
        (
            "Sud jarayonida olib borilayotgan tilni bilmaydigan ishtirokchi tarjimon xizmati va ona tilida so‘zlash huquqidan foydalana oladimi?",
            [139, 4],
            "139-modda 2-qism va Plenum 16 qarorining 12-bandi sudda ona tilida so‘zlash va tarjimon orqali materiallar bilan tanishish huquqini kafolatlaydi.",
            "Ha, albatta. Sud ishlari yuritilayotgan tilni bilmaydigan shaxslar tarjimon orqali ish materiallari bilan to‘liq tanishish, sud ishlarida ishtirok etish hamda sudda o‘z ona tilida so‘zlash huquqiga egadirlar.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 139-moddasi 2-qismi va Oliy sud Plenumi 16-sonli qarorining 12-bandi.",
            "plenum16:court_language",
        ),
    ]
    items: list[dict[str, Any]] = []
    for idx, (q, gold, t, j, gid) in enumerate(plenum_qas):
        p = build_rag_prompt(
            q,
            articles,
            gold,
            INST_SITUATIONAL,
            code_notes=["Oliy sud Plenumi 16-sonli qarori: Konstitutsiya normalarini to'g'ridan-to'g'ri qo'llash."],
            distractor_first_prob=0.35,
        )
        items.append(make_example(f"plenum16_{idx}", gid, "oliy_sud_plenum16", p, t, j, q))
    return items

# Dynamic variations (Colloquial / Cyrillic / Formal wrappers) for generalization without duplicating exact phrases
COLLOQUIAL_WRAPPERS = [
    "{q}",
    "Iltimos tushuntirib bering: {q_lower}",
    "Amaliy savol: {q}",
]


def gen_logical_and_adversarial(articles: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    # 1. Include all structured scenarios + randomized noisy/Cyrillic paraphrases under SAME group_id (so train/val/ood stay group-isolated!)
    for idx, sc in enumerate(LOGICAL_SCENARIOS):
        q = sc["q"]
        q_low = q[0].lower() + q[1:] if q else q
        inst = INST_COMPOUND if sc["cat"] == "murakkab_kop_masala" else INST_SITUATIONAL
        p1 = build_rag_prompt(
            q,
            articles,
            sc["gold"],
            inst,
            code_notes=[sc["code"]] if sc["code"] else None,
            distractor_first_prob=0.40,
        )
        items.append(make_example(f"logic_{idx}_a", sc["group"], sc["cat"], p1, sc["t"], sc["j"], q))

        # Add colloquial or Latin/Cyrillic noisy variant in SAME group_id for input robustness
        if idx % 2 == 0:
            q2 = COLLOQUIAL_WRAPPERS[(idx + 1) % len(COLLOQUIAL_WRAPPERS)].format(q=q, q_lower=q_low)
            p2 = build_rag_prompt(
                q2,
                articles,
                sc["gold"],
                inst,
                code_notes=[sc["code"]] if sc["code"] else None,
                distractor_first_prob=0.50,
            )
            items.append(make_example(f"logic_{idx}_b", sc["group"], f"{sc['cat']}_variant", p2, sc["t"], sc["j"], q2))

    # 2. Programmatically generate diverse boundary age/duration matrix questions across unseen numeric values
    age_cases = [
        (16, "ovoz berish", 128, False, 18),
        (17, "saylovda ovoz berish", 128, False, 18),
        (19, "saylovda ovoz berish", 128, True, 18),
        (21, "Qonunchilik palatasiga deputat bo‘lib saylanish", 92, False, 25),
        (23, "Senat a’zosi bo‘lish", 92, False, 25),
        (27, "deputatlikka nomzod bo‘lish (7 yil muqim yashagan)", 92, True, 25),
        (31, "Prezidentlikka nomzod bo‘lish", 106, False, 35),
        (36, "Prezidentlikka nomzod bo‘lish (11 yil muqim yashagan)", 106, True, 35),
    ]
    for age, role, art_n, eligible, req_age in age_cases:
        q = f"O‘zbekiston fuqarosi {age} yoshda. U {role} huquqiga egami?"
        verdict = "Ha, egadir." if eligible else "Yo‘q, hozircha ega emas."
        cmp_sym = ">=" if eligible else "<"
        tahlil = f"Yosh tekshiruvi: {age} yosh {cmp_sym} {req_age} yosh minimal chegarasi ({art_n}-modda)."
        javob = (
            f"{verdict} Konstitutsiyaning {art_n}-moddasiga muvofiq ushbu huquq uchun kamida {req_age} yoshga to‘lgan bo‘lish talab etiladi "
            f"({age} yosh esa ushbu talabga {'mos keladi' if eligible else 'yetmaydi'}).\n\n"
            f"Huquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_n}-moddasi."
        )
        p = build_rag_prompt(q, articles, [art_n], INST_SITUATIONAL, distractor_first_prob=0.35)
        items.append(make_example(f"age_matrix_{age}_{art_n}", f"logic:age_{age}_{art_n}", "mantiqiy_chegara", p, tahlil, javob, q))

    det_hours = [18, 24, 38, 47, 49, 52, 68, 72]
    for hrs in det_hours:
        ok = hrs <= 48
        q = f"Fuqaro sud qarorisiz ichki ishlar bo‘limida {hrs} soat davomida ushlab turilibdi. Bu qonuniymi?"
        cmp_str = f"{hrs} <= 48" if ok else f"{hrs} > 48"
        tahlil = f"Muddat tekshiruvi: {cmp_str} soatlik konstitutsiyaviy chegara (27-modda 3-qism)."
        if ok:
            javob = (
                f"Sud qarorisiz ushlab turish muddati hali 48 soatdan oshmagan ({hrs} soat), biroq ushlash qonuniy asosga ega bo‘lishi, "
                f"shaxsga huquqlari darhol tushuntirilishi va advokat bilan ta’minlanishi shart. 48 soat tugashi bilan sud qarorisiz ozod qilinishi lozim.\n\n"
                f"Huquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 27-moddasi 3–4-qismlari va 29-moddasi."
            )
        else:
            javob = (
                f"Yo‘q, mutlaqo noqonuniy. Sudning qarorisiz shaxsni 48 soatdan ortiq ushlab turish taqiqlanadi; {hrs} soat ushlab turish "
                f"konstitutsiyaviy chegarani buzgan va shaxs darhol ozod qilinishi hamda noqonuniy harakat bo‘yicha shikoyat qilish huquqiga ega.\n\n"
                f"Huquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 27-moddasi 3-qismi va 55-moddasi."
            )
        p = build_rag_prompt(q, articles, [27, 29], INST_SITUATIONAL, distractor_first_prob=0.35)
        items.append(make_example(f"det_matrix_{hrs}", f"logic:det_{hrs}", "mantiqiy_chegara", p, tahlil, javob, q))

    # 3. Missing Constitution article rejections (>155) for various numbers
    for bogus in [156, 159, 162, 168, 175, 188, 200, 215]:
        q = f"O‘zbekiston Respublikasi Konstitutsiyasining {bogus}-moddasi mazmuni nima?"
        t = f"Tekshiruv: {bogus} > 155. Amaldagi Konstitutsiya 155 ta moddadan iborat bo‘lgani uchun {bogus}-modda mavjud emas."
        j = (
            f"O‘zbekiston Respublikasi Konstitutsiyasida {bogus}-modda mavjud emas. Amaldagi Konstitutsiya jami 6 ta bo‘lim, 27 ta bob va 155 ta moddadan iborat "
            f"(154–155-moddalar bilan yakunlanadi).\n\n"
            f"Huquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining Oltinchi bo‘limi 154–155-moddalari."
        )
        p = build_rag_prompt(q, articles, [154, 155], INST_FACTUAL, add_distractors=True)
        items.append(make_example(f"missing_{bogus}", f"trap:missing_{bogus}", "mavjud_emas_rad", p, t, j, q))

    # 4. Part & Band exact-citation precision drills + Cyrillic variants + distractor rejection
    for p_idx, (q, gold, t, j, gid) in enumerate(PART_BAND_SCENARIOS):
        d_pb: list[int] = []
        p = build_rag_prompt(q, articles, gold, INST_FACTUAL, distractor_first_prob=0.45, out_distractors=d_pb)
        t_clean = t + (f" Kontekstdagi {d_pb[0]}-modda ushbu masalaga oid emas." if d_pb else "")
        items.append(make_example(f"partband_{p_idx}", gid, "qism_band_aniqlik", p, t_clean, j, q))
        if p_idx % 2 == 1 or p_idx in (6, 7, 8):
            q_c = latin_to_cyrillic_uz(f"Aniq tushuntiring: {q[0].lower() + q[1:]}")
            p_c = build_rag_prompt(q_c, articles, gold, INST_FACTUAL, distractor_first_prob=0.45)
            items.append(make_example(f"partband_{p_idx}_cyr", gid, "qism_band_kirill", p_c, t, j, q_c))

    # 4b. Explicit false-year distractor rejection (e.g. "2026-yilda uy buzish" retrieves 151/15, must reject 151 and cite 47!)
    q_ev26 = "2026-yilda fuqaroning uy-joyini sud qarorisiz va kechiktirilgan to‘lov bilan buzib tashlashga yo‘l qo‘yiladimi?"
    p_ev26 = build_rag_prompt(
        q_ev26,
        articles,
        [47, 55],
        INST_SITUATIONAL,
        forced_distractors=[151],
        distractor_first_prob=1.0,
        code_notes=["Uy-joy kodeksi & FK: sud qarorisiz uydan chiqarish taqiqlanadi; kompensatsiya oldindan va teng qiymatda to'lanadi."],
    )
    items.append(
        make_example(
            "distractor_reject_151_47",
            "logic:eviction_without_compensation",
            "chalgituvchi_rad",
            p_ev26,
            "Kontekstda 2026-yil sababli keltirilgan 151-modda Markaziy bankka oid bo‘lib, uy-joy buzilishiga aloqador emas; savoldagi muammo faqat 47-modda 2–3-qism va 55-modda bilan hal qilinadi.",
            "Yo‘q, mutlaqo yo‘l qo‘yilmaydi. Hech kim sudning qarorisiz uy-joyidan mahrum etilishi mumkin emas, mulkdorga esa uy-joy qiymati va zararlar oldindan hamda teng qiymatda qoplanishi shart; kechiktirib to‘lash noqonuniy.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 47-moddasi 2–3-qismlari va 55-moddasi.",
            q_ev26,
        )
    )

    # 5. Combinatorial orthogonal 2-issue compound dilemmas (66 balanced pairs, zero single-code dominance)
    pair_idx = 0
    for i in range(len(COMPOUND_MODULES)):
        for j in range(i + 1, len(COMPOUND_MODULES)):
            m1, m2 = COMPOUND_MODULES[i], COMPOUND_MODULES[j]
            gid = f"comp_pair:{m1['key']}+{m2['key']}"
            q = (
                f"Bir vaqtning o‘zida ikki xil huquqiy holat yuz berdi: birinchidan, {m1['issue_q']}; "
                f"ikkinchidan, {m2['issue_q']}. Konstitutsiya va tegishli qonunchilik nuqtai nazaridan har ikkalasiga huquqiy baho bering."
            )
            t = f"Masala 1: {m1['t']}. Masala 2: {m2['t']}."
            j_ans = (
                f"Birinchidan, {m1['j']}. "
                f"Ikkinchidan, {m2['j']}.\n\n"
                f"Huquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {m1['cite']} hamda {m2['cite']}."
            )
            gold = list(dict.fromkeys([m1["art"], m2["art"]]))
            p = build_rag_prompt(
                q,
                articles,
                gold,
                INST_COMPOUND,
                code_notes=[m1["code"], m2["code"]],
                distractor_first_prob=0.35,
            )
            items.append(make_example(f"comp_pair_{pair_idx}", gid, "murakkab_kombinatsiya", p, t, j_ans, q))

            if pair_idx % 4 == 0:
                q_col = f"Amaliy vaziyatda ikkita muammo bor: {m1['issue_q']}, ustiga-ustak {m2['issue_q']}. Qonun bo‘yicha nima deyilgan?"
                p_col = build_rag_prompt(
                    q_col,
                    articles,
                    gold,
                    INST_COMPOUND,
                    code_notes=[m1["code"], m2["code"]],
                    distractor_first_prob=0.45,
                )
                items.append(make_example(f"comp_pair_{pair_idx}_col", gid, "murakkab_kombinatsiya", p_col, t, j_ans, q_col))
            pair_idx += 1

    return items


def word_tokens(s: str) -> set[str]:
    norm = normalize_query_uz(s).lower()
    return {w for w in re.findall(r"[a-z0-9']{3,}", norm) if w not in UZ_STOPWORDS}


def check_etalon_leakage(items: list[dict[str, Any]], etalon_qs: list[str]) -> tuple[list[dict[str, Any]], int]:
    """Filter out ANY item that matches or strongly overlaps any of the 40 etalon benchmark questions."""
    et_norms = [normalize_query_uz(q).lower() for q in etalon_qs]
    et_toks = [word_tokens(q) for q in etalon_qs]
    clean: list[dict[str, Any]] = []
    dropped = 0
    for item in items:
        q = item["question_raw"]
        qn = normalize_query_uz(q).lower()
        qt = word_tokens(q)
        leaked = False
        for en, et in zip(et_norms, et_toks):
            if qn == en or (len(qn) > 25 and (qn in en or en in qn)):
                leaked = True
                break
            if qt and et:
                jacc = len(qt & et) / len(qt | et)
                overlap = len(qt & et) / max(1, min(len(qt), len(et)))
                if jacc >= 0.55 or (overlap >= 0.78 and len(qt & et) >= 5):
                    leaked = True
                    break
        if leaked:
            dropped += 1
        else:
            clean.append(item)
    return clean, dropped


def split_by_group(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Deterministic stratified group split (~80% train, ~10% val, ~10% ood_test) with zero group overlap."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        groups.setdefault(it["group_id"], []).append(it)

    # Pin hard unseen multi-law & boundary groups into OOD test as well as random 10% across categories
    pinned_ood_prefixes = (
        "comp:detention_and_property",
        "comp:ecology_and_rally",
        "logic:age_consent_16_18_compound",
        "logic:emergency_dissolution_blocked",
        "logic:state_harm_compensation",
        "trap:missing_article_172",
        "trap:1992_senate_100",
    )
    train, val, ood = [], [], []
    for gid in sorted(groups.keys()):
        rows = groups[gid]
        if any(gid.startswith(p) for p in pinned_ood_prefixes):
            ood.extend(rows)
            continue
        h = int(hashlib.md5(gid.encode("utf-8")).hexdigest()[:8], 16) % 100
        if h < 10:
            ood.extend(rows)
        elif h < 20:
            val.extend(rows)
        else:
            train.extend(rows)

    RNG.shuffle(train)
    RNG.shuffle(val)
    RNG.shuffle(ood)
    return train, val, ood


def strip_internal_keys(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "id": r["id"],
            "group_id": r["group_id"],
            "category": r["category"],
            "question_raw": r["question_raw"],
            "prompt": r["prompt"],
            "completion": r["completion"],
        }
        for r in rows
    ]


def validate_outputs(train: list[dict[str, Any]], val: list[dict[str, Any]], ood: list[dict[str, Any]], etalon_qs: list[str]) -> dict[str, Any]:
    g_train = {r["group_id"] for r in train}
    g_val = {r["group_id"] for r in val}
    g_ood = {r["group_id"] for r in ood}
    assert not (g_train & g_val), "Group leak between train and val!"
    assert not (g_train & g_ood), "Group leak between train and ood!"
    assert not (g_val & g_ood), "Group leak between val and ood!"

    bad_placeholders = 0
    bad_truncations = 0
    dangling_re = re.compile(r"\b(?:ning|dagi|uchun|bilan|va|hamda|yoki|yoxud|bo‘lgan|bo'lgan|etib|qilib)\.\s*$", flags=re.I)
    for split_name, split_rows in [("train", train), ("val", val), ("ood", ood)]:
        for r in split_rows:
            ans = r["completion"][0]["content"]
            assert "<tahlil>" in ans and "</tahlil>" in ans, f"Missing <tahlil> in {r['id']}"
            assert "<javob>" in ans and "</javob>" in ans, f"Missing <javob> in {r['id']}"
            if "<Kodeks>" in ans or "<raqam>" in ans or "X-modda" in ans or "to'lmagan" in ans:
                bad_placeholders += 1
            body_before_basis = ans.split("<javob>")[-1].split("</javob>")[0].split("Huquqiy asos:")[0].strip()
            if body_before_basis and dangling_re.search(body_before_basis):
                bad_truncations += 1
    assert bad_placeholders == 0, f"Found {bad_placeholders} placeholder/typo defects in answers!"
    assert bad_truncations == 0, f"Found {bad_truncations} dangling sentence truncations in answers!"

    # Double check max similarity of train+val vs etalon and ood
    max_et_jacc = 0.0
    et_toks = [word_tokens(q) for q in etalon_qs]
    for r in train + val:
        qt = word_tokens(r["question_raw"])
        for et in et_toks:
            if qt and et:
                j = len(qt & et) / len(qt | et)
                if j > max_et_jacc:
                    max_et_jacc = j
    assert max_et_jacc < 0.55, f"Etalon leakage detected! max_jacc={max_et_jacc}"
    return {"max_etalon_jaccard": round(max_et_jacc, 4), "group_disjoint": True, "placeholder_defects": 0}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    articles = load_articles(conn)
    etalon_raw = json.loads(ETALON_PATH.read_text(encoding="utf-8"))
    etalon_qs = [x["question"] for x in etalon_raw]

    all_items: list[dict[str, Any]] = []
    all_items.extend(gen_constitution_core(articles, conn))
    all_items.extend(gen_book_commentary(articles))
    all_items.extend(gen_plenum_16(articles))
    all_items.extend(gen_codes_and_laws(articles))
    all_items.extend(gen_logical_and_adversarial(articles))
    conn.close()

    # Deduplicate exact normalized questions (keeping distinct Latin vs Cyrillic script queries separate)
    seen_q: set[tuple[str, bool]] = set()
    deduped: list[dict[str, Any]] = []
    for it in all_items:
        has_cyr = bool(re.search(r"[\u0400-\u04FF]", it["question_raw"]))
        qn = normalize_query_uz(it["question_raw"]).lower()
        key = (qn, has_cyr)
        if key in seen_q:
            continue
        seen_q.add(key)
        deduped.append(it)

    filtered, dropped_etalon = check_etalon_leakage(deduped, etalon_qs)
    train, val, ood = split_by_group(filtered)
    audit = validate_outputs(train, val, ood, etalon_qs)

    for name, rows in [("sft_v2_train.jsonl", train), ("sft_v2_val.jsonl", val), ("sft_v2_ood_test.jsonl", ood)]:
        with open(OUT_DIR / name, "w", encoding="utf-8") as f:
            for r in strip_internal_keys(rows):
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    cat_counts = Counter(r["category"] for r in filtered)
    stats = {
        "total_raw": len(all_items),
        "after_dedup": len(deduped),
        "dropped_for_etalon_overlap": dropped_etalon,
        "final_total": len(filtered),
        "train_count": len(train),
        "val_count": len(val),
        "ood_test_count": len(ood),
        "audit": audit,
        "categories": dict(cat_counts.most_common()),
    }
    (OUT_DIR / "sft_v2_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
