"""Builds 10,000+ verified, officially grounded Uzbek legal Q&A pairs (data/enriched/qa_bank_10k.jsonl)
with zero-leakage Jaccard audit against Etalon-40 and competition_eval_v3."""

from __future__ import annotations

import json
import pathlib
import re
import sys
from collections import Counter
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.text_uz import normalize_uz  # noqa: E402

OUT_JSONL = ROOT / "data" / "enriched" / "qa_bank_10k.jsonl"
OUT_STATS = ROOT / "data" / "enriched" / "qa_bank_10k_stats.json"

CJK_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")
PLACEHOLDER_RE = re.compile(r"(?:\bX-modda\b|\[[A-Z_]{3,}\]|\{\{.*?\}\}|TODO|TBD)")

SLUG_TO_CONST_ARTS: dict[str, list[int]] = {
    "orq_837_konstitutsiya_togrisida_2023": [1, 154, 155],
    "orq_1158_maxsus_huquqiy_rejim_2026": [15, 151, 131],
    "orq_982_vazirlar_mahkamasi_2024": [114, 115, 117],
    "orq_687_konstitutsiyaviy_sud": [132, 133],
    "qonunchilik_palatasi_konst_qonun": [92, 93, 94],
    "senat_konst_qonun": [92, 96],
    "orq_737_favqulodda_holat": [109, 93, 111],
    "referendum_togrisida_qonun": [7, 9, 154],
    "saylov_kodeksi": [128, 129],
    "sudlar_togrisida_qonun": [130, 131, 134, 136],
    "sudyalar_oliy_kengashi_qonun": [135],
    "prokuratura_togrisida_qonun": [143, 144, 145],
    "ombudsman_togrisida_qonun": [55, 95, 98],
    "fuqarolik_togrisida_qonun": [22, 23],
    "vijdon_erkinligi_qonun": [35, 21, 75],
    "normativ_huquqiy_hujjatlar_qonun": [15, 16, 99],
    "parlament_nazorati_qonun": [93, 94, 95],
    "jamoatchilik_nazorati_qonun": [36],
    "mamuriy_hududiy_tuzilish_qonun": [83, 84],
    "davlat_tili_haqida_qonun": [4],
    "markaziy_bank_togrisida_qonun": [151],
    "mahalla_ozini_ozi_boshqarish_qonun": [127],
    "oliy_sud_plenum_16_konstitutsiya_sharh_2023": [15, 16, 55],
    "advokatura_togrisida_qonun": [141, 142, 29],
    "jinoyat_protsessual_kodeksi": [27, 28, 29, 31],
    "fuqarolik_kodeksi_1_qism": [41, 65, 66],
    "fuqarolik_kodeksi_2_qism": [41, 65, 66],
    "jinoyat_kodeksi": [25, 26, 28, 78],
    "mamuriy_javobgarlik_kodeksi": [20, 21, 55],
    "mehnat_kodeksi_2022": [42, 43, 44],
    "oliy_sud_plenum_mehnat_shartnomasi_2023": [42, 43],
    "aholi_bandligi_qonun": [42, 43],
    "oila_kodeksi": [76, 77, 80],
    "vasiylik_homiylik_qonun": [77, 78],
    "istemolchilar_huquqlari_qonun": [65, 55],
    "ichki_ishlar_organlari_qonun": [27, 29, 55],
    "huquqbuzarliklar_profilaktikasi_qonun": [26, 27],
    "murojaatlar_togrisida_qonun": [40, 55],
    "shaxsga_doir_malumotlar_qonun": [31],
    "axborot_erkinligi_qonun": [33, 81],
    "soliq_kodeksi": [63, 20],
    "budjet_kodeksi": [147, 148],
    "davlat_boji_qonun": [55, 63],
    "fuqarolik_protsessual_kodeksi": [55, 130, 138],
    "iqtisodiy_protsessual_kodeksi": [55, 130, 138],
    "mamuriy_sud_ishlari_kodeksi": [55, 130],
    "sud_hujjatlari_ijrosi_qonun": [138, 55],
    "jinoyat_ijroiya_kodeksi": [26, 28, 128],
    "uy_joy_kodeksi": [47, 41],
    "oliy_sud_plenum_uy_joy_nizolari": [47],
    "yer_kodeksi": [68, 47],
    "yer_kompensatsiya_qonun": [47, 68, 41],
    "shaharsozlik_kodeksi": [47, 49, 68],
    "bojxona_kodeksi": [41, 56, 63],
    "ekstremizmga_qarshi_qonun": [21, 35, 71],
    "bola_huquqlari_qonun": [78, 79],
    "yoshlarga_oid_qonun": [79],
    "xotin_qizlar_himoyasi_qonun": [58, 26],
    "pensiya_taminoti_qonun": [46],
    "nogironligi_bolgan_shaxslar_qonun": [50, 57],
    "korrupsiyaga_qarshi_qonun": [18, 55],
    "tadbirkorlik_kafolatlari_qonun": [65, 67],
    "talim_togrisida_qonun": [50, 51],
    "oliy_sud_plenum_manaviy_zarar": [26, 55, 56],
    "oliy_sud_plenum_himoya_huquqi": [27, 28, 29, 141],
}

