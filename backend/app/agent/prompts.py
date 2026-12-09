"""Prompt builder matching SFT training format (<tahlil> -> <javob>) with strict token-budget guard."""

from __future__ import annotations

import math
import re

from app.knowledge.retriever import RetrievalResult

SYSTEM_PROMPT = (
    "Sen O‘zbekiston Respublikasi Konstitutsiyasi (2026-yil amaldagi rasmiy tahriri, "
    "lex.uz/-6445145, O‘RQ-1158 o‘zgartishlari bilan) bo‘yicha rasmiy huquqiy ekspert lokal AI agentsan.\n"
    "QAT’IY QOIDALAR:\n"
    "1. Faqat O‘zbek tilida (Lotin alifbosida), to‘liq, mantiqiy izchil, aniq va tushunarli javob ber. "
    "Savolning BARCHA qismlariga javob ber; quruq umumiy gap yozma va kontekstda yo‘q organlarni to‘qib chiqarma.\n"
    "2. FAQAT rasmiy Konstitutsiya matni va berilgan KONTEKSTga tayan; eski 1992-yilgi normalarni "
    "(128 modda, Prezident 5 yil, Senat 100 nafar, Hokim — Kengash raisi) yoki yo‘q ma’lumotni ASLO to‘qib chiqarma.\n"
    "3. Har bir javobda aniq modda raqamini (va iloji bo‘lsa qism/bandini) ko‘rsatish SHART.\n"
    "4. Javobni doimo <tahlil>...</tahlil> va <javob>...</javob> tuzilishida taqdim et."
)

DIRECT_SYSTEM_PROMPT = (
    "Sen O‘zbekiston Respublikasi Konstitutsiyasi (2026-yil amaldagi rasmiy tahriri, "
    "lex.uz/-6445145, O‘RQ-1158 o‘zgartishlari bilan) bo‘yicha oliy toifali huquqiy ekspert lokal AI agentsan.\n"
    "QAT’IY QOIDALAR:\n"
    "1. Faqat ravon, adabiy O‘zbek tilida (Lotin alifbosida) lo‘nda, aniq va to‘liq javob ber; inglizcha izoh yoki <tahlil> tegi YOZMA.\n"
    "2. Savolni qismlarga ajrat: har bir sub-savol, subyekt va tamoyilga alohida bandda (2–3 jumlada) KONTEKSTdagi aniq modda raqami bilan javob ber "
    "(agar savolda qonun hujjati shakli — oddiy qonun, idoraviy hujjat yoki Konstitutsiyaviy Qonun — so‘ralgan bo‘lsa, uni ham bahola; Konstitutsiyaning o‘z moddalarini 'konstitutsiyaviy qonun' deb atama).\n"
    "3. FAQAT berilgan KONTEKSTga tayan; kontekstda yo‘q muddat, ovoz nisbati, modda yoki tashqi kodeks/qonunni "
    "(so‘ralmagan bo‘lsa) ASLO qo‘shma! "
    "Har bir bandda: (a) FAQAT o‘z mazmuniga mos modda va aniq band raqamini (masalan 24-band vs 24¹-band) bog‘la; "
    "(b) agar savol 'butunlay ozod etiladimi', 'oddiy qonun bilan o‘zgartirish mumkinmi' yoki '...hollardan tashqari taqiqlanadi' kabi istisno/tuzoqli bo‘lsa, "
    "shart va taqiqlarni teskari talqin qilma (istisno hollar ruxsat etilishini, dalilga zid harakatni esa ikkilanmasdan 'Konstitutsiyaga zid / Mumkin emas' deb yoz); "
    "(c) moddaning barcha muddat, miqdor, shart va davlat majburiyati qismlarini aniq ko‘rsat; "
    "(d) agar KONTEKSTdagi moddalarda vakolatli organ yoki hal qilish tartibi ko‘rsatilgan bo‘lsa, aslo 'tartib ko‘rsatilmagan' deb yozma — o‘sha moddani bog‘la.\n"
    "4. Eski 1992-yilgi normalarni (128 modda, Prezident 5 yil, Senat 100 nafar) hech qachon to‘g‘ri deb keltirma; "
    "agar savolda 1992-yilgi eski modda aytilsa, amaldagi (2023/2026) tahrirda qaysi moddaga o‘tganini aniq taqqoslab ko‘rsat.\n"
    "5. Boshqa qonun yoki kodeks moddasini doimo o‘z hujjati nomi bilan yoz; oxirida faqat Konstitutsiya moddalari bilan "
    "'Huquqiy asos: ...' deb yakunla."
)


