"""Prompt builder matching SFT training format (<tahlil> -> <javob>) with strict token-budget guard."""

from __future__ import annotations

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
    "1. Faqat ravon, adabiy O‘zbek tilida (Lotin alifbosida) javob ber; inglizcha izoh yoki <tahlil> tegi YOZMA.\n"
    "2. Savolni qismlarga ajrat: agar savolda 2–4 ta sub-savol yoki huquq so‘ralgan bo‘lsa (masalan: mehnat, tibbiy yordam, "
    "atrof-muhit va ta’lim; yoki aybsizlik prezumpsiyasi va advokat; yoki mulk shakllari va kompensatsiya), "
    "HAR BIRINI alohida raqamlangan bandda aniq modda raqami bilan to‘liq yorit — birortasini tashlab ketma.\n"
    "3. FAQAT berilgan KONTEKSTga tayan; mantiqiy shartlarni (tasdiq va inkorni, masalan 'qayta ma'qullansa' vs 'rad etilsa', "
    "Senatning 60 kunlik ko‘rib chiqishi vs Prezident e’tirozini 2/3 ovoz bilan yengib 14 kun ichida imzolashni) ASLO teskari talqin qilma.\n"
    "4. Eski 1992-yilgi normalarni (128 modda, Prezident 5 yil, Senat 100 nafar) yoki kontekstda yo‘q modda/organni "
    "(masalan 'Konstitutsiyaviy komissiya') ASLO to‘qib chiqarma.\n"
    "5. Agar O‘RQ-1158 Qonuni yoki tarmoq kodeksidan modda keltirsang, doimo hujjat nomi bilan yoz "
    "(masalan: 'O‘RQ-1158 Qonunining 5-moddasi'), Konstitutsiya moddalarini esa oxirida 'Huquqiy asos: <faqat Konstitutsiya moddalari>' ko‘rinishida yakunla."
)


def build_user_prompt(
    question: str,
    retrieval: RetrievalResult,
    max_context_chars: int = 7800,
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
    max_arts_for_prompt = 2 if is_section_lookup else 5
    notes_reserve = 1900 if retrieval.supplementary_notes else 0
    top_score = retrieval.articles[0].score if retrieval.articles else 0.0
    for idx, art in enumerate(retrieval.articles[:max_arts_for_prompt]):
        # Use relative RRF ratio so relevant boundary/secondary articles aren't silently dropped
        if idx >= 2 and top_score > 0 and art.score < max(0.020, top_score * 0.14):
            continue
        remaining = max_context_chars - used_chars - notes_reserve
        if remaining < 250:
            break
        per_art_cap = 550 if is_section_lookup else (2650 if idx == 0 else (1600 if idx == 1 else (1000 if idx == 2 else 750)))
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
        ctx_parts.append(notes_block[:2400])
        used_chars += len(ctx_parts[-1])

    q_display = retrieval.query_normalized if retrieval.query_normalized else question.strip()
    if direct_mode:
        instruction = (
            "(Ko‘rsatma: Savolni takrorlama, <tahlil> tegi yozma! Savoldagi HAR BIR sub-savol va huquqni alohida bandda aniq modda raqami, "
            "muddat (48 soat, 14 kun, 60 kun), ovoz nisbati (2/3) va huquqiy oqibat bilan to‘liq ochib ber; shart/inkorni teskari talqin qilma. "
            "O‘RQ-1158/kodeks moddalarini hujjat nomi bilan yoz ('O‘RQ-1158 Qonunining 8-moddasi'), oxirida esa faqat Konstitutsiya moddalari bilan 'Huquqiy asos: ...' deb yakunla.)"
        )
    elif retrieval.clause_count >= 2 and retrieval.question_type == "situational_logical":
        instruction = (
            "(Ko‘rsatma: Savolda bir nechta huquqiy masala bor! Savolni takrorlama va 'qonunda belgilangan' deb umumiy gap yozma. "
            "Avval <tahlil> ichida har bir masalaga mos modda va qismlarni aniqla. "
            "So‘ng <javob> ichida SAVOLNING HAR BIR QISMIGA alohida band bilan aniq me’yor, muddat, ovoz nisbati (2/3, 14 kun, 48 soat), ro‘yxat va huquqiy oqibatlarni to‘liq tushuntir, oxirida barcha Konstitutsiya va Kodeks moddalarini 'Huquqiy asos: ...' ko‘rinishida yoz.)"
        )
    elif retrieval.question_type == "situational_logical":
        instruction = (
            "(Ko‘rsatma: Vaziyatli savol! Savol matnini takrorlama va quruq umumiy xulosa bilan cheklanma. "
            "Avval <tahlil> ichida shaxs holati, muddati, ovoz nisbati yoki huquqiy shartini KONTEKST va YORDAMCHI KODEKS bilan solishtir. "
            "So‘ng <javob> ichida savolning barcha qismlariga to‘liq, mantiqiy izchil amaliy javob (aniq me’yorlar, istisnolar va oqibatlar bilan) yoz va oxirida 'Huquqiy asos: ...' deb ko‘rsat.)"
        )
    else:
        instruction = (
            "(Ko‘rsatma: Savol matnini qayta yozma va 'konstitutsiyada belgilangan' kabi umumiy gap bilan cheklanma! "
            "Avval <tahlil> ichida mos modda va bandlarni tekshir, so‘ng <javob> ichida savoldagi BARCHA qismlar bo‘yicha aniq faktlar, muddatlar, ovoz nisbatlari (masalan 2/3, 14 kun), ro‘yxatlar va huquqiy oqibatlarni to‘liq yoritib yoz, oxirida 'Huquqiy asos: <raqam>-modda' ni ko‘rsat.)"
        )

    ctx_parts.append(f"\nSAVOL: {q_display}\n{instruction}")
    return "\n\n".join(ctx_parts)
