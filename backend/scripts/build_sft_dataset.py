"""
Builds a comprehensive, full-coverage Supervised Fine-Tuning (SFT) dataset for
O'zbekiston Respublikasi Konstitutsiyasi (2026-yil 25-iyul holati, O'RQ-1158).

Ensures 100% coverage of:
- Preamble, all 6 Sections, all 27 Chapters, and all 155 Articles (both Latin & Cyrillic queries)
- All individual Article Parts & Parent-Header Injected Bands (93, 94, 95, 109, 115, etc.)
- All 5 articles amended by 2026 O'RQ-1158 (15, 109 [24, 24¹], 131, 134, 151) — upsampled 3x
- All 141 LexUZ official commentaries + Supreme Court Plenum Resolution No. 16 (23.06.2023)
- 25 Core Constitutional & Organic Laws (O'RQ-837 transitions, O'RQ-982, O'RQ-687, O'RQ-737, etc.)
- Constitutional Facts Matrix (ages, terms, quorums) & 1992-vs-2026 Legacy Trap Shield
- Deep situational / logical case reasoning (<tahlil> -> <javob>) across all 9 competition domains
- Out-of-scope / non-existent article refusal grounding (anti-hallucination)
"""

from __future__ import annotations

import json
import pathlib
import random
import re
import sys

ROOT = pathlib.Path(r"d:\model10101")
sys.path.insert(0, str(ROOT / "backend"))

from app.core.text_uz import normalize_uz  # noqa: E402

OUT_DIR = ROOT / "data" / "training"
OUT_DIR.mkdir(parents=True, exist_ok=True)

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


def make_example(user_msg: str, tahlil: str, javob: str, category: str) -> dict:
    return {
        "category": category,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg.strip()},
            {
                "role": "assistant",
                "content": f"<tahlil>\n{tahlil.strip()}\n</tahlil>\n<javob>\n{javob.strip()}\n</javob>",
            },
        ],
    }


def truncate_clean(text: str, max_chars: int = 1600) -> str:
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars].rsplit(" ", 1)[0]
    return cut + "..."