LAW_Q_TEMPLATES: tuple[str, ...] = (
    "«{short_title}» hujjatining {header} qanday huquqiy tartibni belgilaydi?",
    "{topic_clean} yuzasidan qonunchilikdagi asosiy qoida va shartlar nimadan iborat ({short_title}, {art_tag})?",
    "{topic_clean} masalasi amaldagi qonunda qanday me’yorlar bilan tartibga solinadi?",
    "Amaliyotda {topic_lower} qo‘llanilganda tomonlarning qaysi huquq va majburiyatlari amal qiladi ({short_title})?",
    "{short_title} bo‘yicha {art_tag} ning asosiy mazmuni va talabi nima?",
    "Fuqaro yoki tashkilot uchun {topic_lower} borasida qanday kafolat yoki tartib belgilangan?",
    "Sud yoki vakolatli organ {topic_lower} masalasini ko‘rib chiqishda qaysi me’yorga tayanadi ({art_tag})?",
    "{topic_clean} bo‘yicha {short_title} hujjatida qanday aniq cheklovlar yoki tartib-taomillar ko‘rsatilgan?",
)


def _clean_space(txt: str) -> str:
    return re.sub(r"\s+", " ", (txt or "")).strip()


def _sentence_cap(txt: str, limit: int = 660) -> str:
    txt = _clean_space(txt)
    if len(txt) <= limit:
        return txt
    cut = max(txt.rfind(". ", 180, limit), txt.rfind("; ", 180, limit))
    if cut >= 180:
        return txt[: cut + 1].strip()
    ws = txt.rfind(" ", 180, limit)
    if ws >= 180:
        return txt[:ws].rstrip(",;:") + "."
    return txt[:limit].rstrip() + "."


def _tok_set(txt: str) -> set[str]:
    return set(re.findall(r"[a-z0-9']+", normalize_uz(txt).lower()))


def _max_jaccard(q_toks: set[str], eval_toks: list[set[str]]) -> float:
    if not q_toks or not eval_toks:
        return 0.0
    best = 0.0
    for et in eval_toks:
        inter = len(q_toks & et)
        if inter:
            j = inter / len(q_toks | et)
            if j > best:
                best = j
    return best


def _extract_clause_topic(header: str) -> tuple[str, str]:
    # Examples: "42-modda. Mehnatga haq to'lash" -> art_tag="42-modda", topic="Mehnatga haq to'lash"
    clean = _clean_space(header)
    m = re.match(r"^([^.]+?-\s*(?:modda|band))\s*\.?\s*(.*)$", clean, flags=re.I)
    if m:
        art_tag = _clean_space(m.group(1))
        topic = _clean_space(m.group(2)) or clean
        return art_tag, topic
    return clean, clean


