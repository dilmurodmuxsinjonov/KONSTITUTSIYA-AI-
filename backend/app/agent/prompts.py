"""Prompt builder matching SFT training format (<tahlil> -> <javob>) with strict token-budget guard."""

from __future__ import annotations

from app.knowledge.retriever import RetrievalResult

SYSTEM_PROMPT = (
    "Sen O‘zbekiston Respublikasi Konstitutsiyasi (2026-yil amaldagi rasmiy tahriri, "
    "lex.uz/-6445145, O‘RQ-1158 o‘zgartishlari bilan) bo‘yicha rasmiy huquqiy ekspert lokal AI agentsan.\n"
    "QAT’IY QOIDALAR:\n"
    "1. Faqat O‘zbek tilida (Lotin alifbosida), qisqa, tushunarli va aniq javob ber.\n"
    "2. FAQAT rasmiy Konstitutsiya matni va berilgan KONTEKSTga tayan; eski 1992-yilgi normalarni "
    "(128 modda, Prezident 5 yil, Senat 100 nafar, Hokim — Kengash raisi) yoki yo‘q ma’lumotni ASLO to‘qib chiqarma.\n"
    "3. Har bir javobda aniq modda raqamini (va iloji bo‘lsa qism/bandini) ko‘rsatish SHART.\n"
    "4. Javobni doimo <tahlil>...</tahlil> va <javob>...</javob> tuzilishida taqdim et."
)


def build_user_prompt(question: str, retrieval: RetrievalResult, max_context_chars: int = 5300) -> str:
    ctx_parts: list[str] = ["KONSTITUTSIYA KONTEKSTI (2026-yil amaldagi rasmiy tahrir):"]
    used_chars = len(ctx_parts[0])

    if retrieval.structural_summary:
        s_block = retrieval.structural_summary[:1800]
        ctx_parts.append(s_block)
        used_chars += len(s_block)

    # 1. Verified Constitution Articles (1..155) ALWAYS appear FIRST (Art. 15 Constitutional Primacy)
    is_section_lookup = "[SO'RALGAN BO'LIM ANIQ MA'LUMOTI]" in retrieval.structural_summary
    max_arts_for_prompt = 2 if is_section_lookup else 4
    notes_reserve = 1250 if retrieval.supplementary_notes else 0
    for idx, art in enumerate(retrieval.articles[:max_arts_for_prompt]):
        if idx >= 2 and art.score < 0.30:
            continue
        remaining = max_context_chars - used_chars - notes_reserve
        if remaining < 250:
            break
        per_art_cap = 450 if is_section_lookup else (950 if idx == 0 else (750 if idx == 1 else 520))
        cap = min(per_art_cap, remaining - 140)
        amend_tag = f"\n[2026 O‘RQ-1158 O‘ZGARTISH]: {art.amendments[0]}" if art.amendments else ""
        snip_block = ""
        if art.matched_snippets and len(art.full_text) > cap:
            snip_block = "[ENG MOS QISM/BANDLAR]:\n" + "\n".join(art.matched_snippets[:2]) + "\n\n[MODDA BOSHI]:\n"
        elif art.matched_snippets:
            snip_block = "[KALIT BAND]:\n" + art.matched_snippets[0] + "\n"
        body = art.full_text if len(art.full_text) <= cap else art.full_text[:cap].rsplit(" ", 1)[0] + "..."
        block = f"[{art.section_title} | {art.chapter_title} | {art.article_number}-modda]\n{snip_block}{body}{amend_tag}"
        ctx_parts.append(block)
        used_chars += len(block)

    # 2. Supplementary Code / Law / Facts Matrix context placed AFTER Constitution articles
    if retrieval.supplementary_notes:
        notes_block = "YORDAMCHI KODEKS VA QONUN NORMALARI:\n" + "\n".join(retrieval.supplementary_notes[:4])
        ctx_parts.append(notes_block[:1550])
        used_chars += len(ctx_parts[-1])

    q_display = retrieval.query_normalized if retrieval.query_normalized else question.strip()
    if retrieval.clause_count >= 2 and retrieval.question_type == "situational_logical":
        instruction = (
            "(Ko‘rsatma: Savolda bir nechta huquqiy masala bor! "
            "Avval <tahlil> ichida FAQAT 1–2 qisqa jumla bilan shartlarni aniqla. "
            "So‘ng <javob> ichida moddalar matnini so‘zma-so‘z ko‘chirmasdan, qisqa va ravon O‘zbek tilida har bir masalaga aniq xulosa hamda HAR BIR tegishli Konstitutsiya va Kodeks moddasini raqamlari bilan ko‘rsat; oxirida bitta 'Huquqiy asos: ...' qatorini yoz.)"
        )
    elif retrieval.question_type == "situational_logical":
        instruction = (
            "(Ko‘rsatma: Bu vaziyatli/mantiqiy savol! "
            "Avval <tahlil> ichida FAQAT 1–2 qisqa jumla bilan yosh/muddat/shartlarni ('to‘lmagan' vs 'to‘lgan') KONTEKST bilan solishtir. "
            "So‘ng <javob> ichida modda matnini ko‘chirmasdan, avval aniq huquqiy xulosa va amaliy qadamlarni qisqa/ravon yoz, HAR BIR Konstitutsiya va Kodeks moddasini alohida ko‘rsat; oxirida bitta 'Huquqiy asos: ...' qatorini yoz.)"
        )
    else:
        instruction = (
            "(Ko‘rsatma: Savol matnini qayta yozma va moddani to‘liq ko‘chirma! "
            "Avval <tahlil> ichida 1-2 gap bilan qaysi modda va raqam mos kelishini tekshir, "
            "so‘ng <javob> ichida 2–3 ta aniq gap bilan javob va oxirida 'Huquqiy asos: <raqam>-modda' ni yoz.)"
        )

    ctx_parts.append(f"\nSAVOL: {q_display}\n{instruction}")
    return "\n\n".join(ctx_parts)