def extract_required_issues(question: str) -> list[str]:
    """Decompose an Uzbek legal query into distinct mandatory sub-questions/issues (up to 6)."""
    q_clean = re.sub(r"\s+", " ", question.strip())
    if not q_clean:
        return []
    # Split on sentence boundaries (? or .) while avoiding abbreviations/numbers
    parts = [p.strip() for p in re.split(r"(?<=[?;])\s+|(?<=[a-zA-Zа-яА-Яo‘g‘ʻʼ'\)])\.\s+", q_clean) if len(p.strip()) >= 16]
    if len(parts) == 1:
        # Check if a single long sentence lists 3+ topics before "baho bering" / "aniqlang" / "tushuntiring"
        m_tail = re.search(
            r"^(.+?)\s+(?:masalalariga|kafolatlarni|holatlarga|harakatlarga)?\s*(?:alohida\s+)?(?:konstitutsiyaviy\s+|huquqiy\s+)?(?:baho bering|baholang|tushuntiring|aniqlang)\.?$",
            parts[0],
            flags=re.I,
        )
        if m_tail:
            items = [x.strip() for x in re.split(r",\s+|\s+(?:hamda|va)\s+", m_tail.group(1)) if len(x.strip()) >= 12]
            if len(items) >= 3:
                return items[:6]
        return parts
    # Filter pure meta-prompt instructions if concrete fact/question sentences exist
    # Keep up to 6 distinct clauses, skipping redundant summary-only tail if >6
    if len(parts) > 6:
        parts = parts[:6]
    return parts