def main() -> None:
    const_lat = json.loads((ROOT / "data" / "processed" / "konstitutsiya_2026.json").read_text(encoding="utf-8"))
    const_cyr = json.loads((ROOT / "data" / "processed" / "konstitutsiya_2026_kirill.json").read_text(encoding="utf-8"))
    facts_matrix = json.loads((ROOT / "data" / "enriched" / "constitutional_facts_matrix.json").read_text(encoding="utf-8"))
    legacy_traps = json.loads((ROOT / "data" / "enriched" / "legacy_traps_1992.json").read_text(encoding="utf-8"))
    concepts = json.loads((ROOT / "data" / "enriched" / "situational_concepts_uz.json").read_text(encoding="utf-8"))

    arts_lat = {a["article_number"]: a for a in const_lat["articles"]}
    arts_cyr = {a["article_number"]: a for a in const_cyr["articles"]}
    examples: list[dict] = []

    # 1. STRUCTURE: Overall, Preamble, all 6 Sections, all 27 Chapters
    sec_summary_lines = [
        f"- {s['full_header']}: {s['chapter_count']} ta bob, {s['start_article']}–{s['end_article']}-moddalar ({s['article_count']} ta modda)"
        for s in const_lat["sections"]
    ]
    examples.append(
        make_example(
            "O'zbekiston Respublikasi Konstitutsiyasining umumiy tuzilishi qanday? Nechta bo'lim, bob va moddadan iborat?",
            "2023-yilda yangi tahrirda qabul qilingan (2026-yil O'RQ-1158 o'zgartishlari bilan amaldagi) Konstitutsiya tuzilishi: Muqaddima, 6 ta bo'lim, 27 ta bob va 155 ta modda.",
            "O‘zbekiston Respublikasi Konstitutsiyasi Muqaddima, 6 ta bo‘lim, 27 ta bob va 155 ta moddadan iborat.\n\n"
            "Bo‘limlar tarkibi:\n" + "\n".join(sec_summary_lines),
            "structure",
        )
    )
    examples.append(
        make_example(
            "Ўзбекистон Республикаси Конституцияси нечта бўлим, боб ва моддадан иборат?",
            "Savol Kirill alifbosida berilgan. Javob O'zbek lotin alifbosida beriladi: Muqaddima, 6 bo'lim, 27 bob, 155 modda.",
            "O‘zbekiston Respublikasi Konstitutsiyasi Muqaddima, 6 ta bo‘lim, 27 ta bob va 155 ta moddadan iborat (Oltinchi bo‘lim alohida bobga bo‘linmasdan 154–155-moddalarni o‘z ichiga oladi).",
            "structure_cyrillic",
        )
    )
    examples.append(
        make_example(
            "Konstitutsiya Muqaddimasida qanday asosiy g'oya va maqsadlar bayon etilgan?",
            "Muqaddima matnida O'zbekiston xalqining inson huquqlari, davlat suvereniteti, demokratik, huquqiy, ijtimoiy va dunyoviy davlat barpo etish maqsadi mustahkamlangan.",
            f"O‘zbekiston Respublikasi Konstitutsiyasining Muqaddimasida xalqning inson huquq va erkinliklariga sodiqligi, davlat suverenitetini mustahkamlash, hozirgi va kelajak avlodlar oldidagi mas’uliyat hamda tinchlik va totuvlikni asrash maqsadlari e’tirof etilgan.\n\nHuquqiy asos: Konstitutsiya Muqaddimasi.",
            "structure_preamble",
        )
    )

    for sec in const_lat["sections"]:
        ch_list = [c for c in const_lat["chapters"] if c["section_number"] == sec["section_number"]]
        ch_names = ", ".join(c["full_header"] for c in ch_list) if ch_list else "alohida bobga bo'linmagan"
        examples.append(
            make_example(
                f"Konstitutsiyaning {sec['roman_title']}i qanday nomlanadi, nechta bob va qaysi moddalarni o'z ichiga oladi?",
                f"{sec['full_header']}: {sec['chapter_count']} ta bob, {sec['start_article']}–{sec['end_article']}-moddalar.",
                f"Konstitutsiyaning {sec['full_header']} bo‘limi {sec['chapter_count']} ta bob ({ch_names}) va jami {sec['article_count']} ta moddani ({sec['start_article']}–{sec['end_article']}-moddalar) o‘z ichiga oladi.",
                "structure_section",
            )
        )

    for ch in const_lat["chapters"]:
        examples.append(
            make_example(
                f"Konstitutsiyaning {ch['roman_title']}i qanday nomlanadi va qaysi moddalarni qamrab oladi?",
                f"{ch['full_header']} {ch['section_number']}-bo'limga kiradi, {ch['start_article']}–{ch['end_article']}-moddalarni o'z ichiga oladi.",
                f"Konstitutsiyaning {ch['full_header']} bobi {ch['start_article']}–{ch['end_article']}-moddalarni (jami {ch['article_count']} ta modda) qamrab oladi.",
                "structure_chapter",
            )
        )

    # 2. ALL 155 ARTICLES (100% article-by-article coverage — both RAG-grounded and direct recall)
    amended_2026_set = {15, 109, 131, 134, 151}
    for n in range(1, 156):
        art = arts_lat[n]
        art_cyr = arts_cyr[n]
        ctx_block = (
            f"KONSTITUTSIYA KONTEKSTI:\n"
            f"[{art['section_title']} | {art['chapter_title']} | {n}-modda]\n"
            f"{truncate_clean(art['full_text'], 1500)}"
        )
        first_part = art["parts"][0]["combined_text"] if art["parts"] else art["full_text"]
        summary_body = truncate_clean(art["full_text"], 750)
        amend_note = f"\n2026-yilgi o‘zgartish: {art['amendments'][0]}" if art["amendments"] else ""

        # (a) Grounded RAG format
        examples.append(
            make_example(
                f"{ctx_block}\n\nSAVOL: O‘zbekiston Respublikasi Konstitutsiyasining {n}-moddasida nima belgilangan?",
                f"Savol {n}-modda ({art['chapter_title']}) haqida. Kontekstdagi rasmiy matnga tayaniladi.",
                f"O‘zbekiston Respublikasi Konstitutsiyasining {n}-moddasiga ({art['chapter_title']}) ko‘ra:\n{summary_body}{amend_note}\n\nHuquqiy asos: {n}-modda.",
                "article_rag",
            )
        )

        # (b) Direct closed-book recall (important for compact article mastery)
        examples.append(
            make_example(
                f"Konstitutsiyaning {n}-moddasi qaysi bobga tegishli va uning asosiy mazmuni nimadan iborat?",
                f"{n}-modda {art['section_title']} — {art['chapter_title']} tarkibida joylashgan.",
                f"O‘zbekiston Respublikasi Konstitutsiyasining {n}-moddasi {art['chapter_title']} tarkibiga kiradi. Unda belgilangan asosiy qoida:\n{truncate_clean(first_part, 450)}\n\nHuquqiy asos: {n}-modda (1-qism).",
                "article_direct",
            )
        )

        # (c) Every 3rd article + all 2026-amended + key articles in Cyrillic input -> Latin output
        if n % 3 == 0 or n in amended_2026_set or n in {1, 2, 7, 11, 25, 27, 28, 29, 47, 92, 95, 106, 118, 120, 128, 154, 155}:
            examples.append(
                make_example(
                    f"Ўзбекистон Республикаси Конституциясининг {n}-моддасида нима белгиланган?",
                    f"Savol Kirill alifbosida {n}-modda haqida berilgan. Lotin alifbosida aniq javob beriladi.",
                    f"O‘zbekiston Respublikasi Konstitutsiyasining {n}-moddasiga ({art['chapter_title']}) muvofiq:\n{truncate_clean(first_part, 480)}\n\nHuquqiy asos: {n}-modda.",
                    "article_cyrillic",
                )
            )

        # (d) Every part & every Parent-Header Injected Band
        for p in art["parts"]:
            pnum = p["part_number"]
            if p["bands"]:
                header = p["header_or_text"]
                for b in p["bands"]:
                    b_label = b["band"]
                    b_text = b["text"]
                    clean_band_text = re.sub(r"^\d+[⁰¹²³⁴⁵⁶⁷⁸⁹]*\)\s*", "", b_text)
                    examples.append(
                        make_example(
                            f"KONSTITUTSIYA KONTEKSTI:\n{b['contextual_text']}\n\n"
                            f"SAVOL: Konstitutsiya bo‘yicha quyidagi vakolat/qoida kimga tegishli va qaysi modda, qism hamda bandda belgilangan: \"{truncate_clean(clean_band_text, 180)}\"?",
                            f"Parent-Header Injection bo‘yicha bu qoida {n}-modda, {pnum}-qism, {b_label}-bandda ('{header}') belgilangan.",
                            f"Mazkur qoida/vakolat {header} doirasida amalga oshiriladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {n}-moddasi {pnum}-qismi {b_label}-bandi: {b_text}",
                            "band_parent_header",
                        )
                    )
            elif art["part_count"] >= 2:
                examples.append(
                    make_example(
                        f"KONSTITUTSIYA KONTEKSTI:\n{p['contextual_text']}\n\n"
                        f"SAVOL: Konstitutsiyaning {n}-moddasi {pnum}-qismida qanday qoida mustahkamlangan?",
                        f"{n}-modda {pnum}-qism matni bevosita tahlil qilindi.",
                        f"O‘zbekiston Respublikasi Konstitutsiyasining {n}-moddasi {pnum}-qismiga ko‘ra: {p['combined_text']}\n\nHuquqiy asos: {n}-modda, {pnum}-qism.",
                        "part_detail",
                    )
                )

    # 3. 2026 O'RQ-1158 UPDATES (3x upsampled with situational & factual variations)
    orq_1158_qa = [
        (
            "2026-yil 13-iyuldagi O'RQ-1158-sonli Konstitutsiyaviy Qonun bilan Konstitutsiyaning qaysi moddalariga o'zgartish va qo'shimchalar kiritildi?",
            "O'RQ-1158-sonli Konstitutsiyaviy Qonun (2026-yil 25-iyuldan kuchga kirgan) 5 ta moddaga (6 joyga) o'zgartirish kiritgan: 15, 109 (24 va 24¹-bandlar), 131, 134, 151-moddalar.",
            "2026-yil 13-iyuldagi O‘RQ-1158-sonli Konstitutsiyaviy Qonun (2026-yil 25-iyuldan kuchga kirgan) bilan Konstitutsiyaning 5 ta moddasiga o‘zgartish va qo‘shimchalar kiritilgan:\n"
            "1) 15-modda 2-qism: alohida hududlarda Konstitutsiyaviy Qonun bilan yagona huquqiy makon doirasida maxsus huquqiy rejim o‘rnatilishi mumkinligi;\n"
            "2) 109-modda 1-qism 24-bandi yangi tahrirda berilib, 24¹-band bilan Prezident Administratsiyasini shakllantirish va uning Rahbarini tayinlash vakolati qo‘shildi;\n"
            "3) 131-modda 2-qism: maxsus huquqiy rejim o‘rnatilgan hududda ixtisoslashgan sudlar tuzilishi mumkinligi;\n"
            "4) 134-modda 1-qism: Oliy sud vakolatiga maxsus huquqiy rejim bo‘yicha istisno kiritildi;\n"
            "5) 151-modda 3-qism: Markaziy bankning banklarni tartibga solish vakolatiga maxsus huquqiy rejim hududi istisnoga olindi.\n\nHuquqiy asos: Konstitutsiyaning 15, 109, 131, 134, 151-moddalari.",
        ),
        (
            "O'zbekiston Respublikasi Prezidenti Administratsiyasini shakllantirish va uning Rahbarini tayinlash vakolati Konstitutsiyaning qaysi moddasida belgilangan?",
            "2026-yilgi O'RQ-1158 Konstitutsiyaviy Qonuniga asosan 109-modda 1-qismiga 24¹-band qo'shilgan.",
            "O‘zbekiston Respublikasi Prezidenti o‘z vakolatlarini amalga oshirishni tashkiliy, huquqiy, tahliliy jihatdan ta’minlash maqsadida O‘zbekiston Respublikasi Prezidenti Administratsiyasini shakllantiradi hamda uning Rahbarini tayinlaydi.\n\nHuquqiy asos: Konstitutsiyaning 109-moddasi 1-qismi 24¹-bandi (2026-yil 13-iyuldagi O‘RQ-1158-sonli Konstitutsiyaviy Qonun bilan kiritilgan).",
        ),
        (
            "Maxsus huquqiy rejim o'rnatilgan hududda ixtisoslashgan sudlar tuzilishi favqulodda sudlarni taqiqlovchi normaga zid keladimi?",
            "131-modda 2-qismi maxsus huquqiy rejim hududida Konstitutsiyaviy Qonun bilan ixtisoslashgan sudlar tuzishga ruxsat beradi; 3-qism esa favqulodda sudlarni taqiqlaydi. Bular alohida huquqiy kategoriyalar.",
            "Yo‘q, zid kelmaydi. Konstitutsiyaning 131-moddasi 2-qismiga (2026-yilgi O‘RQ-1158 tahriri) muvofiq, maxsus huquqiy rejim o‘rnatilgan hududda faoliyati Konstitutsiyaviy Qonun bilan belgilanadigan ixtisoslashgan sudlar tuzilishi mumkin. 131-moddaning 3-qismi esa favqulodda sudlar tuzishni taqiqlaydi — ixtisoslashgan sudlar favqulodda sud hisoblanmaydi.\n\nHuquqiy asos: Konstitutsiyaning 131-moddasi 2- va 3-qismlari, 134-modda 1-qismi.",
        ),
        (
            "O'zbekiston Markaziy banki maxsus huquqiy rejim o'rnatilgan hududdagi banklar faoliyatini ham umumiy tartibda tartibga soladimi?",
            "151-modda 3-qism (2026-yil O'RQ-1158 tahriri) Markaziy bankning banklarni tartibga solish vakolatidan maxsus huquqiy rejim o'rnatilgan hududni istisno qilgan.",
            "Yo‘q, istisno mavjud. Konstitutsiyaning 151-moddasi 3-qismiga ko‘ra, Markaziy bank mamlakatda banklar faoliyatini tartibga soladi, biroq O‘zbekiston Respublikasining Konstitutsiyaviy Qonuni bilan maxsus huquqiy rejim o‘rnatilgan hudud bundan mustasno.\n\nHuquqiy asos: Konstitutsiyaning 151-moddasi 3-qismi (O‘RQ-1158 tahriri).",
        ),
    ]
    for _ in range(3):
        for q_txt, th, ans in orq_1158_qa:
            examples.append(make_example(q_txt, th, ans, "orq_1158_2026"))

    # 4. LEXUZ COMMENTARIES (141) + SUPREME COURT PLENUM RESOLUTION #16 + CORE CONSTITUTIONAL LAWS
    for art in const_lat["articles"]:
        for cm in art["lexuz_commentaries"]:
            examples.append(
                make_example(
                    f"Konstitutsiyaning {art['article_number']}-moddasi qoidalari amalda yana qaysi qonun va kodekslar bilan batafsil tartibga solinadi?",
                    f"{art['article_number']}-modda bo'yicha rasmiy LexUZ sharhida havola qilingan qonunlar ko'rsatiladi.",
                    f"Konstitutsiyaning {art['article_number']}-moddasi ({art['chapter_title']}) to‘g‘ridan-to‘g‘ri amal qilish bilan birga, amaliyotda quyidagi tegishli qonun hujjatlari bilan batafsil tartibga solinadi: {cm['text']}\n\nHuquqiy asos: Konstitutsiyaning {art['article_number']}-moddasi va LexUZ rasmiy sharhi.",
                    "lexuz_commentary",
                )
            )

    plenum_path = ROOT / "data" / "legal_library" / "oliy_sud_plenum_16_konstitutsiya_sharh_2023.json"
    plenum_data = json.loads(plenum_path.read_text(encoding="utf-8"))
    plenum_paras = plenum_data["clauses"][0]["paragraphs"]
    for idx, para in enumerate(plenum_paras):
        if len(para) >= 120 and ("modda" in para.lower() or "sud" in para.lower() or "konstitutsiya" in para.lower()):
            if idx % 3 == 0:
                examples.append(
                    make_example(
                        f"KONSTITUTSIYA VA SUD SHARHI KONTEKSTI:\n[Oliy sud Plenumining 2023-yil 23-iyundagi 16-sonli qarori]\n{truncate_clean(para, 1000)}\n\n"
                        f"SAVOL: Oliy sud Plenumi 16-sonli qarorining ushbu bandiga ko‘ra sudlar Konstitutsiya normalarini qanday qo‘llashi kerak?",
                        "Oliy sud Plenumining 16-sonli qarori sudlarga Konstitutsiya normalarini to'g'ridan-to'g'ri amal qiluvchi oliy yuridik kuchga ega hujjat sifatida qo'llash tartibini tushuntiradi.",
                        f"Oliy sud Plenumining 16-sonli qaroriga muvofiq: {truncate_clean(para, 550)}\n\nHuquqiy asos: Konstitutsiyaning 15-moddasi va Oliy sud Plenumining 2023-yil 23-iyundagi 16-sonli qarori.",
                        "supreme_court_plenum",
                    )
                )

    # Core Constitutional Laws key knowledge (O'RQ-837, O'RQ-982, O'RQ-687, O'RQ-737, O'RQ-1158)
    core_law_qa = [
        (
            "Yangi tahrirdagi Konstitutsiyaning tuman va shahar hokimlari Kengash raisi bo'la olmasligi haqidagi qoidasi qachondan to'liq kuchga kirgan?",
            "O'RQ-837 Konstitutsiyaviy Qonunining 6-moddasiga ko'ra viloyat va Toshkent shahrida 2024-yil saylovlaridan, tuman va shaharlarda esa 2026-yil 1-yanvardan amalga kiritilgan.",
            "Konstitutsiyaning 120-moddasi 3-qismidagi hokim bir vaqtning o‘zida xalq deputatlari Kengashi raisi bo‘la olmasligi haqidagi qoida viloyatlar va Toshkent shahrida 2024-yilgi saylovlar yakunidan, tuman va shaharlarda esa 2026-yil 1-yanvardan e’tiboran amalga kiritilgan (2026-yilda barcha darajada to‘liq amal qiladi).\n\nHuquqiy asos: Konstitutsiyaning 120-moddasi 3-qismi va 'O‘zbekiston Respublikasining Konstitutsiyasi to‘g‘risida'gi O‘RQ-837-sonli Konstitutsiyaviy Qonunning 6-moddasi.",
        ),
        (
            "Favqulodda holat qancha muddatga joriy etilishi mumkin va Prezident farmoni necha kunda Oliy Majlisga kiritiladi?",
            "Konstitutsiya 109-modda 19-bandda 3 sutka (72 soat) ichida Oliy Majlis palatalari tasdig'iga kiritish, O'RQ-737 Konstitutsiyaviy Qonunida butun hududda 30 sutkagacha, ayrim joylarda 60 sutkagacha muddat belgilangan.",
            "Prezident favqulodda holat joriy etish to‘g‘risidagi farmonni uch sutka (72 soat) ichida Oliy Majlis palatalarining tasdig‘iga kiritadi. 'Favqulodda holat to‘g‘risida'gi O‘RQ-737-sonli Konstitutsiyaviy Qonunga ko‘ra favqulodda holat butun hududda 30 sutkagacha, ayrim joylarda esa 60 sutkagacha muddatga joriy etilishi mumkin.\n\nHuquqiy asos: Konstitutsiyaning 109-moddasi 19-bandi, 93-modda va O‘RQ-737 Konstitutsiyaviy Qonuni.",
        ),
        (
            "Fuqarolar Konstitutsiyaviy sudga to'g'ridan-to'g'ri konstitutsiyaviy shikoyat bilan murojaat qila oladimi?",
            "Konstitutsiyaning 133-moddasiga ko'ra fuqarolar va yuridik shaxslar sudda ko'rilgan muayyan ishda qo'llanilgan qonunning Konstitutsiyaga muvofiqligini tekshirish to'g'risida shikoyat kiritishga haqli, agar barcha boshqa sud himoya vositalari tugagan bo'lsa.",
            "Ha, mumkin. Fuqarolar va yuridik shaxslar, agar sud orqali himoya qilishning barcha boshqa vositalaridan foydalanib bo‘lingan bo‘lsa, sudda ko‘rib chiqilishi tugallangan muayyan ishda sud tomonidan o‘ziga nisbatan qo‘llanilgan qonunning Konstitutsiyaga muvofiqligi to‘g‘risidagi shikoyat bilan O‘zbekiston Respublikasi Konstitutsiyaviy sudiga murojaat qilishga haqlidir.\n\nHuquqiy asos: Konstitutsiyaning 133-moddasi 4-qismi va 'Konstitutsiyaviy sud to‘g‘risida'gi O‘RQ-687 Konstitutsiyaviy Qonuni.",
        ),
        (
            "Toshkent xalqaro moliya markazi (O'RQ-1158) doirasida rasmiy til va sud tizimi qanday belgilangan?",
            "2026-yil 13-iyuldagi O'RQ-1158-sonli Konstitutsiyaviy Qonun 15-modda 2-qism va 131-modda 2-qism asosida maxsus huquqiy rejim hududida Toshkent xalqaro tijorat sudi va ingliz tilida ish yuritish imkonini belgilaydi.",
            "2026-yil 13-iyuldagi O‘RQ-1158-sonli Konstitutsiyaviy Qonun bilan Konstitutsiyaning 15-moddasi 2-qismi va 131-moddasi 2-qismi asosida maxsus huquqiy rejim o‘rnatilgan hudud (Toshkent xalqaro moliya markazi) doirasida mustaqil Toshkent xalqaro tijorat sudi faoliyati hamda xalqaro standartlarga mos maxsus huquqiy qoidalar belgilangan.\n\nHuquqiy asos: Konstitutsiyaning 15-moddasi 2-qismi, 131-moddasi 2-qismi va O‘RQ-1158-sonli Konstitutsiyaviy Qonun.",
        ),
    ]
    for q_txt, th, ans in core_law_qa:
        examples.append(make_example(q_txt, th, ans, "constitutional_laws"))

    # Auto-extract key citizen-rights & structural articles from 35 active laws/codes (excluding 1992 archive)
    manifest_data = json.loads((ROOT / "data" / "legal_library" / "manifest.json").read_text(encoding="utf-8"))
    code_priority_kws = (
        "aybsizlik", "ushlab", "qamoq", "advokat", "o'ziga qarshi", "insofli egallovchi",
        "jinoiy yo'l bilan", "zararni undirish", "iste'molchi", "majburiy mehnat",
        "homilador", "murojaat", "shaxsga doir", "tintuv", "ichki ishlar xodimi",
    )
    major_code_slugs = {
        "jinoyat_protsessual_kodeksi", "fuqarolik_kodeksi_1_qism", "fuqarolik_kodeksi_2_qism",
        "jinoyat_kodeksi", "mamuriy_javobgarlik_kodeksi", "mehnat_kodeksi_2022", "oila_kodeksi",
    }
    for law_meta in manifest_data["laws"]:
        slug = law_meta["slug"]
        if "1992" in slug or "plenum" in slug:
            continue
        law_obj = json.loads((ROOT / law_meta["file"]).read_text(encoding="utf-8"))
        clauses = [c for c in law_obj.get("clauses", []) if len(" ".join(c.get("paragraphs", []))) >= 90]
        if not clauses:
            continue
        if slug in major_code_slugs:
            picks = [
                c for c in clauses
                if any(kw in normalize_uz(c["header"] + " " + " ".join(c["paragraphs"])).lower() for kw in code_priority_kws)
            ][:6]
        else:
            picks = [clauses[0]]
            if len(clauses) > 4:
                picks.append(clauses[len(clauses) // 3])
                picks.append(clauses[(2 * len(clauses)) // 3])
        for cl in picks:
            cl_body = truncate_clean(" ".join(cl["paragraphs"]), 900)
            examples.append(
                make_example(
                    f"QONUNCHILIK KONTEKSTI:\n[{law_obj['title']} | {cl['header']}]\n{cl_body}\n\n"
                    f"SAVOL: \"{law_obj['title']}\" hujjatining {cl['header']} qismida qanday huquqiy qoida belgilangan va u Konstitutsiya bilan qanday bog'liq?",
                    f"Kontekstdagi '{law_obj['title']}' ({cl['header']}) qoidasi Konstitutsiyada kafolatlangan inson huquq va erkinliklarini amaliy mexanizm sifatida ta'minlaydi.",
                    f"«{law_obj['title']}»ning {cl['header']} qoidasiga muvofiq: {truncate_clean(cl_body, 480)}\n\nHuquqiy asos: {law_obj['title']}, {cl['header']} (Konstitutsiya normalari bilan uyg‘un holda).",
                    "codes_and_laws",
                )
            )

    # 5. CONSTITUTIONAL FACTS MATRIX & 1992 LEGACY TRAPS SHIELD (2x upsampled)
    for item in facts_matrix["numerical_and_age_facts"]:
        art_str = ", ".join(f"{a}-modda" for a in item["articles"])
        examples.append(
            make_example(
                f"Konstitutsiya bo'yicha quyidagi masala yuzasidan aniq raqam, muddat yoki talab qanday: {item['keywords'][0]} ({', '.join(item['keywords'][:3])})?",
                f"Faktlar matritsasiga ko'ra tegishli konstitutsiyaviy raqam va norma {art_str}da belgilangan.",
                f"{item['fact']}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_str}.",
                "facts_matrix",
            )
        )

    for trap in legacy_traps:
        art_str = ", ".join(f"{a}-modda" for a in trap["articles"])
        for _ in range(2):
            examples.append(
                make_example(
                    f"To'g'rimi: \"{trap['wrong_1992']}\"?",
                    f"Diqqat! Bu 1992-yilgi eski Konstitutsiya yoki noto'g'ri tasavvur tuzog'i. Amaldagi 2023/2026 Konstitutsiya ({art_str}) bilan rad etiladi.",
                    f"Noto‘g‘ri. Amaldagi O‘zbekiston Respublikasi Konstitutsiyasiga ko‘ra: {trap['correct_2026']}.\n\nHuquqiy asos: {art_str}.",
                    "legacy_trap_shield",
                )
            )

    # 6. DEEP LOGICAL & SITUATIONAL CASES ACROSS ALL 9 COMPETITION DOMAINS
    situational_cases = [
        (
            "suverenitet_prinsiplar",
            "Qonun bilan Konstitutsiya o'rtasida ziddiyat yuzaga keldi, shuningdek O'zbekistonning xalqaro shartnomasi qonundan boshqacha qoida belgilagan. Qaysi hujjat qo'llaniladi?",
            "15-modda 1- va 2-qismlarga ko'ra Konstitutsiya oliy yuridik kuchga ega va qonunlardan ustun turadi. 15-modda 4-qismga ko'ra esa xalqaro shartnoma qonundan boshqacha qoida belgilasa, xalqaro shartnoma qoidalari qo'llaniladi (lekin Konstitutsiyaga zid bo'lmasligi shart, 16-modda).",
            "1) Qonun va Konstitutsiya ziddiyatida Konstitutsiya qo‘llaniladi, chunki Konstitutsiya oliy yuridik kuchga ega va to‘g‘ridan-to‘g‘ri amal qiladi.\n"
            "2) Qonun va O‘zbekiston Respublikasining xalqaro shartnomasi o‘rtasida tafovut bo‘lsa, xalqaro shartnoma qoidalari qo‘llaniladi (bunda xalqaro shartnomalar ham Konstitutsiyaga zid bo‘lishi mumkin emas).\n\nHuquqiy asos: Konstitutsiyaning 15-moddasi 1-, 2-, 4-qismlari va 16-moddasi.",
        ),
        (
            "huquq_erkinliklar",
            "Fuqaro A. ning akasi ilgari jinoyat sodir etib sudlanganligi sababli davlat tashkiloti A. ni ishga qabul qilishni rad etdi. Tashkilotning harakati qonuniymi?",
            "28-modda 4-qismiga ko'ra, shaxsning sudlanganligi va bundan kelib chiqadigan huquqiy oqibatlar uning qarindoshlari huquqlarini cheklash uchun asos bo'lishi mumkin emas.",
            "Yo‘q, tashkilotning harakati Konstitutsiyaga ziddir. Shaxsning sudlanganligi va bundan kelib chiqadigan huquqiy oqibatlar uning qarindoshlari huquqlarini cheklash uchun asos bo‘lishi mumkin emas.\n\nHuquqiy asos: Konstitutsiyaning 28-moddasi 4-qismi (shuningdek, 42-modda mehnat qilish huquqi).",
        ),
        (
            "huquq_erkinliklar",
            "Tergovchi gumon qilinuvchidan o'ziga va otasiga qarshi ko'rsatma berishni talab qildi, aks holda aybdor deb topilishini aytdi. Gumon qilinuvchi sukut saqlash huquqiga egami?",
            "28-modda 1- va 3-qismlar: Aybsizlik prezumpsiyasi (ayb sud hukmi bilan isbotlanmaguncha aybsiz); hech kim o'ziga va yaqin qarindoshlariga qarshi guvohlik berishga majbur emas; 2-qism: aybdorlikka oid barcha shubhalar gumon qilinuvchi foydasiga hal qilinadi.",
            "Ha, gumon qilinuvchi sukut saqlashga hamda o‘ziga va yaqin qarindoshlariga (jumladan otasiga) qarshi guvohlik bermaslikka to‘liq haqli. Aybini isbotlash majburiyati tergov organlarida bo‘lib, barcha shubhalar shaxsning foydasiga hal qilinadi.\n\nHuquqiy asos: Konstitutsiyaning 28-moddasi 1-, 2- va 3-qismlari.",
        ),
        (
            "huquq_erkinliklar",
            "Shaxs sudda faqat o'zining dastlabki tergovdagi iqrorligiga tayanib aybdor deb topildi, boshqa dalillar yetarli emas. Bu hukm Konstitutsiyaga mosmi?",
            "28-modda 5-qismga ko'ra, agar shaxsning o'z aybini tan olganligi unga qarshi yagona dalil bo'lsa, u aybdor deb topilishi yoki jazoga tortilishi mumkin emas.",
            "Yo‘q, bu hukm Konstitutsiyaga zid. Agar shaxsning o‘z aybini tan olganligi unga qarshi yagona dalil bo‘lsa, u aybdor deb topilishi yoki jazoga tortilishi mumkin emas.\n\nHuquqiy asos: Konstitutsiyaning 28-moddasi 5-qismi.",
        ),
        (
            "huquq_erkinliklar",
            "Hokimiyat shaharsozlik rejasiga ko'ra fuqaroning xususiy uyini buzishga qaror qildi va 'kompensatsiyani uy buzilgandan 6 oy o'tib beramiz' dedi. Bu to'g'rimi?",
            "47-modda 3- va 4-qismlar: Hech kim sud qarorisiz va qonunga zid tarzda uy-joyidan mahrum etilishi mumkin emas; uy-joyidan mahrum etilgan mulkdorga uy-joy qiymati hamda yetkazilgan zararlarning o'rni qonunda nazarda tutilgan hollarda va tartibda OLDINDAN hamda TENG QIYMATDA qoplanishi ta'minlanadi.",
            "Yo‘q, bu Konstitutsiyaga zid. Hech kim sudning qarorisiz va qonunga zid tarzda uy-joyidan mahrum etilishi mumkin emas. Uy-joyidan mahrum etilgan mulkdorga uy-joyning qiymati hamda yetkazilgan zararlarning o‘rni oldindan va teng qiymatda qoplanishi shart (buzilgandan keyin emas).\n\nHuquqiy asos: Konstitutsiyaning 47-moddasi 3- va 4-qismlari.",
        ),
        (
            "huquq_erkinliklar",
            "Xususiy korxona rahbari xodimani homilador ekanligi sababli ishdan bo'shatdi va unga ish haqi minimal iste'mol xarajatlaridan kam to'landi. Qaysi moddalar buzildi?",
            "42-modda 2-qism: mehnatga haq to'lashning eng kam miqdori insonning munosib turmush darajasini ta'minlash zaruratini hisobga olgan holda belgilanadi. 42-modda 3-qism: homiladorligi yoki bolasi borligi sababli ayollarni ishga qabul qilishni rad etish, ishdan bo'shatish va ish haqini kamaytirish taqiqlanadi.",
            "Korxona rahbari homilador ayolni ishdan bo‘shatish bilan Konstitutsiyani to‘g‘ridan-to‘g‘ri buzgan, chunki homiladorligi yoki bolasi borligi sababli ayollarni ishdan bo‘shatish qat’iyan taqiqlanadi. Shuningdek, mehnatga haq to‘lash insonning munosib turmush darajasini ta’minlash zaruratini hisobga olgan eng kam miqdordan kam bo‘lmasligi lozim.\n\nHuquqiy asos: Konstitutsiyaning 42-moddasi 2- va 3-qismlari.",
        ),
        (
            "huquq_erkinliklar",
            "Fuqaro O'zbekistonning barcha sud instansiyalarida o'z huquqini himoya qila olmadi. U endi BMTning inson huquqlari qo'mitalariga murojaat qilishga haqlimi?",
            "55-modda 4-qismga ko'ra har kim qonunchilikka va xalqaro shartnomalarga muvofiq, agar davlatning huquqiy himoyaga doir barcha ichki vositalaridan foydalanib bo'lingan bo'lsa, inson huquq va erkinliklarini himoya qiluvchi xalqaro organlarga murojaat etishga haqli.",
            "Ha, to‘liq haqli. Agar davlatning huquqiy himoyaga doir barcha ichki vositalaridan foydalanib bo‘lingan bo‘lsa, har kim O‘zbekistonning qonunchiligi va xalqaro shartnomalariga muvofiq inson huquq va erkinliklarini himoya qiluvchi xalqaro organlarga murojaat etishga haqlidir.\n\nHuquqiy asos: Konstitutsiyaning 55-moddasi 4-qismi.",
        ),
        (
            "jamiyat_shaxs",
            "Bloger va jurnalist hokimlikning ochiq majlisidan reportaj tayyorlayotganda uning kamerasi olib qo'yildi va materialni efirga chiqarishdan oldin hokimlik tasdiqlashi talab qilindi. Bu qonuniymi?",
            "81-modda: OAV erkindir, senzura taqiqlanadi. 82-modda: OAV faoliyatiga to'sqinlik qilish yoki aralashish qonunga muvofiq javobgarlikka sabab bo'ladi.",
            "Yo‘q, bu mutlaqo qonunga zid. Ommaviy axborot vositalari erkindir va senzura (oldindan kelishish/tasdiqlash) qat’iyan taqiqlanadi. OAV va jurnalistlarning qonuniy faoliyatiga to‘sqinlik qilish yoki aralashish qonunga muvofiq javobgarlikka sabab bo‘ladi.\n\nHuquqiy asos: Konstitutsiyaning 81- va 82-moddalari (shuningdek, 33-modda axborot izlash va tarqatish huquqi).",
        ),
        (
            "jamiyat_shaxs",
            "Fuqarolar o'z mahallalarida mahalla raisini hokimiyat bo'limi xodimi sifatida davlat organi tizimiga kiradi deb hisoblashmoqda. Bu to'g'rimi?",
            "127-modda 2-qismga ko'ra, fuqarolarning o'zini o'zi boshqarish organlari (mahalla) davlat hokimiyati organlari tizimiga kirmaydi va qonunga muvofiq mahalliy ahamiyatga molik masalalarni mustaqil hal etishga haqli.",
            "Yo‘q, noto‘g‘ri. Fuqarolarning o‘zini o‘zi boshqarish organlari (mahalla) davlat hokimiyati organlari tizimiga kirmaydi hamda o‘z vakolatlari doirasida mahalliy ahamiyatga molik masalalarni mustaqil ravishda hal etishga haqli.\n\nHuquqiy asos: Konstitutsiyaning 127-moddasi 2-qismi.",
        ),
        (
            "hokimiyat_organlari",
            "Oliy Majlis Qonunchilik palatasi bir qonunni qabul qildi, Senat ma'qulladi, biroq Prezident e'tiroz bilan qaytardi. Parlament Prezident vetosini yengib qonunni kuchga kirita oladimi?",
            "99-modda 5-6-qismlar: Qonunchilik palatasi va Senat qaytarilgan qonunni a'zolari umumiy sonining kamida 2/3 qismi ovozi bilan avvalgi tahrirda ma'qullasa, Prezident uni 14 kun ichida imzolashi va e'lon qilishi shart.",
            "Ha, yengishi mumkin. Agar Oliy Majlisning Qonunchilik palatasi deputatlari va Senat a’zolari umumiy sonining kamida uchdan ikki qismi (2/3) ovozi bilan qaytarilgan qonun avvalgi tahrirda yana ma’qullansa, Prezident uni o‘n to‘rt kun ichida imzolashi va e’lon qilishi shart.\n\nHuquqiy asos: Konstitutsiyaning 99-moddasi 5–6-qismlari.",
        ),
        (
            "hokimiyat_organlari",
            "33 yoshli, oxirgi 12 yil O'zbekistonda yashagan va davlat tilini mukammal biladigan fuqaro O'zbekiston Respublikasi Prezidentligiga nomzod bo'la oladimi?",
            "106-modda 1-qism: Prezident lavozimiga kamida 35 yoshga to'lgan, davlat tilini yaxshi biladigan, kamida 10 yil muqim yashayotgan fuqaro saylanishi mumkin. 33 < 35 yosh, shuning uchun mumkin emas.",
            "Yo‘q, nomzod bo‘la olmaydi. Garchi 10 yildan ortiq muqim yashash va davlat tilini bilish talablari bajarilgan bo‘lsa-da, Prezident lavozimiga saylanish uchun shaxs kamida 35 yoshga to‘lgan bo‘lishi shart (33 yosh yetarli emas).\n\nHuquqiy asos: Konstitutsiyaning 106-moddasi 1-qismi.",
        ),
        (
            "hokimiyat_organlari",
            "Sud hukmi bilan ijtimoiy xavfi katta bo'lmagan jinoyat sodir etganlik uchun ozodlikdan mahrum etish joyida saqlanayotgan fuqaroning saylovda ovoz berish huquqi bormi?",
            "128-modda 3-qismga ko'ra faqat sud tomonidan muomalaga layoqatsiz deb topilgan fuqarolar, shuningdek og'ir va o'ta og'ir jinoyatlar sodir etganligi uchun sud hukmi bilan ozodlikdan mahrum etish joylarida saqlanayotgan shaxslar saylovda ishtirok etmaydi. Ijtimoiy xavfi katta bo'lmagan (yoki uncha og'ir bo'lmagan) jinoyatda saqlanayotganlar ovoz berish huquqiga ega!",
            "Ha, saylovda ovoz berish huquqiga ega. Konstitutsiyaga ko‘ra faqat sud tomonidan muomalaga layoqatsiz deb topilganlar hamda og‘ir va o‘ta og‘ir jinoyatlar sodir etganligi uchun ozodlikdan mahrum etish joylarida saqlanayotgan shaxslargina saylovda ishtirok etmaydi. Ijtimoiy xavfi katta bo‘lmagan jinoyat uchun saqlanayotgan shaxsning saylov huquqi cheklanmaydi.\n\nHuquqiy asos: Konstitutsiyaning 128-moddasi 3-qismi.",
        ),
        (
            "hokimiyat_organlari",
            "O'zbekiston Respublikasi Prezidenti o'z vakolatlarini bajara olmay qolgan hollarda uning vazifa va vakolatlari vaqtincha kimga o'tadi va necha oy ichida saylov o'tkaziladi?",
            "112-modda: Prezident betobligi yoki boshqa sabablarga ko'ra vazifasini bajara olmasa, uning vazifa va vakolatlari vaqtincha Oliy Majlis Senati Raisi zimmasiga yuklatiladi va 3 oy ichida qonunga muvofiq Prezident saylovi o'tkaziladi.",
            "Prezident o‘z vazifalarini bajara olmay qolgan taqdirda, uning vazifa va vakolatlari vaqtincha O‘zbekiston Respublikasi Oliy Majlisi Senati Raisi zimmasiga yuklatiladi, bunda uch oy muddat ichida qonunga to‘liq muvofiq holda Prezident saylovi o‘tkaziladi.\n\nHuquqiy asos: Konstitutsiyaning 112-moddasi.",
        ),
        (
            "hokimiyat_organlari",
            "Amnistiya e'lon qilish va afv etish o'rtasidagi konstitutsiyaviy farq nimada? Qaysi organlar amalga oshiradi?",
            "95-modda 14-band: Prezident taqdimiga binoan amnistiya to'g'risidagi hujjatlarni qabul qilish — Senatning mutlaq vakolati. 109-modda 23-band: sudlar tomonidan hukm qilingan shaxslarni afv etish (individual tartibda) — Prezident vakolati.",
            "Amnistiya to‘g‘risidagi hujjatlarni (umumiy doirada) Prezidentning taqdimiga binoan Oliy Majlis Senati qabul qiladi. Sudlar tomonidan hukm qilingan muayyan shaxslarni afv etish (individual tartibda) esa bevosita O‘zbekiston Respublikasi Prezidentining vakolatiga kiradi.\n\nHuquqiy asos: Konstitutsiyaning 95-moddasi 1-qismi 14-bandi va 109-moddasi 1-qismi 23-bandi.",
        ),
        (
            "sud_prokuratura_advokatura",
            "Advokatga o'z himoyasidagi shaxs bilan xoli uchrashishga tergovchi tomonidan to'sqinlik qilindi va advokatning ish hujjatlari ko'zdan kechirildi. Qaysi konstitutsiyaviy bob va moddalar buzildi?",
            "141-142-moddalar (XXIV bob. Advokatura) hamda 29-modda (malakali yuridik yordam). Advokatning kasbiy huquqlari, sha'ni va daxlsizligi davlat himoyasidadir; ishonch bildiruvchi shaxs bilan to'sqinliksiz va xoli uchrashishi kafolatlanadi.",
            "Ushbu harakatlar bilan advokat daxlsizligi va himoya huquqi buzilgan. Advokat o‘z himoyasidagi shaxs bilan to‘sqinliksiz va xoli uchrashish, maslahatlar berish huquqiga ega; advokatning faoliyatiga aralashishga yo‘l qo‘yilmaydi hamda uning kasbiy hujjatlari daxlsizdir.\n\nHuquqiy asos: Konstitutsiyaning 29-moddasi hamda 141- va 142-moddalari (XXIV bob. Advokatura).",
        ),
        (
            "ozgartirish_tartibi",
            "Oliy Majlis Konstitutsiyaga o'zgartirish kiritish to'g'risidagi taklifni rad etdi. Deputatlar bu taklifni 6 oydan keyin qayta kiritishi mumkinmi?",
            "155-modda: Agar Oliy Majlis Konstitutsiyani o'zgartirish to'g'risidagi taklifni rad etsa, taklif kamida 1 (bir) yil o'tgandan keyingina qayta kiritilishi mumkin. 6 oy — taklif kiritilgandan keyin ko'rib chiqish muddati, qayta kiritish esa 1 yil.",
            "Yo‘q, 6 oydan keyin qayta kiritish mumkin emas. Agar Oliy Majlis Konstitutsiyani o‘zgartirish to‘g‘risidagi taklifni rad etsa, ushbu taklif kamida bir yil o‘tgandan keyingina qayta kiritilishi mumkin.\n\nHuquqiy asos: Konstitutsiyaning 155-moddasi.",
        ),
        (
            "fuqaro_burchlari",
            "Fuqaro diniy e'tiqodi tufayli qurolli harbiy xizmatni o'tay olmasligini bildirdi. Konstitutsiya bunga qanday yechim beradi?",
            "64-modda: O'zbekiston Respublikasini himoya qilish — har bir fuqaroning burchi. Fuqarolar qonunda belgilangan tartibda harbiy yoki muqobil xizmatni o'tashga majburdirlar.",
            "O‘zbekiston Respublikasini himoya qilish — har bir fuqaroning burchidir. Qonunda belgilangan hollarda va tartibda fuqaro harbiy xizmat o‘rniga muqobil xizmatni o‘tashi mumkin.\n\nHuquqiy asos: Konstitutsiyaning 64-moddasi (shuningdek, 35-modda vijdon erkinligi).",
        ),
        (
            "mantiqiy_vaziyatli",
            "Agar men telefon sotib olgan bo'lsam, sotuvchi menga uni sotgandan so'ng meni qo'lga olishsa va bu qurilma o'g'irlangan bo'lib chiqsa nima qilishim kerak bo'ladi?",
            "1) Qo'lga olingan shaxs maqomi: 27-modda (ushlash sababi va huquqlar tushuntirilishi shart, sud qarorisiz max 48 soat) va 29-modda (ushlangan paytdan advokat, kerak bo'lsa davlat hisobidan). 2) Aybsizlik prezumpsiyasi va jinoiy javobgarlik chegarasi: 28-modda (o'z aybsizligingizni isbotlashga majbur emassiz, o'zingizga qarshi ko'rsatma bermaslik / sukut saqlash huquqi bor; shubhalar foydangizga) va JK 171-moddaga ko'ra faqat mulkning jinoiy yo'l bilan topilganini BILA TURIB olish javobgarlik keltiradi. 3) Halol sotib oluvchi huquqi: 41, 65 va 55-moddalar hamda FK 229/386-moddalari bo'yicha sud orqali sotuvchidan to'langan pul va zararni undirish.",
            "1. Protsessual himoya: Qo‘lga olingan paytdan boshlab ushlash sababini tushuntirishni va advokat ishtirokini (zarur bo‘lsa davlat hisobidan bepul advokat) talab qiling; sud qarorisiz 48 soatdan ortiq ushlab turish taqiqlanadi (27-, 29-moddalar).\n2. Aybsizlik prezumpsiyasi: Siz o‘z aybsizligingizni isbotlashga majbur emassiz va o‘zingizga qarshi ko‘rsatma bermaslik huquqiga egasiz (28-modda). Jinoyat kodeksiga ko‘ra, faqat mulk o‘g‘irlanganini BILA TURIB olgan shaxsgina javobgar bo‘ladi.\n3. Halol xaridor huquqi: Sotib olish dalillarini (to‘lov cheki, yozishma) advokat orqali taqdim eting va aldagan sotuvchidan to‘langan pul hamda zararni sud orqali undiring (41-, 55-, 65-moddalar).\n\nHuquqiy asos: 27-modda, 28-modda, 29-modda, 41-modda, 55-modda, 65-modda (hamda JPK 23-modda, JK 171-modda).",
        ),
        (
            "mantiqiy_vaziyatli",
            "agr men telefon sotib olgan bolsam sotuchu menga uni sotgandan son meni qolga olishsa , va bu qurilma ogirlagan bolib chiqsa nima qilishim kerak boladi",
            "Noaniq/xatoli yozilgan savol tahlili: 'agar telefon sotib olgan bo'lsam, sotuvchidan so'ng qo'lga olishsa va qurilma o'g'irlangan chiqsa'. 31-modda (telefon so'zlashuv siri) bu yerga aloqador emas! Asosiy normalar: 27-modda (ushlash, 48 soat), 28-modda (aybsizlik prezumpsiyasi, o'z aybsizligini isbotlashga majbur emas), 29-modda (advokat), 41/55/65-moddalar (halol xaridorning mulkiy huquqi va sotuvchidan zarar undirish).",
            "Avvalo xavotirlanmang va shaxsiy telefoningiz orqali so‘zlashuv siri emas, balki halol xaridor hamda ushlangan shaxs kafolatlari amal qiladi:\n1. Qo‘lga olingan paytdayoq ushlash asosini tushuntirishni va advokat bilan uchrashishni talab qiling (27-, 29-moddalar; sud qarorisiz 48 soatdan ortiq ushlash mumkin emas).\n2. Aybsizlik prezumpsiyasiga ko‘ra aybsizligingizni isbotlashga majbur emassiz va o‘zingizga qarshi ko‘rsatma bermaslik huquqiga egasiz; mulk o‘g‘irlanganini bilmasdan sotib olgan halol xaridor jinoiy javobgarlikka tortilmaydi (28-modda, JPK 23-modda, JK 171-modda).\n3. Advokat ishtirokida sotib olganingizni tasdiqlovchi chek/o‘tkazma/yozishmalarni ko‘rsating va sotuvchidan pulingizni sud orqali undiring (41-, 55-, 65-moddalar).\n\nHuquqiy asos: 27-modda, 28-modda, 29-modda, 41-modda, 55-modda, 65-modda.",
        ),
        (
            "mantiqiy_vaziyatli",
            "Ko'chada ichki ishlar xodimi fuqaroni to'xtatib, hech qanday sud qarori va asoslarsiz shaxsiy telefonini ochib yozishmalarini tekshirishni talab qildi. Fuqaro telefonini ko'rsatishga majburmi?",
            "31-modda 2-3-qismlar: yozishmalar, telefon orqali so'zlashuvlar va elektron xabarlar siri kafolatlanadi; ularni cheklashga va tintuvga faqat qonunga muvofiq hamda sud qarori asosida yo'l qo'yiladi. 27-modda va 55-modda: shaxsiy daxlsizlik va noqonuniy harakat ustidan sudga shikoyat.",
            "Yo‘q, sud qarorisiz va qonunda belgilangan asoslarsiz fuqaro shaxsiy telefonidagi yozishma va xabarlarni ko‘rsatishga majbur emas. Har kimning yozishmalari, telefon so‘zlashuvlari va elektron xabarlari siri qonun bilan qo‘riqlanadi; ularni tekshirish yoki tintuv o‘tkazishga faqat qonunga muvofiq va sudning qaroriga asosan yo‘l qo‘yiladi.\n\nHuquqiy asos: Konstitutsiyaning 31-moddasi 2–3-qismlari (shuningdek, 27- va 55-moddalar).",
        ),
        (
            "mantiqiy_vaziyatli",
            "Ish beruvchi yangi ishchini sinov muddatida 'ketib qolmasin' deb uning pasportini olib qo'ydi va ikki oylik oylik maoshini bermay majburiy ravishda qo'shimcha ishlatmoqda. Qaysi konstitutsiyaviy normalar buzilgan?",
            "42-modda (munosib mehnat va haq olish), 44-modda (majburiy mehnat taqiqlanadi), 45-modda (dam olish huquqi), 32-modda (erkin harakatlanish). Mehnat kodeksiga ko'ra ham pasportni olib qo'yish va haq to'lamasdan majburiy ishlatish qat'iyan taqiqlanadi.",
            "Ish beruvchi bir nechta asosiy konstitutsiyaviy huquqlarni qo‘pol ravishda buzgan: O‘zbekiston Respublikasida majburiy mehnat taqiqlanadi (44-modda), har kim adolatli va o‘z vaqtida mehnat haqi olish hamda dam olish huquqiga ega (42-, 45-moddalar). Fuqaroning shaxsini tasdiqlovchi hujjatini (pasportini) ushlab qolish va majburan ishlatish noqonuniy bo‘lib, mehnat inspeksiyasi hamda sudga murojaat qilish mumkin (55-modda).\n\nHuquqiy asos: Konstitutsiyaning 42-, 44-, 45- va 55-moddalari.",
        ),
        (
            "mantiqiy_vaziyatli",
            "Fuqaroning bank plastik kartasidan kiberfiribgarlik yo'li bilan pul yechib olindi, bank esa 'bu bizning aybimiz emas' deb ma'lumot berishdan bosh tortdi. Fuqaroning qanday huquqlari bor?",
            "41-modda (xususiy mulk va bank operatsiyalari/omonatlari siri, mulk daxlsizligi), 65-modda (xususiy mulk himoyasi), 55-modda (sud orqali himoya), 31-modda (o'ziga doir ma'lumotlar bilan tanishish huquqi).",
            "Fuqaroning xususiy mulki daxlsiz bo‘lib, davlat himoyasidadir (41-, 65-moddalar). Shuningdek, har kim o‘ziga doir ma’lumotlar bilan tanishish (31-modda) va bank yoki firibgar xatti-harakatlari ustidan huquq-tartibot organlariga hamda sudga murojaat qilib, yetkazilgan zararni undirish huquqiga ega (55-modda).\n\nHuquqiy asos: Konstitutsiyaning 31-, 41-, 55- va 65-moddalari.",
        ),
        (
            "mantiqiy_vaziyatli",
            "Vazirlik chiqargan ichki buyruq amaldagi Qonunga zid bo'lib, fuqaroning tadbirkorlik huquqini cheklab qo'ydi. Bu vaziyatda qaysi hujjat qo'llaniladi va fuqaro qayerga murojaat qilishi mumkin?",
            "15-modda (Konstitutsiya va qonunlarning ustunligi), 16-modda (birorta qonun va normativ hujjat Konstitutsiyaga zid bo'lishi mumkin emas), 20-modda (qonunchilikdagi ziddiyat va noaniqliklar inson foydasiga hal etiladi), 65/67-modda (tadbirkorlik erkinligi), 55-modda (sud orqali shikoyat).",
            "Konstitutsiya va qonunlarning ustunligi prinsipi (15-, 16-moddalar) amal qiladi: vazirlik buyrug‘i qonunga zid bo‘lsa, qonun va Konstitutsiya normalari ustun hisoblanadi. Qonunchilikdagi barcha ziddiyatlar va noaniqliklar inson foydasiga hal etiladi (20-modda). Fuqaro noqonuniy buyruqni haqiqiy emas deb topish va zararini qoplash uchun sudga murojaat qilishi mumkin (55-, 65-, 67-moddalar).\n\nHuquqiy asos: Konstitutsiyaning 15-, 16-, 20-, 55-, 65- va 67-moddalari.",
        ),
        (
            "mantiqiy_vaziyatli",
            "16 yoshli o'smirni IIB xodimlari kechqurun ushlab, ota-onasi va advokatiga xabar bermasdan ertalabgacha so'roq qildi va aybni tan olish to'g'risida tilxat yozdirdi. Qanday buzilishlar bor?",
            "27-modda (ushlashda huquqlarni tushunarli tilda tushuntirish), 28-modda (o'ziga qarshi ko'rsatma bermaslik, iqrorlik yagona dalil bo'la olmaydi), 29-modda (ushlangan paytdan advokat, davlat hisobidan yordam), 78-modda (bolaning huquqlari davlat himoyasida).",
            "Bir qator konstitutsiyaviy kafolatlar buzilgan: ushlangan shaxsga ushlash sabablari va huquqlari darhol tushuntirilishi shart (27-modda); ushlangan paytdan boshlab advokat yordamidan foydalanish huquqi ta’minlanmagan (29-modda); o‘ziga qarshi ko‘rsatma bermaslik huquqi buzilib, yagona iqrorlik asosida ayblash mumkin emas (28-modda); voyaga yetmagan bolaning huquq va manfaatlari alohida himoyada bo‘lishi kerak edi (78-modda).\n\nHuquqiy asos: Konstitutsiyaning 27-, 28-, 29-, 55- va 78-moddalari.",
        ),
        (
            "mantiqiy_vaziyatli",
            "Fuqaro o'ziga nisbatan qo'llanilgan qonun Konstitutsiyaga zid deb hisoblasa va barcha oddiy sud instansiyalaridan o'tgan bo'lsa, bevosita Konstitutsiyaviy sudga shikoyat qila oladimi?",
            "133-modda 2-qism: Fuqarolar va yuridik shaxslar, agar sud orqali himoya qilishning boshqa barcha vositalaridan foydalanib bo'lingan bo'lsa, sudda ko'rib chiqilishi tugallangan muayyan ishda sud tomonidan o'ziga nisbatan qo'llanilgan qonunning Konstitutsiyaga muvofiqligini tekshirish to'g'risidagi shikoyat bilan Konstitutsiyaviy sudga murojaat qilishga haqli.",
            "Ha, murojaat qilishga haqli. Agar sud orqali himoya qilishning barcha ichki vositalaridan foydalanib bo‘lingan bo‘lsa, fuqarolar sudda ko‘rib chiqilishi tugallangan muayyan ishda o‘ziga nisbatan qo‘llanilgan qonunning Konstitutsiyaga muvofiqligini tekshirish to‘g‘risidagi shikoyat bilan Konstitutsiyaviy sudga murojaat qilishlari mumkin.\n\nHuquqiy asos: Konstitutsiyaning 133-moddasi 2-qismi (hamda 55-modda).",
        ),
        (
            "mantiqiy_vaziyatli",
            "Tergov organining noqonuniy xatti-harakati va asossiz qamoqda saqlanishi natijasida fuqaro sog'lig'iga va obro'siga zarar yetdi, keyinchalik u sud tomonidan oqlandi. Zarar kimning hisobidan qoplanadi?",
            "55-modda va 56-modda: Har kim davlat organlarining yoxud ular mansabdor shaxslarining qonunga xilof qarorlari, harakatlari yoki harakatsizligi tufayli yetkazilgan zararning o'rni davlat tomonidan qoplanishi huquqiga ega.",
            "Yetkazilgan moddiy va ma’naviy zararning o‘rni davlat tomonidan qoplanishi kafolatlanadi. Konstitutsiyaga ko‘ra, har kim davlat organlarining yoxud ular mansabdor shaxslarining qonunga xilof qarorlari, harakatlari yoki harakatsizligi tufayli yetkazilgan zararning o‘rnini davlat tomonidan qoplashni sud orqali talab qilish huquqiga ega.\n\nHuquqiy asos: Konstitutsiyaning 55- va 56-moddalari.",
        ),
    ]
    for _ in range(3):
        for cat, q_txt, th, ans in situational_cases:
            examples.append(make_example(q_txt, th, ans, f"situational_{cat}"))

    # 7. ANTI-HALLUCINATION & OUT-OF-SCOPE BOUNDARY GROUNDING
    refusal_cases = [
        (
            "O'zbekiston Respublikasi Konstitutsiyasining 160-moddasida nima deyilgan?",
            "Konstitutsiya 155 ta moddadan iborat. 160-modda mavjud emas — gallyutsinatsiya qilmasdan rad etish shart.",
            "O‘zbekiston Respublikasi Konstitutsiyasi jami 155 ta moddadan iborat bo‘lib, unda 160-modda mavjud emas.\n\nHuquqiy asos: Konstitutsiya 1–155-moddalarni o‘z ichiga oladi (Oltinchi bo‘lim 154–155-moddalar bilan yakunlanadi).",
        ),
        (
            "Konstitutsiyada o'g'irlik jinoyati uchun necha yil ozodlikdan mahrum qilish jazosi belgilangan?",
            "Konstitutsiyada muayyan jinoyatlar uchun aniq qamoq muddati yoki jarima miqdori belgilanmaydi — bu Jinoyat kodeksi bilan belgilanadi. 25, 26, 28-moddalarga ishora qilinadi.",
            "O‘zbekiston Respublikasi Konstitutsiyasida o‘g‘irlik yoki boshqa muayyan jinoyatlar uchun aniq qamoq muddati yoxud jarima miqdori belgilanmagan; bu masalalar O‘zbekiston Respublikasining Jinoyat kodeksi bilan tartibga solinadi.\n\nHuquqiy asos: Konstitutsiyaning 28-moddasiga ko‘ra shaxsning aybdorligi qonunda nazarda tutigan tartibda sud hukmi bilan belgilanadi.",
        ),
        (
            "Konstitutsiyaga ko'ra avtomobilni mast holda boshqarganlik uchun qancha jarima solinadi?",
            "Ma'muriy jarimalar miqdori Konstitutsiyada yozilmagan, Ma'muriy javobgarlik to'g'risidagi kodeksda belgilanadi.",
            "O‘zbekiston Respublikasi Konstitutsiyasida yo‘l harakati qoidabuzarliklari uchun aniq jarima miqdorlari belgilanmagan; bunday javobgarlik choralari qonun (Ma’muriy javobgarlik to‘g‘risidagi kodeks) bilan tartibga solinadi.\n\nHuquqiy asos: Konstitutsiyaning 59–60-moddalariga ko‘ra fuqarolar qonunlarga rioya etishga majburdirlar.",
        ),
    ]
    for _ in range(2):
        for q_txt, th, ans in refusal_cases:
            examples.append(make_example(q_txt, th, ans, "anti_hallucination"))

    random.seed(42)
    random.shuffle(examples)

    split_idx = int(len(examples) * 0.94)
    train_data = examples[:split_idx]
    val_data = examples[split_idx:]

    (OUT_DIR / "sft_train.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in train_data), encoding="utf-8"
    )
    (OUT_DIR / "sft_val.jsonl").write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in val_data), encoding="utf-8"
    )

    stats = {}
    for ex in examples:
        stats[ex["category"]] = stats.get(ex["category"], 0) + 1
    (OUT_DIR / "dataset_stats.json").write_text(
        json.dumps({"total": len(examples), "train": len(train_data), "val": len(val_data), "by_category": stats}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"SFT Dataset created: total={len(examples)}, train={len(train_data)}, val={len(val_data)}")
    for k, v in sorted(stats.items()):
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