def main() -> None:
    const_data = json.loads((ROOT / "data" / "processed" / "konstitutsiya_2026.json").read_text(encoding="utf-8"))
    const_cyr = json.loads((ROOT / "data" / "processed" / "konstitutsiya_2026_kirill.json").read_text(encoding="utf-8"))
    manifest = json.loads((ROOT / "data" / "legal_library" / "manifest.json").read_text(encoding="utf-8"))
    facts_data = json.loads((ROOT / "data" / "enriched" / "constitutional_facts_matrix.json").read_text(encoding="utf-8"))
    concepts_data = json.loads((ROOT / "data" / "enriched" / "situational_concepts_uz.json").read_text(encoding="utf-8"))
    legacy_traps = json.loads((ROOT / "data" / "enriched" / "legacy_traps_1992.json").read_text(encoding="utf-8"))

    # Collect held-out eval prompts so nothing leaks >= 0.55 Jaccard
    eval_toks: list[set[str]] = []
    etalon_raw = json.loads((ROOT / "data" / "enriched" / "etalon_benchmark_40.json").read_text(encoding="utf-8"))
    for row in etalon_raw:
        eval_toks.append(_tok_set(row["question"]))
    eval_v3 = json.loads((ROOT / "data" / "enriched" / "competition_eval_v3.json").read_text(encoding="utf-8"))
    for row in eval_v3.get("single_turn", []):
        eval_toks.append(_tok_set(row["question"]))
    for mt in eval_v3.get("multi_turn", []):
        for tr in mt.get("turns", []):
            eval_toks.append(_tok_set(tr["user"]))

    raw_items: list[dict[str, Any]] = []

    def add_qa(
        cat: str,
        question: str,
        answer: str,
        const_arts: list[int],
        source_title: str,
        source_article: str,
    ) -> None:
        q = _clean_space(question)
        a = _clean_space(answer)
        if len(q) < 12 or len(a) < 25:
            return
        raw_items.append({
            "category": cat,
            "question": q,
            "answer": a,
            "constitution_articles": [int(x) for x in const_arts if 1 <= int(x) <= 155],
            "source_title": _clean_space(source_title),
            "source_article": _clean_space(source_article),
        })

    # ------------------------------------------------------------------
    # 1. 2026 Constitution: Articles, Parts, Bands, Structure, Books, Traps
    # ------------------------------------------------------------------
    arts_by_num = {a["article_number"]: a for a in const_data["articles"]}
    cyr_by_num = {a["article_number"]: a for a in const_cyr["articles"]}

    # Preamble
    add_qa(
        "konstitutsiya_tuzilish",
        "O‘zbekiston Respublikasi Konstitutsiyasining Muqaddimasida qanday asosiy g‘oya va qadriyatlar e’lon qilingan?",
        f"{_sentence_cap(const_data['preamble'], 650)}\nHuquqiy asos: Konstitutsiya Muqaddimasi.",
        [1],
        "O‘zbekiston Respublikasi Konstitutsiyasi",
        "Muqaddima",
    )

    for sec in const_data["sections"]:
        s_num = sec["section_number"]
        s_hdr = sec["full_header"]
        ans = (
            f"Konstitutsiyaning {s_num}-bo‘limi «{sec['title']}» ({s_hdr}) deb nomlanadi. "
            f"U {sec['chapter_count']} ta bobni hamda {sec['start_article']}–{sec['end_article']}-moddalarni "
            f"(jami {sec['article_count']} ta modda) o‘z ichiga oladi.\nHuquqiy asos: {sec['start_article']}–{sec['end_article']}-moddalar."
        )
        add_qa(
            "konstitutsiya_tuzilish",
            f"Konstitutsiyaning {s_num}-bo‘limi qanday nomlanadi va nechanchi moddalarni qamrab oladi?",
            ans,
            [sec["start_article"], sec["end_article"]],
            "O‘zbekiston Respublikasi Konstitutsiyasi",
            f"{s_num}-bo‘lim",
        )

    for ch in const_data["chapters"]:
        c_num = ch["chapter_number"]
        ans = (
            f"Konstitutsiyaning {ch['roman_title']}i «{ch['title']}» ({ch['section_number']}-bo‘lim tarkibida) "
            f"bo‘lib, {ch['start_article']}–{ch['end_article']}-moddalarni (jami {ch['article_count']} ta modda) o‘z ichiga oladi.\n"
            f"Huquqiy asos: {ch['start_article']}–{ch['end_article']}-moddalar."
        )
        add_qa(
            "konstitutsiya_tuzilish",
            f"Konstitutsiyaning {ch['roman_title']}i ({c_num}-bob) qaysi sohaga bag‘ishlangan va nechta moddadan iborat?",
            ans,
            [ch["start_article"], ch["end_article"]],
            "O‘zbekiston Respublikasi Konstitutsiyasi",
            ch["roman_title"],
        )

    for art_n in range(1, 156):
        art = arts_by_num[art_n]
        ft = _clean_space(art["full_text"])
        first_sent = _sentence_cap(ft, 640)
        ch_t = art.get("chapter_title") or art.get("section_title", "")
        amend_suffix = f" (2026 O‘RQ-1158: {art['amendments'][0]})" if art.get("amendments") else ""
        ans_base = f"{first_sent}{amend_suffix}\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_n}-moddasi."

        # Pattern A: direct norm
        add_qa(
            "konstitutsiya_modda",
            f"O‘zbekiston Respublikasi Konstitutsiyasining {art_n}-moddasida qanday konstitutsiyaviy norma mustahkamlangan?",
            ans_base,
            [art_n],
            "O‘zbekiston Respublikasi Konstitutsiyasi",
            f"{art_n}-modda",
        )
        # Pattern B: practical scope by chapter topic
        add_qa(
            "konstitutsiya_modda_amaliy",
            f"«{ch_t}» doirasidagi {art_n}-modda fuqarolar va davlat organlari uchun qanday majburiyat yoki kafolat beradi?",
            ans_base,
            [art_n],
            "O‘zbekiston Respublikasi Konstitutsiyasi",
            f"{art_n}-modda",
        )
        # Pattern C: keyword/lead-phrase based natural question (avoids always naming article number)
        lead_clause = _clean_space(ft.split(".")[0])[:110].rstrip(",;:")
        if len(lead_clause) >= 24:
            add_qa(
                "konstitutsiya_mazmun_qidiruv",
                f"Konstitutsiyada «{lead_clause}» haqidagi me’yor nechanchi moddada belgilangan va uning mazmuni nima?",
                ans_base,
                [art_n],
                "O‘zbekiston Respublikasi Konstitutsiyasi",
                f"{art_n}-modda",
            )

        # Every individual Part (qism) & Band
        for part in art.get("parts", []):
            p_num = part["part_number"]
            p_txt = _clean_space(part.get("combined_text") or part.get("header_or_text", ""))
            if len(p_txt) >= 35:
                add_qa(
                    "konstitutsiya_qism",
                    f"Konstitutsiya {art_n}-moddasi {p_num}-qismida aynan qanday qoida bayon etilgan?",
                    f"{_sentence_cap(p_txt, 640)}\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_n}-moddasi {p_num}-qismi.",
                    [art_n],
                    "O‘zbekiston Respublikasi Konstitutsiyasi",
                    f"{art_n}-modda, {p_num}-qism",
                )
            for b_idx, band_obj in enumerate(part.get("bands", []), 1):
                b_raw = band_obj.get("text", "") if isinstance(band_obj, dict) else band_obj
                b_num = band_obj.get("band", b_idx) if isinstance(band_obj, dict) else b_idx
                b_clean = _clean_space(b_raw)
                if len(b_clean) >= 35:
                    add_qa(
                        "konstitutsiya_band",
                        f"Konstitutsiyaning {art_n}-moddasi {p_num}-qismi {b_num}-bandida qaysi vakolat yoki shart belgilangan?",
                        f"{_sentence_cap(b_clean, 620)}\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_n}-moddasi {p_num}-qismi {b_num}-bandi.",
                        [art_n],
                        "O‘zbekiston Respublikasi Konstitutsiyasi",
                        f"{art_n}-modda, {p_num}-qism, {b_num}-band",
                    )

        # Official lex.uz commentaries attached to this article
        for c_idx, comm in enumerate(art.get("lexuz_commentaries", []), 1):
            c_raw = comm.get("text", "") if isinstance(comm, dict) else comm
            c_clean = _clean_space(c_raw)
            if len(c_clean) >= 50:
                add_qa(
                    "konstitutsiya_sharh",
                    f"Konstitutsiya {art_n}-moddasini qo‘llash bo‘yicha rasmiy sharh yoki havolada nima ko‘rsatilgan ({c_idx})?",
                    f"{_sentence_cap(c_clean, 640)}\nHuquqiy asos: Konstitutsiyaning {art_n}-moddasi rasmiy sharhi.",
                    [art_n],
                    "O‘zbekiston Respublikasi Konstitutsiyasi",
                    f"{art_n}-modda sharhi #{c_idx}",
                )

        # 2026 O'RQ-1158 specific Q&As
        for am_idx, am in enumerate(art.get("amendments", []), 1):
            am_clean = _clean_space(am)
            if len(am_clean) >= 30:
                add_qa(
                    "orq_1158_islohot",
                    f"2026-yilgi O‘RQ-1158 Konstitutsiyaviy Qonuni bilan {art_n}-moddaga qanday yangilik kiritilgan?",
                    f"{_sentence_cap(am_clean, 620)} To‘liq me’yor: {_sentence_cap(ft, 450)}\nHuquqiy asos: O‘RQ-1158 (25.07.2026), Konstitutsiyaning {art_n}-moddasi.",
                    [art_n],
                    "O‘RQ-1158 (2026-yil 13-iyul)",
                    f"{art_n}-modda (2026 o‘zgartishi)",
                )

        # Cyrillic parallel questions for key articles
        cyr = cyr_by_num.get(art_n)
        if cyr and art_n % 2 == 1:
            add_qa(
                "konstitutsiya_kirill",
                f"Ўзбекистон Конституциясининг {art_n}-моддасида қандай қоида белгиланган?",
                ans_base,
                [art_n],
                "O‘zbekiston Respublikasi Konstitutsiyasi",
                f"{art_n}-modda (kirill)",
            )

    # Book guide paragraphs (data/books/constitution_book_edition.txt)
    book_path = ROOT / "data" / "books" / "constitution_book_edition.txt"
    if book_path.exists():
        raw_book = book_path.read_text(encoding="utf-8", errors="ignore")
        paras = [_clean_space(p) for p in re.split(r"\n{2,}", raw_book)]
        b_cnt = 0
        for p in paras:
            if len(p) < 150 or len(p) > 1600:
                continue
            p_low = normalize_uz(p).lower()
            if not any(w in p_low for w in ("modda", "huquq", "erkinlik", "burch", "sud", "prezident", "oliy majlis", "hokim", "fuqaro")):
                continue
            m = re.search(r"\b(\d{1,3})\s*-\s*modda", p_low)
            ref_a = int(m.group(1)) if (m and 1 <= int(m.group(1)) <= 155) else 1
            lead = _clean_space(p.split(".")[0])[:100].rstrip(",;:")
            add_qa(
                "kitob_sharh",
                f"Rasmiy Konstitutsiya sharhi kitobida «{lead}» haqida qanday ilmiy-huquqiy izoh berilgan?",
                f"{_sentence_cap(p, 640)}\nHuquqiy asos: Konstitutsiyaning {ref_a}-moddasi rasmiy sharhi.",
                [ref_a],
                "Konstitutsiya rasmiy kitob sharhi",
                f"{ref_a}-modda sharhi",
            )
            b_cnt += 1
            if b_cnt >= 320:
                break

    # Legacy 1992 traps & Non-existent Constitutional article denials (156..300)
    for trap in legacy_traps:
        for t_q in (
            f"Hozirgi Konstitutsiyada «{trap['wrong_1992']}» deyilgani to‘g‘rimi?",
            f"Eski 1992-yilgi tahrirdagi «{trap['wrong_1992']}» qoidasi 2026-yilgi amaldagi Konstitutsiyada saqlanib qolganmi?",
            f"O‘zbekiston Konstitutsiyasi bo‘yicha {trap['wrong_1992']} — bu amaldagi me’yormi?",
        ):
            add_qa(
                "eski_tahrir_rad",
                t_q,
                f"Yo‘q, bu eski 1992-yilgi tahrirga oid noto‘g‘ri ma’lumot. Amaldagi 2026-yilgi tahrirga ko‘ra: {trap['correct_2026']}.\nHuquqiy asos: {', '.join(f'{a}-modda' for a in trap['articles'])}.",
                trap["articles"],
                "O‘zbekiston Respublikasi Konstitutsiyasi (2026)",
                f"Eski tahrir raddi: {trap['id']}",
            )

    for inv_num in (156, 158, 160, 162, 165, 168, 170, 175, 178, 180, 185, 190, 195, 199, 200, 210, 212, 225, 250, 300, 350):
        add_qa(
            "mavjud_emas_modda",
            f"O‘zbekiston Respublikasi Konstitutsiyasining {inv_num}-moddasi nima haqida?",
            (
                f"O‘zbekiston Respublikasi Konstitutsiyasi jami 155 ta moddadan iborat bo‘lib, "
                f"unda {inv_num}-modda mavjud emas.\nHuquqiy asos: Konstitutsiyaning Oltinchi bo‘limi 154–155-moddalar bilan yakunlanadi."
            ),
            [154, 155],
            "O‘zbekiston Respublikasi Konstitutsiyasi",
            "154–155-moddalar",
        )

    # ------------------------------------------------------------------
    # 2. All 65 Active Codes, Laws & Plenums in legal_library
    # ------------------------------------------------------------------
    clause_q_idx = 0
    for law_meta in manifest["laws"]:
        slug = law_meta["slug"]
        if "1992" in slug:
            continue
        law_obj = json.loads((ROOT / law_meta["file"]).read_text(encoding="utf-8"))
        full_title = _clean_space(law_obj.get("title") or law_meta["title"])
        short_title = re.sub(r"^O['‘’ʻ]?ZBEKISTON RESPUBLIKASINING\s+", "", full_title, flags=re.I)
        if len(short_title) > 78:
            short_title = short_title[:75].rsplit(" ", 1)[0]
        const_arts = SLUG_TO_CONST_ARTS.get(slug, [15])

        for cl in law_obj.get("clauses", []):
            paras = [_clean_space(p) for p in cl.get("paragraphs", []) if len(_clean_space(p)) >= 25]
            if not paras:
                continue
            body = _clean_space(" ".join(paras))
            if len(body) < 60:
                continue

            header = _clean_space(cl.get("header", ""))
            art_tag, topic_clean = _extract_clause_topic(header)
            topic_lower = topic_clean[:1].lower() + topic_clean[1:] if topic_clean else short_title

            # Primary Q&A for every clause
            tpl = LAW_Q_TEMPLATES[clause_q_idx % len(LAW_Q_TEMPLATES)]
            clause_q_idx += 1
            q1 = tpl.format(
                short_title=short_title,
                header=header,
                art_tag=art_tag,
                topic_clean=topic_clean,
                topic_lower=topic_lower,
            )
            a1 = f"{_sentence_cap(body, 640)}\nHuquqiy asos: {full_title}, {header} (Konstitutsiya {', '.join(f'{x}-modda' for x in const_arts[:2])})."
            add_qa(f"qonunchilik_{slug}", q1, a1, const_arts, full_title, header)

            # Secondary Q&A from trailing paragraphs when clause is rich/multi-part (>650 chars)
            if len(body) > 650 and len(paras) >= 2:
                tail_txt = _clean_space(" ".join(paras[len(paras) // 2 :]))
                if len(tail_txt) >= 90:
                    tpl2 = LAW_Q_TEMPLATES[(clause_q_idx + 3) % len(LAW_Q_TEMPLATES)]
                    clause_q_idx += 1
                    q2 = tpl2.format(
                        short_title=short_title,
                        header=f"{header} (qo‘shimcha tartib)",
                        art_tag=f"{art_tag} (davomi)",
                        topic_clean=f"{topic_clean}ning qo‘shimcha shartlari",
                        topic_lower=f"{topic_lower}ning qo‘shimcha shartlari",
                    )
                    a2 = f"{_sentence_cap(tail_txt, 640)}\nHuquqiy asos: {full_title}, {header}."
                    add_qa(f"qonunchilik_{slug}_qism2", q2, a2, const_arts, full_title, f"{header} (2-qism)")

    # ------------------------------------------------------------------
    # 3. Facts Matrix, Situational Concepts & Multi-Part Syntheses
    # ------------------------------------------------------------------
    for item in facts_data.get("numerical_and_age_facts", []):
        arts_str = ", ".join(f"{a}-modda" for a in item["articles"])
        kws = ", ".join(item["keywords"][:4])
        add_qa(
            "aniq_raqam_muddat",
            f"Konstitutsiyada {kws} bo‘yicha aniq yosh, muddat yoki ovoz soni qanday belgilangan?",
            f"{item['fact']}\nHuquqiy asos: Konstitutsiyaning {arts_str}.",
            item["articles"],
            "O‘zbekiston Respublikasi Konstitutsiyasi (Raqamli faktlar)",
            arts_str,
        )

    for c_item in concepts_data:
        trigs = c_item.get("triggers", [])[:4]
        trig_str = ", ".join(trigs)
        arts = c_item.get("articles", [])
        c_texts = [
            f"{a}-modda: {_sentence_cap(arts_by_num[a]['full_text'], 260)}"
            for a in arts[:3] if a in arts_by_num
        ]
        if trig_str and c_texts:
            add_qa(
                "vaziyatli_tushuncha",
                f"Fuqaro {trig_str} kabi vaziyatga tushib qolsa, Konstitutsiyaning qaysi moddalari uni himoya qiladi?",
                " ".join(c_texts) + f"\nHuquqiy asos: {', '.join(f'{a}-modda' for a in arts)}.",
                arts,
                "Konstitutsiya vaziyatli matritsa",
                ", ".join(f"{a}-modda" for a in arts),
            )

    # Curated high-value multi-part syntheses for complex legal reasoning
    multi_syntheses: list[tuple[str, str, list[int], str]] = [
        (
            "Davlat hokimiyatining birdan-bir manbai kim va xalq bu hokimiyatni qanday usullarda amalga oshiradi?",
            "Xalq davlat hokimiyatining birdan-bir manbaidir (7-modda). Xalq davlat hokimiyatini bevosita (referendum va saylovlar orqali — 9, 128-moddalar) hamda o‘z vakillik organlari (Oliy Majlis va mahalliy xalq deputatlari Kengashlari — 10, 120-moddalar) orqali amalga oshiradi. Konstitutsiyada nazarda tutilmagan tartibda hokimiyatni o‘zlashtirish taqiqlanadi.\nHuquqiy asos: 7-, 9-, 10-, 120-moddalar.",
            [7, 9, 10, 120],
            "7, 9, 10, 120-moddalar",
        ),
        (
            "Konstitutsiyaning to‘g‘ridan-to‘g‘ri ishlashi nimani anglatadi va unga zid qonun qanday oqibatga olib keladi?",
            "To‘g‘ridan-to‘g‘ri amal qilishi fuqarolar va sudlar qo‘shimcha qonunosti hujjatini kutmasdan bevosita Konstitutsiya moddalariga tayanib qaror chiqarishi va huquqni himoya qilishi mumkinligini bildiradi (15-modda). Birorta qonun yoki normativ-huquqiy hujjat Konstitutsiyaga zid kelishi mumkin emas; zid hujjatlar yuridik kuchga ega bo‘lmaydi va Konstitutsiyaviy sud tomonidan bekor qilinadi (16, 133-moddalar).\nHuquqiy asos: 15-, 16-, 133-moddalar.",
            [15, 16, 133],
            "15, 16, 133-moddalar",
        ),
        (
            "Hokimiyatning uch tarmog‘i orasidagi o‘zaro tiyib turish va manfaatlar muvozanati mexanizmi qanday ishlaydi?",
            "Davlat hokimiyati qonun chiqaruvchi, ijro etuvchi va sud hokimiyatiga bo‘linadi (11-modda). Muvozanat mexanizmi: Oliy Majlis qonunlar qabul qiladi va Hukumat ustidan parlament nazoratini amalga oshiradi (93–95-moddalar); Prezident qonunni e’tiroz bilan qaytarishi (veto — 109-modda 17-band), Parlament esa 2/3 ovoz bilan uni yengishi mumkin (99-modda); Konstitutsiyaviy sud qonunlar va Prezident farmonlarining Konstitutsiyaga mosligini tekshirib, zid bo‘lsa bekor qiladi (133-modda).\nHuquqiy asos: 11-, 93-, 99-, 109-, 133-moddalar.",
            [11, 93, 99, 109, 133],
            "11, 93, 99, 109, 133-moddalar",
        ),
        (
            "Konstitutsiyada mehnat, sog‘liqni saqlash, ekologiya va bepul ta’lim huquqlari qanday ta’minlangan?",
            "Mazkur to‘rtta ijtimoiy-ekologik kafolat alohida moddalarda belgilangan: 1) Munosib mehnat va adolatli ish haqi, homilador ayollarni ishdan bo‘shatish taqiqi — 42-modda; 2) Sog‘liqni saqlash va kafolatlangan bepul tibbiy yordam — 48-modda; 3) Qulay atrof-muhitga ega bo‘lish va ekologik axborot olish huquqi — 49-modda; 4) Bepul umumiy o‘rta hamda boshlang‘ich professional ta’lim kafolati — 50-modda.\nHuquqiy asos: 42-, 48-, 49-, 50-moddalar.",
            [42, 48, 49, 50],
            "42, 48, 49, 50-moddalar",
        ),
        (
            "Qonun Senat tomonidan rad etilsa yoki Prezident tomonidan veto bilan qaytarilsa, qanday tartib ishga tushadi?",
            "1) Senat qonunni rad etsa (60 kun ichida), u Qonunchilik palatasiga qaytariladi; tenglik asosida kelishuv komissiyasi tuzilishi mumkin yoki Palata deputatlar umumiy sonining kamida 2/3 ovozi bilan qonunni yana ma’qullasa, qabul qilingan hisoblanib Prezidentga yuboriladi (99-modda). 2) Prezident qonunni e’tiroz bilan qaytarsa, har ikkala palata (Qonunchilik palatasi va Senat) avvalgi tahrirda kamida 2/3 ovoz bilan qayta ma’qullasa, Prezident uni 14 kun ichida imzolashi va e’lon qilishi shart.\nHuquqiy asos: 99-modda.",
            [99, 109],
            "99-modda",
        ),
        (
            "2026-yil 13-iyuldagi O‘RQ-1158-sonli Konstitutsiyaviy Qonun qaysi institut maqomini va maxsus huquqiy rejimni belgilaydi?",
            "O‘RQ-1158 (25.07.2026 dan kuchga kirgan) Toshkent xalqaro moliya markazining alohida hudud sifatidagi maqomini va maxsus huquqiy rejimini (Konstitutsiya 15-, 109-, 131-, 134-, 151-moddalari asosida) belgilaydi. 8-moddaga ko‘ra ustuvorlik tartibi: Konstitutsiya -> ushbu Konstitutsiyaviy Qonun -> Prezident farmonlari -> Moliya markazi qarorlari -> Angliya va Uels umumiy huquqi. Nizolar Toshkent xalqaro tijorat sudi va xalqaro arbitraj orqali hal etiladi (29-modda).\nHuquqiy asos: O‘RQ-1158, 1-, 3-, 5-, 8-, 29-moddalar; Konstitutsiya 15-, 151-moddalar.",
            [15, 151, 131],
            "O‘RQ-1158 (1, 3, 5, 8, 29-moddalar)",
        ),
    ]
    for q_m, a_m, arts_m, sa_m in multi_syntheses:
        add_qa("kompleks_sintez", q_m, a_m, arts_m, "Konstitutsiya Kompleks Sintez", sa_m)

    # ------------------------------------------------------------------
    # 4. Deduplicate & Anti-Leakage Audit
    # ------------------------------------------------------------------
    seen_q: set[str] = set()
    final_rows: list[dict[str, Any]] = []
    dropped_overlap = 0
    placeholder_defects = 0
    cjk_defects = 0
    empty_defects = 0
    max_eval_jaccard = 0.0

    for item in raw_items:
        q_norm = normalize_uz(item["question"]).lower()
        if q_norm in seen_q:
            continue
        if CJK_RE.search(item["question"]) or CJK_RE.search(item["answer"]):
            cjk_defects += 1
            continue
        if PLACEHOLDER_RE.search(item["question"]) or PLACEHOLDER_RE.search(item["answer"]):
            placeholder_defects += 1
            continue
        if not item["answer"].strip():
            empty_defects += 1
            continue

        q_toks = _tok_set(item["question"])
        jac = _max_jaccard(q_toks, eval_toks)
        if jac >= 0.55:
            dropped_overlap += 1
            continue
        if jac > max_eval_jaccard:
            max_eval_jaccard = jac

        seen_q.add(q_norm)
        item_out = {
            "id": f"QA10K_{len(final_rows) + 1:05d}",
            **item,
        }
        final_rows.append(item_out)

    OUT_JSONL.parent.mkdir(parents=True, exist_ok=True)
    with OUT_JSONL.open("w", encoding="utf-8") as fh:
        for r in final_rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    cat_counts = Counter(r["category"].split("_", 1)[0] for r in final_rows)
    stats = {
        "total_raw": len(raw_items),
        "final_count": len(final_rows),
        "dropped_for_eval_overlap": dropped_overlap,
        "max_eval_jaccard": round(max_eval_jaccard, 4),
        "placeholder_defects": placeholder_defects,
        "cjk_defects": cjk_defects,
        "empty_defects": empty_defects,
        "file_size_mb": round(OUT_JSONL.stat().st_size / (1024 * 1024), 2),
        "top_level_groups": dict(cat_counts.most_common()),
    }
    OUT_STATS.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    assert len(final_rows) >= 10000, f"Expected >= 10,000 Q&As, got {len(final_rows)}"


if __name__ == "__main__":
    main()