def _build_numeric_helper(question: str) -> str:
    """Compute exact constitutional fraction thresholds when a question gives member & vote counts."""
    lines: list[str] = []
    seen: set[tuple[int, int]] = set()
    pat = re.compile(
        r"(\d{2,3})\s+(?:nafar\s+)?(?:deputat|senator|a['‘’ʼ]?zo)\w*(?:\s+\w+){0,3}?\s+(\d{1,3})\s*(?:nafar|ta|ovoz)",
        flags=re.I,
    )
    for m in pat.finditer(question):
        total = int(m.group(1))
        votes = int(m.group(2))
        if total < 10 or votes > total or (total, votes) in seen:
            continue
        seen.add((total, votes))
        one_third = math.ceil(total / 3)
        strict_maj = (total // 2) + 1
        two_thirds = math.ceil((total * 2) / 3)
        cmp_1_3 = ">=" if votes >= one_third else "<"
        cmp_maj = ">=" if votes >= strict_maj else "<"
        cmp_2_3 = ">=" if votes >= two_thirds else "<"
        lines.append(
            f"- Jami {total} nafardan {votes} ta: 1/3 = {one_third} ({votes} {cmp_1_3} {one_third}), "
            f"yarmidan ko‘pi = {strict_maj} ({votes} {cmp_maj} {strict_maj}), "
            f"2/3 = {two_thirds} ({votes} {cmp_2_3} {two_thirds})."
        )
    if not lines:
        return ""
    return "RAQAMLI HISOB YORDAMI (aniq arifmetika):\n" + "\n".join(lines[:3])


def build_user_prompt(
    question: str,
    retrieval: RetrievalResult,
    max_context_chars: int = 9200,
    direct_mode: bool = False,
) -> str:
    ctx_parts: list[str] = ["KONSTITUTSIYA KONTEKSTI (2026-yil amaldagi rasmiy tahrir):"]
    used_chars = len(ctx_parts[0])

    if retrieval.structural_summary:
        s_block = retrieval.structural_summary[:1400]
        ctx_parts.append(s_block)
        used_chars += len(s_block)

    # 1. Verified Constitution Articles (1..155) ALWAYS appear FIRST (Art. 15 Constitutional Primacy)
    is_section_lookup = "[SO'RALGAN BO'LIM ANIQ MA'LUMOTI]" in retrieval.structural_summary
    max_arts_for_prompt = 2 if is_section_lookup else min(len(retrieval.articles), 7)
    low_q = (retrieval.query_normalized or question).lower()
    asks_external = bool(
        re.search(
            r"\b(?:kodeks\w*|qonun(?:i|ida|iga|idan|ining|lar\w*)?|mjtk|jpk|fpk|ipk|jik|msiyutk|plenum|1158|moliya markaz\w*)\b",
            low_q,
        )
    )
    filtered_notes = []
    for n in retrieval.supplementary_notes:
        if asks_external or n.startswith(
            ("[KONSTITUTSIYAVIY ASOS]", "[QONUNIY CHEKLOV", "[KODEKS QIYOSIY", "[HUQUQIY IYERARXIYA]", "[Aniq Norma]", "[Toshkent xalqaro moliya markazi", "[Oʻzbekiston Respublikasining Konstitutsiyasi toʻgʻrisida")
        ):
            filtered_notes.append(n)
    notes_reserve = 1800 if filtered_notes else 0
    top_score = retrieval.articles[0].score if retrieval.articles else 0.0
    for idx, art in enumerate(retrieval.articles[:max_arts_for_prompt]):
        # Use relative RRF ratio so relevant boundary/secondary articles aren't silently dropped
        if idx >= 2 and top_score > 0 and art.score < max(0.018, top_score * 0.12):
            continue
        remaining = max_context_chars - used_chars - notes_reserve
        if remaining < 250:
            break
        per_art_cap = (
            550
            if is_section_lookup
            else (6400 if idx == 0 else (3000 if idx == 1 else (2200 if idx == 2 else (1200 if idx < 5 else 800))))
        )
        cap = min(per_art_cap, remaining - 140)
        amend_tag = f"\n[2026 O‘RQ-1158 O‘ZGARTISH]: {art.amendments[0]}" if art.amendments else ""
        snip_block = ""
        if art.matched_snippets and len(art.full_text) > cap:
            snip_block = "[ENG MOS QISM/BANDLAR]:\n" + "\n".join(art.matched_snippets[:3]) + "\n\n[MODDA BOSHI]:\n"
        body = art.full_text if len(art.full_text) <= cap else art.full_text[:cap].rsplit(" ", 1)[0] + "..."
        block = f"[{art.section_title} | {art.chapter_title} | {art.article_number}-modda]\n{snip_block}{body}{amend_tag}"
        ctx_parts.append(block)
        used_chars += len(block)

    # 2. Supplementary Code / Law / Facts Matrix context placed AFTER Constitution articles
    if filtered_notes:
        notes_block = "YORDAMCHI KODEKS VA QONUN NORMALARI:\n" + "\n".join(filtered_notes[:4])
        ctx_parts.append(notes_block[:2200])
        used_chars += len(ctx_parts[-1])

    num_helper = _build_numeric_helper(question)
    if num_helper:
        ctx_parts.append(num_helper)

    req_issues = extract_required_issues(question)
    q_display = retrieval.query_normalized if retrieval.query_normalized else question.strip()
    if direct_mode:
        instruction = (
            "(Ko‘rsatma: Savolni takrorlama, ASLO <tahlil> yoki <javob> tegi yozma! Lo‘nda, aniq va to‘liq javob ber: savoldagi HAR BIR sub-savol yoki huquqni "
            "alohida qisqa bandda (2–3 jumlada) KONTEKSTdagi aniq modda raqami bilan yorit; barcha konstitutsiyaviy muddat, miqdor, shart va istisnolarni aniq keltir. "
            "Qolip chiziqchalar yozma va kontekstda yo‘q raqam, muddat yoki tashqi kodeksni qo‘shma! Dalilga zid harakatni qat'iy bahola. "
            "Oxirida faqat 'Huquqiy asos: <Konstitutsiya moddalari>' deb yakunla.)"
        )
    elif len(req_issues) >= 2 or retrieval.clause_count >= 2 or retrieval.question_type == "situational_logical" or len(q_display) >= 220:
        instruction = (
            "(Ko‘rsatma: SAVOL MATNINI TAKRORLAMA va savol gaplarini ko‘chirib yozma — bu javob hisoblanmaydi! "
            "Avval <tahlil> ichida savoldagi har bir huquqiy masala ({n_iss} ta qism) uchun KONSTITUTSIYA KONTEKSTIdan aniq modda, qism/band, muddat va istisnoni top; RAQAMLI HISOB YORDAMI bo‘lsa shundan foydalan. "
            "So‘ng <javob> ichida HAR BIR masalaga raqamlangan bandlarda (1), 2), ...) to‘liq huquqiy tahlil yoz: aniq modda qoidasi -> faktlarga tatbiqi (qonuniy/noqonuniy, yetarli/yetarli emas) -> istisno/oqibat. "
            "Agar savolda 1992-yilgi eski xato fikr bo‘lsa, uni rad etib amaldagi 2023/2026 normalarini to‘liq keltir. "
            "KONTEKSTda yo‘q modda raqamini yoki so‘ralmagan kodeksni qo‘shma; oxirida 'Huquqiy asos: ...' bilan yakunla.)"
        ).replace("{n_iss}", str(max(2, len(req_issues))))
    else:
        instruction = (
            "(Ko‘rsatma: Savol matnini qayta yozma va 'konstitutsiyada belgilangan' kabi umumiy gap bilan cheklanma! "
            "Avval <tahlil> ichida mos modda, qism/band va shartlarni tekshir, so‘ng <javob> ichida savoldagi BARCHA qismlar bo‘yicha aniq faktlar, muddatlar, ovoz nisbatlari, ro‘yxatlar va huquqiy oqibatlarni to‘liq yoritib yoz. "
            "KONTEKSTda yo‘q moddani yoki so‘ralmagan kodeksni qo‘shma! Oxirida faqat qo‘llangan moddalarni 'Huquqiy asos: <raqam>-modda' ko‘rinishida ko‘rsat.)"
        )

    ctx_parts.append(f"\nSAVOL: {q_display}\n{instruction}")
    return "\n\n".join(ctx_parts)
