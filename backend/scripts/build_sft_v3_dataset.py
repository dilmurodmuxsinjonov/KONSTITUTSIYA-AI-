"""
Build SFT v3 dataset (~2,500–3,300 clean examples) for Qwen/Qwen3.5-2B with:
- Expanded coverage across ALL 66 official docs (18 Codes + 43 Laws + 5 Supreme Court Plenums + Constitution)
- Deep "Right + Statutory Limit ('Ha, lekin...')" boundary reasoning (conscience, speech, assembly, property, labor)
- True Multi-Turn Chat Dialogs ([system, user1, assistant1, user2] -> [assistant2]) matching runtime Ollama chat
- Distractor-resistance examples training the model to reject off-topic retrieved articles inside <tahlil>
- Strict group-disjoint 3-way split & ZERO leakage vs both `etalon_benchmark_40.json` and `competition_eval_v3.json`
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
sys.path.insert(0, str(ROOT / "backend" / "scripts"))

import build_sft_v2_dataset as v2  # noqa: E402
from app.agent.prompts import SYSTEM_PROMPT  # noqa: E402
from app.core.text_uz import cyrillic_to_latin, normalize_query_uz  # noqa: E402

RNG = random.Random(20261208)
COMP_EVAL_PATH = ROOT / "data" / "enriched" / "competition_eval_v3.json"

# Extend LAW_META with ALL newly added v3 Codes, Citizen Laws & Plenums
V3_LAW_META: dict[str, dict[str, Any]] = {
    **v2.LAW_META,
    "soliq_kodeksi": {"label": "Soliq kodeksi", "anchors": [63, 20, 149], "cap": 68},
    "fuqarolik_protsessual_kodeksi": {"label": "Fuqarolik protsessual kodeksi", "anchors": [55, 130, 134], "cap": 62},
    "iqtisodiy_protsessual_kodeksi": {"label": "Iqtisodiy protsessual kodeksi", "anchors": [65, 55, 130], "cap": 45},
    "mamuriy_sud_ishlari_kodeksi": {"label": "Ma'muriy sud ishlarini yuritish kodeksi", "anchors": [55, 40, 130], "cap": 45},
    "jinoyat_ijroiya_kodeksi": {"label": "Jinoyat-ijroiya kodeksi", "anchors": [26, 28, 128], "cap": 38},
    "uy_joy_kodeksi": {"label": "Uy-joy kodeksi", "anchors": [47, 41, 78], "cap": 42},
    "yer_kodeksi": {"label": "Yer kodeksi", "anchors": [68, 49, 41], "cap": 36},
    "shaharsozlik_kodeksi": {"label": "Shaharsozlik kodeksi", "anchors": [49, 47, 68], "cap": 30},
    "budjet_kodeksi": {"label": "Budjet kodeksi", "anchors": [148, 149, 93], "cap": 34},
    "bojxona_kodeksi": {"label": "Bojxona kodeksi", "anchors": [67, 63, 41], "cap": 48},
    "jinoyat_kodeksi": {"label": "Jinoyat kodeksi", "anchors": [25, 26, 28, 59], "cap": 58},
    "jinoyat_protsessual_kodeksi": {"label": "Jinoyat-protsessual kodeksi", "anchors": [27, 28, 29, 31, 55], "cap": 64},
    "fuqarolik_kodeksi_1_qism": {"label": "Fuqarolik kodeksi", "anchors": [41, 65, 66, 68], "cap": 54},
    "fuqarolik_kodeksi_2_qism": {"label": "Fuqarolik kodeksi", "anchors": [41, 55, 65], "cap": 56},
    "mamuriy_javobgarlik_kodeksi": {"label": "Ma'muriy javobgarlik to'g'risidagi kodeks", "anchors": [20, 27, 55, 59], "cap": 56},
    "mehnat_kodeksi_2022": {"label": "Mehnat kodeksi", "anchors": [42, 43, 44, 45], "cap": 64},
    "oila_kodeksi": {"label": "Oila kodeksi", "anchors": [76, 77, 78, 80], "cap": 46},
    "saylov_kodeksi": {"label": "Saylov kodeksi", "anchors": [128, 129, 92], "cap": 38},
    "ekstremizmga_qarshi_qonun": {"label": "Ekstremizmga qarshi kurashish to'g'risidagi Qonun", "anchors": [21, 71, 35], "cap": 24},
    "bola_huquqlari_qonun": {"label": "Bola huquqlarining kafolatlari to'g'risidagi Qonun", "anchors": [78, 50, 44], "cap": 26},
    "xotin_qizlar_himoyasi_qonun": {"label": "Xotin-qizlarni tazyiq va zo'ravonlikdan himoya qilish to'g'risidagi Qonun", "anchors": [58, 26, 76], "cap": 24},
    "pensiya_taminoti_qonun": {"label": "Fuqarolarning davlat pensiya ta'minoti to'g'risidagi Qonun", "anchors": [46, 55], "cap": 30},
    "talim_togrisida_qonun": {"label": "Ta'lim to'g'risidagi Qonun", "anchors": [50, 51, 52], "cap": 30},
    "nogironligi_bolgan_shaxslar_qonun": {"label": "Nogironligi bo'lgan shaxslarning huquqlari to'g'risidagi Qonun", "anchors": [50, 57, 46], "cap": 26},
    "korrupsiyaga_qarshi_qonun": {"label": "Korrupsiyaga qarshi kurashish to'g'risidagi Qonun", "anchors": [59, 95, 115], "cap": 24},
    "aholi_bandligi_qonun": {"label": "Aholi bandligi to'g'risidagi Qonun", "anchors": [42, 43], "cap": 28},
    "huquqbuzarliklar_profilaktikasi_qonun": {"label": "Huquqbuzarliklar profilaktikasi to'g'risidagi Qonun", "anchors": [27, 55, 78], "cap": 24},
    "axborot_erkinligi_qonun": {"label": "Axborot erkinligi prinsiplari va kafolatlari to'g'risidagi Qonun", "anchors": [33, 34, 81], "cap": 15},
    "yer_kompensatsiya_qonun": {"label": "Yer uchastkalarini jamoat ehtiyojlari uchun olib qo'yish to'g'risidagi Qonun", "anchors": [47, 68, 41], "cap": 28},
    "sud_hujjatlari_ijrosi_qonun": {"label": "Sud hujjatlari va boshqa organlar hujjatlarini ijro etish to'g'risidagi Qonun", "anchors": [55, 138], "cap": 30},
    "tadbirkorlik_kafolatlari_qonun": {"label": "Tadbirkorlik faoliyati erkinligining kafolatlari to'g'risidagi Qonun", "anchors": [65, 67, 55], "cap": 28},
    "vasiylik_homiylik_qonun": {"label": "Vasiylik va homiylik to'g'risidagi Qonun", "anchors": [77, 78, 80], "cap": 24},
    "yoshlarga_oid_qonun": {"label": "Yoshlarga oid davlat siyosati to'g'risidagi Qonun", "anchors": [79, 50, 42], "cap": 22},
    "davlat_boji_qonun": {"label": "Davlat boji to'g'risidagi Qonun", "anchors": [55, 63], "cap": 20},
    "vijdon_erkinligi_qonun": {"label": "Vijdon erkinligi va diniy tashkilotlar to'g'risidagi Qonun", "anchors": [35, 21, 71, 75], "cap": 30},
    "istemolchilar_huquqlari_qonun": {"label": "Iste'molchilarning huquqlarini himoya qilish to'g'risidagi Qonun", "anchors": [65, 55], "cap": 22},
    "murojaatlar_togrisida_qonun": {"label": "Murojaatlar to'g'risidagi Qonun", "anchors": [40, 55], "cap": 22},
    "shaxsga_doir_malumotlar_qonun": {"label": "Shaxsga doir ma'lumotlar to'g'risidagi Qonun", "anchors": [31, 33], "cap": 22},
    "advokatura_togrisida_qonun": {"label": "Advokatura to'g'risidagi Qonun", "anchors": [29, 141, 142], "cap": 20},
    "ichki_ishlar_organlari_qonun": {"label": "Ichki ishlar organlari to'g'risidagi Qonun", "anchors": [27, 31, 55], "cap": 22},
    "ombudsman_togrisida_qonun": {"label": "Ombudsman to'g'risidagi Qonun", "anchors": [56, 98, 93], "cap": 22},
    "fuqarolik_togrisida_qonun": {"label": "Fuqarolik to'g'risidagi Qonun", "anchors": [22, 23, 109], "cap": 22},
    "orq_1158_maxsus_huquqiy_rejim_2026": {"label": "O'RQ-1158 Konstitutsiyaviy Qonun", "anchors": [15, 109, 131, 134, 151], "cap": 20},
    "orq_982_vazirlar_mahkamasi_2024": {"label": "O'RQ-982 Vazirlar Mahkamasi Konstitutsiyaviy Qonuni", "anchors": [114, 115, 118, 119], "cap": 20},
    "orq_687_konstitutsiyaviy_sud": {"label": "O'RQ-687 Konstitutsiyaviy sud Qonuni", "anchors": [132, 133, 15], "cap": 22},
    "orq_737_favqulodda_holat": {"label": "O'RQ-737 Favqulodda holat Qonuni", "anchors": [93, 109, 131], "cap": 18},
    "sudlar_togrisida_qonun": {"label": "Sudlar to'g'risidagi Qonun", "anchors": [130, 134, 136, 138], "cap": 24},
    "prokuratura_togrisida_qonun": {"label": "Prokuratura to'g'risidagi Qonun", "anchors": [143, 144, 145], "cap": 20},
    "referendum_togrisida_qonun": {"label": "Referendum to'g'risidagi Qonun", "anchors": [9, 154, 128], "cap": 18},
}


def gen_expanded_codes_and_plenums(articles: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    """Generate clean, non-truncated Q&As across all 66 docs + all 5 Supreme Court Plenums."""
    items: list[dict[str, Any]] = []
    q_templates = [
        "{label}ning {hdr_clean} bo‘yicha amaldagi tartib qanday va bu qaysi konstitutsiyaviy normaga tayanadi?",
        "Amaliyotda {label} ({mod}-modda) talabi qanday qo‘llaniladi hamda Konstitutsiya bilan qanday bog‘lanadi?",
        "{label} bo‘yicha «{hdr_topic}» masalasida qanday huquqiy qoida belgilangan?",
        "Фуқаро {label} ({mod}-модда) бўйича «{hdr_topic}» масаласида қандай ҳуқуқий кафолатга эга?",
    ]

    for slug, meta in V3_LAW_META.items():
        fpath = v2.LIB_DIR / f"{slug}.json"
        if not fpath.exists():
            continue
        data = json.loads(fpath.read_text(encoding="utf-8"))
        usable = []
        for c in data.get("clauses", []):
            hdr = v2.latin_clean(c.get("header", ""))
            paras = [v2.latin_clean(p) for p in c.get("paragraphs", []) if len(p.strip()) >= 35]
            if not hdr or not paras:
                continue
            body = " ".join(paras)
            if len(body) < 100:
                continue
            m_mod = re.match(r"^(\d+(?:[¹²³⁴⁵⁶⁷⁸⁹]+|-\d+)?)\s*-\s*modda", hdr, flags=re.I)
            if not m_mod:
                continue
            usable.append((m_mod.group(1), hdr, body))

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
            hdr_topic = re.sub(r"^\d+[^\s]*\s*-\s*modda[.\s]*", "", hdr, flags=re.I).strip() or hdr
            tpl = q_templates[idx % len(q_templates)]
            q = tpl.format(
                label=v2.latin_to_cyrillic_uz(label) if idx % 4 == 3 else label,
                hdr_clean=hdr,
                mod=mod_num,
                hdr_topic=v2.latin_to_cyrillic_uz(hdr_topic.lower()) if idx % 4 == 3 else hdr_topic.lower(),
            )
            distilled = v2.first_sentences(body, max_chars=430, skip_prefix=True)
            if not distilled or len(distilled) < 48:
                continue
            code_note = f"[{label} | {hdr}]\n{body[:380]}"
            d_list: list[int] = []
            prompt = v2.build_rag_prompt(
                q,
                articles,
                [anchor],
                v2.INST_SITUATIONAL if idx % 2 == 0 else v2.INST_FACTUAL,
                code_notes=[code_note],
                distractor_first_prob=0.42,
                out_distractors=d_list,
            )
            tahlil = (
                f"{label} {mod_num}-moddasi aniq me’yoriy tartibni, Konstitutsiyaning {anchor}-moddasi esa asosiy konstitutsiyaviy kafolatni belgilaydi"
                + (f" ({d_list[0]}-modda esa bu savolga oid emas)." if d_list else ".")
            )
            javob = (
                f"{hdr_topic} yuzasidan amaldagi qonunchilik aniq tartib o‘rnatgan. "
                f"Xususan, {distilled[0].lower() + distilled[1:] if len(distilled) > 1 else distilled}\n\n"
                f"Huquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {anchor}-moddasi hamda {label}ning {mod_num}-moddasi."
            )
            items.append(v2.make_example(f"v3_law_{slug}_{idx}", f"law:{slug}:{mod_num}", f"v3_kodeks_{slug}", prompt, tahlil, javob, q))

    # Add Supreme Court Plenum numbered interpretations across ALL 5 Plenums
    plenum_configs = [
        ("oliy_sud_plenum_16_konstitutsiya_sharh_2023", "Oliy sud Plenumining 16-sonli qarori", [15, 55, 29]),
        ("oliy_sud_plenum_uy_joy_nizolari", "Oliy sud Plenumining Uy-joy nizolari bo'yicha 22-sonli qarori", [47, 55, 68]),
        ("oliy_sud_plenum_mehnat_shartnomasi_2023", "Oliy sud Plenumining Mehnat shartnomasi bo'yicha 26-sonli qarori", [42, 43, 55]),
        ("oliy_sud_plenum_manaviy_zarar", "Oliy sud Plenumining Ma'naviy zararni qoplash bo'yicha 7-sonli qarori", [55, 56, 26]),
        ("oliy_sud_plenum_himoya_huquqi", "Oliy sud Plenumining Himoya huquqi bo'yicha 17-sonli qarori", [29, 27, 28]),
    ]
    for slug, pl_label, anchors in plenum_configs:
        fpath = v2.LIB_DIR / f"{slug}.json"
        if not fpath.exists():
            continue
        data = json.loads(fpath.read_text(encoding="utf-8"))
        for idx, c in enumerate(data.get("clauses", [])[:22]):
            hdr = v2.latin_clean(c.get("header", ""))
            body = " ".join(v2.latin_clean(p) for p in c.get("paragraphs", []))
            if not re.match(r"^\d", hdr) or len(body) < 110:
                continue
            distilled = v2.first_sentences(body, max_chars=430, skip_prefix=True)
            if not distilled or len(distilled) < 50:
                continue
            anchor = anchors[idx % len(anchors)]
            q = f"{pl_label}ning {hdr}ida sudlar uchun qanday asosiy huquqiy tushuntirish berilgan?"
            code_note = f"[{pl_label} | {hdr}]\n{body[:380]}"
            prompt = v2.build_rag_prompt(q, articles, [anchor], v2.INST_SITUATIONAL, code_notes=[code_note], distractor_first_prob=0.35)
            tahlil = f"Kontekstda {pl_label} {hdr}i va Konstitutsiyaning {anchor}-moddasi keltirilgan."
            javob = (
                f"{pl_label} sud amaliyoti uchun muhim tushuntirishni belgilaydi. "
                f"Jumladan, {distilled[0].lower() + distilled[1:] if len(distilled) > 1 else distilled}\n\n"
                f"Huquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {anchor}-moddasi hamda {pl_label} ({hdr})."
            )
            items.append(v2.make_example(f"v3_pl_{slug}_{idx}", f"plenum:{slug}:{idx}", "v3_oliy_sud_plenumi", prompt, tahlil, javob, q))

    return items


# Balanced "Right + Statutory Limit ('Ha, lekin...')" & Boundary Scenarios (Zero overlap with competition_eval_v3)
V3_BOUNDARY_AND_REASONING: list[dict[str, Any]] = [
    {
        "group": "v3_bound:conscience_limits_general",
        "cat": "v3_mantiqiy_chegara_huquq",
        "gold": [35, 21, 71, 75],
        "code": "[QONUNIY CHEKLOV ME'YORI]: Konstitutsiya 35-modda vijdon erkinligini kafolatlaydi; biroq 21, 71, 75-moddalar hamda Vijdon erkinligi Qonuni 4–7-moddalar va JK 216, 216¹-moddalar axloq, sog'liqqa tajovuz, adovat, ekstremizm va nolegal sektalarni taqiqlaydi.",
        "q": "Fuqaro xohlagan e’tiqodni tanlashga haqli ekan, ekstremistik g‘oyalar tarqatuvchi yoki odamlar sog‘lig‘iga xavf soluvchi yashirin diniy oqimga kirib harakat qilishga ham ruxsat beriladimi?",
        "t": "35-modda shaxsiy e’tiqod erkinligini kafolatlaydi; ammo 21-, 71- va 75-moddalar sog‘liq, ijtimoiy axloqqa tajovuz, adovat targ‘ibi hamda maxfiy/nolegal diniy birlashmalar tuzishni qat’iy taqiqlaydi (28-modda bu yerda aloqador emas).",
        "j": "Shaxsning ichki e’tiqod va vijdon erkinligi kafolatlangan (har kim xohlagan dinga e’tiqod qilishi yoki e’tiqod qilmasligi mumkin), biroq bu erkinlik mutlaq cheksiz emas. Agar diniy oqim yoki harakat fuqarolarning sog‘lig‘i va ijtimoiy axloqiga tajovuz qilsa, diniy adovat va ekstremizmni targ‘ib etsa yoxud ro‘yxatdan o‘tmagan maxfiy sekta/tashkilot sifatida faoliyat yuritsa, bu qonun bilan qat’iyan taqiqlanadi va jinoiy javobgarlikka sabab bo‘ladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 35-, 21-, 71- va 75-moddalari, Vijdon erkinligi va diniy tashkilotlar to‘g‘risidagi Qonunning 4-, 7-moddalari hamda Jinoyat kodeksining 216-, 216¹-moddalari.",
        "distractors": [28],
    },
    {
        "group": "v3_bound:cult_minor_involvement",
        "cat": "v3_mantiqiy_chegara_huquq",
        "gold": [35, 21, 78],
        "code": "Vijdon erkinligi Qonuni 4-modda & JK 216¹-modda: Voyaga yetmaganlarni ota-onasi roziligisiz diniy tashkilotlarga va nolegal oqimlarga jalb etish taqiqlanadi.",
        "q": "Vijdon erkinligini ro‘kach qilib, ota-onaning xohishiga qarshi ravishda voyaga yetmagan bolalarni ro‘yxatdan o‘tmagan diniy oqim yig‘ilishlariga jalb qilish mumkinmi?",
        "t": "35-modda diniy qarashlarni majburan singdirishni man etadi; Vijdon erkinligi Qonuni 4-modda va JK 216¹-modda voyaga yetmaganlarni nolegal oqimga jalb etishni taqiqlaydi.",
        "j": "Yo‘q, bu mutlaqo taqiqlanadi va jinoyat sifatida jazolanadi. Har kim vijdon erkinligiga ega bo‘lsa-da, diniy qarashlarni majburan singdirishga yo‘l qo‘yilmaydi hamda voyaga yetmaganlarni ularning va ota-onasining irodasiga zid tarzda diniy tashkilotlarga yoki nolegal oqim/sektalarga jalb qilish Jinoyat kodeksining 216¹-moddasi bo‘yicha og‘ir javobgarlik keltirib chiqaradi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 35-, 21-, 78-moddalari, Vijdon erkinligi Qonunining 4-moddasi hamda JKning 216¹-moddasi.",
        "distractors": [28],
    },
    {
        "group": "v3_bound:missionary_proselytism",
        "cat": "v3_mantiqiy_chegara_huquq",
        "gold": [35, 75, 21],
        "code": "Vijdon erkinligi Qonuni 7-modda & JK 216²-modda: Missionerlik va bir dindagilarni boshqa dinga o'tkazishga qaratilgan prozelitizm taqiqlanadi.",
        "q": "O‘zbekistonda har bir fuqaro o‘z diniga e’tiqod qilishi mumkin bo‘lsa, boshqa din vakillarini bosim yoki targ‘ibot yo‘li bilan o‘z diniga og‘dirish (missionerlik) ham qonuniy hisoblanadimi?",
        "t": "35-modda shaxsiy e’tiqodni kafolatlaydi va majburiy singdirishni man etadi; Vijdon erkinligi Qonuni 7-modda va JK 216² missionerlik/prozelitizmni taqiqlaydi.",
        "j": "Ha, shaxsiy e’tiqod erkinligi ta’minlangan, biroq boshqalarga diniy qarashlarni majburan singdirish, shuningdek missionerlik va bir konfessiya dindorlarini boshqasiga kiritishga qaratilgan prozelitizm faoliyati qonun bilan taqiqlanadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 35-, 21-, 75-moddalari, Vijdon erkinligi Qonunining 7-moddasi hamda JKning 216²-moddasi.",
        "distractors": [132],
    },
    {
        "group": "v3_bound:speech_defamation_limit",
        "cat": "v3_mantiqiy_chegara_huquq",
        "gold": [33, 21, 26],
        "code": "JK 139-140-moddalar va 244⁶-modda: Fikr va so'z erkinligi tuhmat, haqorat va jamoat xavfsizligiga tahdid soluvchi yolg'on axborot tarqatish huquqini bermaydi.",
        "q": "Konstitutsiya so‘z va axborot tarqatish erkinligini bergan bo‘lsa, jurnalist yoki fuqaro asossiz tuhmat ma’lumotlarni e’lon qilgani uchun ham javobgar bo‘lmaydimi?",
        "t": "33-modda so‘z erkinligini kafolatlaydi, ammo 21-modda va 26-modda boshqalar sha’ni/qadr-qimmatini himoyalash uchun cheklov belgilaydi.",
        "j": "Yo‘q, so‘z erkinligi boshqa shaxsning sha’ni, qadr-qimmati va obro‘sini kamsitish huquqini bermaydi. Inson o‘z huquqlarini amalga oshirishda boshqalarning huquq va manfaatlariga putur yetkazmasligi shart bo‘lib, tuhmat, haqorat yoki jamoat tartibiga tahdid soluvchi yolg‘on axborot tarqatish ma’muriy va jinoiy javobgarlikka sabab bo‘ladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 33-, 21-, 26-moddalari hamda Jinoyat kodeksining 139–140- va 244⁶-moddalari.",
        "distractors": [28],
    },
    {
        "group": "v3_bound:rally_public_safety",
        "cat": "v3_mantiqiy_chegara_huquq",
        "gold": [38, 21],
        "code": "Konstitutsiya 38-modda 2-qism: Hokimiyat organlari faqat xavfsizlik nuqtai nazaridan yig'ilish va mitinglarni to'xtatish yoki taqiqlash huquqiga ega.",
        "q": "Fuqarolar tinch yig‘ilishlar va namoyishlar o‘tkazishga haqli ekan, davlat organlari buni hech qanday vaziyatda vaqtincha to‘xtata olmaydimi?",
        "t": "38-modda fuqarolarga ijtimoiy faollik (miting, yig‘ilish) huquqini beradi, biroq 2-qismida faqat xavfsizlik nuqtai nazaridan to‘xtatish/taqiqlash chegarasi qo‘yilgan.",
        "j": "Umumiy qoidaga ko‘ra, fuqarolar o‘z ijtimoiy faolligini mitinglar, yig‘ilishlar va namoyishlar shaklida amalga oshirish huquqiga ega. Biroq hokimiyat organlari bu tadbirlar o‘tkazilishini asosli ravishda, ya’ni faqat jamoat xavfsizligi va jamoat tartibi nuqtai nazaridan to‘xtatish yoki taqiqlash huquqiga ega.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 38-moddasi va 21-moddasi 3-qismi.",
        "distractors": [71],
    },
    {
        "group": "v3_bound:tax_dispute_rule",
        "cat": "v3_mantiqiy_chegara_huquq",
        "gold": [63, 20],
        "code": "Soliq kodeksi 13-modda: Soliq to'g'risidagi qonunchilik hujjatlarining barcha bartaraf etib bo'lmaydigan qarama-qarshiliklari soliq to'lovchining foydasiga talqin qilinadi.",
        "q": "Fuqarolar soliq to‘lashga majbur ekan, soliq qonunchiligida tushunarsiz ikki xil talqin chiqqanda ham har doim davlat organi foydasiga soliq undiriladimi?",
        "t": "63-modda soliq to‘lash majburiyatini va adolatlilikni belgilaydi; 20-modda 5-qismi hamda Soliq kodeksi barcha noaniqliklarni inson/soliq to‘lovchi foydasiga talqin qiladi.",
        "j": "Yo‘q, unday emas. Garchi barcha fuqarolar qonun bilan belgilangan soliq va yig‘imlarni to‘lashga majbur bo‘lsalar-da, inson bilan davlat organlari munosabatlarida qonunchilikda yuzaga keladigan barcha ziddiyatlar va bartaraf etib bo‘lmaydigan noaniqliklar inson (soliq to‘lovchi) foydasiga talqin etiladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 63-moddasi, 20-moddasi 5-qismi hamda Soliq kodeksi.",
        "distractors": [148],
    },
    {
        "group": "v3_bound:land_expropriation_condition",
        "cat": "v3_mantiqiy_chegara_huquq",
        "gold": [68, 47, 41],
        "code": "Yer uchastkalarini kompensatsiya evaziga jamoat ehtiyojlari uchun olib qo'yish Qonuni: Olib qo'yish faqat Kengash qarori, kelishuv yoki sud qarori va OLDINDAN teng qiymatli kompensatsiya bilan bo'ladi.",
        "q": "Yer xususiy mulk bo‘lishi mumkin ekan, jamoat ehtiyojlari (yo‘l yoki maktab qurish) uchun yer uchastkasi umuman olib qo‘yilmasligi kerakmi?",
        "t": "68-modda yerning xususiy mulk bo‘lishini, 41 va 47-moddalar esa jamoat ehtiyojlari uchun olib qo‘yishning qat’iy shartini (qonun + oldindan teng qiymatda kompensatsiya) belgilaydi.",
        "j": "Yer qonunda nazarda tutilgan hollarda xususiy mulk bo‘lishi mumkin va mulk daxlsizdir. Shu bilan birga, davlat va jamiyat ehtiyojlari uchun yer uchastkasi qonunda belgilangan tartibda olib qo‘yilishi mumkin, lekin buning majburiy sharti — mulkdorga yetkazilgan zarar va mulk qiymati bozor bahosida oldindan hamda teng qiymatda to‘liq qoplanishidir.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 68-, 47-, 41-moddalari va Yer uchastkalarini kompensatsiya evaziga olib qo‘yish to‘g‘risidagi Qonun.",
        "distractors": [49],
    },
    {
        "group": "v3_bound:teen_safe_summer_job",
        "cat": "v3_mantiqiy_chegara_huquq",
        "gold": [44, 78],
        "code": "Mehnat kodeksi 118- va 411-moddalar: 15 yoshdan boshlab ota-ona roziligi bilan o'qishdan bo'sh vaqtda sog'liqqa zararsiz yengil ishga ruxsat beriladi; og'ir/tungi ish taqiqlanadi.",
        "q": "Voyaga yetmaganlar mehnati taqiqlangan bo‘lsa, 15 yoshli maktab o‘quvchisi ota-onasining roziligi bilan ta’tilda bog‘da yengil va xavfsiz ishda ishlashi ham qonunbuzarlikmi?",
        "t": "44-modda 2-qismi bolaning sog‘lig‘i, axloqi va ta’limiga xavf soluvchi mehnatni taqiqlaydi; Mehnat kodeksi 118-moddasi yengil va o‘qishga xalaqit bermaydigan ishga 15 yoshdan ota-ona roziligi bilan ruxsat beradi.",
        "j": "Yo‘q, bunday holat qonunbuzarlik emas. Konstitutsiya aynan bolaning sog‘lig‘iga, xavfsizligiga, ma’naviy rivojlanishiga va ta’lim olishiga xavf soladigan bolalar mehnatini taqiqlaydi. Mehnat kodeksiga ko‘ra, 15 yoshga to‘lgan shaxs ota-onasining yozma roziligi bilan sog‘lig‘iga va ta’limiga zarar yetkazmaydigan yengil ishni bajarishi mumkin.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 44-moddasi 2-qismi, 78-moddasi hamda Mehnat kodeksining 118-moddasi.",
        "distractors": [45],
    },
    {
        "group": "v3_bound:housing_landlord_vs_tenant",
        "cat": "v3_mantiqiy_chegara_huquq",
        "gold": [47, 55],
        "code": "Uy-joy kodeksi & FPK: Uy egasi ijarachi shartnomani buzsa ham o'zboshimchalik bilan qishda ko'chaga chiqara olmaydi — nizo faqat sud qarori orqali hal qilinadi.",
        "q": "Uy egasi ijarachi ijara pulini 1 oy kechiktirgani uchun qulfini buzib, uning narsalarini o‘zboshimchalik bilan ko‘chaga tashlab chiqarishi qonuniymi?",
        "t": "47-modda 2-qism hech kim sudning qarorisiz uy-joyidan mahrum etilmasligini kafolatlaydi; mulkiy nizo sud orqali (55-modda, Uy-joy kodeksi) hal etiladi.",
        "j": "Yo‘q, uy egasining bunday o‘zboshimchalik harakati noqonuniy. Garchi mulk huquqi egasiga tegishli bo‘lsa va ijara pulini undirish huquqi mavjud bo‘lsa-da, hech kimni sudning qarorisiz uy-joydan majburan ko‘chirish mumkin emas; ijara nizosi sud tartibida ko‘rib chiqilishi lozim.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 47-moddasi 2-qismi, 55-moddasi hamda Uy-joy kodeksi.",
        "distractors": [41],
    },
    {
        "group": "v3_bound:extradition_vs_domestic_trial",
        "cat": "v3_mantiqiy_chegara_huquq",
        "gold": [23, 28],
        "code": "JK 12-modda & JPK: O'zbekiston fuqarosi boshqa davlatga berilmaydi, lekin chet elda sodir etgan jinoyati uchun O'zbekiston sudi oldida javobgar bo'lishi mumkin.",
        "q": "O‘zbekiston fuqarosi chet elda jinoyat qilib yurtga qaytib kelsa va davlat uni o‘sha mamlakatga topshirmasa, demak u umuman jazosiz qoladimi?",
        "t": "23-modda fuqaroni boshqa davlatga berib yuborishni taqiqlaydi, biroq bu jazosizlik degani emas — shaxs O‘zbekiston Jinoyat kodeksi bo‘yicha o‘z yurtimizda javobgarlikka tortilishi mumkin.",
        "j": "Yo‘q, jazosiz qolmaydi. O‘zbekiston Respublikasi fuqarosi boshqa davlatga berib yuborilishi (ekstraditsiya qilinishi) mumkin emas, biroq u chet elda sodir etgan jinoyati uchun O‘zbekiston qonunlari asosida milliy tergov va sud organlari tomonidan aybsizlik prezumpsiyasi kafolatlari bilan javobgarlikka tortilishi mumkin.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 23- va 28-moddalari hamda Jinoyat kodeksining 12-moddasi.",
        "distractors": [22],
    },
]


MULTI_TURN_SCENARIOS: list[dict[str, Any]] = [
    {
        "group": "mt:detention_lawyer",
        "art": 27, "followup_art": 29,
        "code": "JPK 49- va 226-moddalari: 48 soat chegarasi; ushlangan paytdan davlat hisobidan advokat kafolati.",
        "u1": "Shaxsni sud qarorisiz eng ko‘pi bilan necha soat ushlab turish mumkin?",
        "a1": "<tahlil>\n27-modda 3-qismi sud qarorisiz ushlab turish muddatini ko‘pi bilan 48 soat etib belgilaydi.\n</tahlil>\n<javob>\nShaxs sudning qarorisiz qirq sakkiz (48) soatdan ortiq muddat ushlab turilishi mumkin emas.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 27-moddasi 3-qismi.\n</javob>",
        "u2": "Agar ushlangan shaxsning advokat yollashga puli bo‘lmasa-chi?",
        "t2": "Avvalgi savolda ushlash muddati (27-modda) muhokama qilindi; davomiy savolda 29-modda 2-qismi bo‘yicha davlat hisobidan bepul yuridik yordam kafolati tekshiriladi.",
        "j2": "Qonunda nazarda tutilgan hollarda malakali yuridik yordam davlat hisobidan bepul ko‘rsatiladi. Shaxs ushlangan paytdan e’tiboran o‘z tanloviga ko‘ra yoki davlat hisobidan tayinlangan advokat yordamidan foydalanish huquqiga ega.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 29-moddasi 1–2-qismlari hamda 27-moddasi.",
    },
    {
        "group": "mt:conscience_sector",
        "art": 35, "followup_art": 71,
        "code": "Konstitutsiya 21-, 71-, 75-moddalar; Vijdon erkinligi Qonuni 4-, 7-moddalar; JK 216-modda.",
        "u1": "Konstitutsiyaga ko‘ra har kim xohlagan diniga e’tiqod qilishga haqlimi?",
        "a1": "<tahlil>\n35-modda hamma uchun vijdon erkinligini va xohlagan dinga e’tiqod qilish huquqini kafolatlaydi.\n</tahlil>\n<javob>\nHa, hamma uchun vijdon erkinligi kafolatlanadi va har kim xohlagan dinga e’tiqod qilish yoki hech qaysi dinga e’tiqod qilmaslik huquqiga ega.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 35-moddasi.\n</javob>",
        "u2": "Agar odamlar ro‘yxatdan o‘tmagan yashirin diniy sekta tuzib faoliyat yuritsa ham mumkinmi?",
        "t2": "Oldingi savoldagi 35-moddadan farqli o‘laroq, yashirin/nolegal diniy tashkilot tuzish 71- va 75-moddalar hamda Vijdon erkinligi Qonuni va JK 216-modda bilan taqiqlangan.",
        "j2": "Yo‘q, mumkin emas. Diniy tashkilotlar faqat qonunda belgilangan tartibda ro‘yxatdan o‘tib faoliyat yuritishi shart (75-modda); maxfiy jamiyatlar va adovat yoki ijtimoiy axloqqa tajovuz qiluvchi nolegal diniy oqim/sektalar tuzish hamda ularda qatnashish qat’iyan taqiqlanadi va jinoiy javobgarlikka sabab bo‘ladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 21-, 71-, 75-moddalari, Vijdon erkinligi Qonunining 4-moddasi va Jinoyat kodeksining 216-moddasi.",
    },
    {
        "group": "mt:snos_compensation",
        "art": 47, "followup_art": 68,
        "code": "Yer uchastkalarini kompensatsiya evaziga olib qo'yish Qonuni: oldindan to'liq qoplash va sud himoyasi.",
        "u1": "Davlat ehtiyoji uchun uy-joyni buzishda qanday majburiy talab qo‘yilgan?",
        "a1": "<tahlil>\n47-modda sud qarorisiz uy-joydan mahrum etmaslikni va oldindan teng qiymatda kompensatsiya berishni talab qiladi.\n</tahlil>\n<javob>\nHech kim sudning qarorisiz uy-joyidan mahrum etilishi mumkin emas va mulkdorga zarar oldindan hamda teng qiymatda qoplanishi shart.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 47-moddasi.\n</javob>",
        "u2": "Agar yerim ham bor bo‘lsa, yer uchun ham alohida tovon berilishi shartmi?",
        "t2": "Davomiy savolda 47-moddaga qo‘shimcha ravishda 68-modda va 41-modda (yer huquqlari va teng qiymatli kompensatsiya) qo‘llaniladi.",
        "j2": "Ha, agar yer uchastkasi xususiy mulk huquqi yoki qonuniy egalikda bo‘lsa, jamoat ehtiyojlari uchun olib qo‘yilganda ham uy-joy, ham yer bilan bog‘liq zarar va bozor qiymati qonunga muvofiq oldindan hamda teng qiymatda qoplanishi shart.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 68-, 47-, 41-moddalari va Yer uchastkalarini kompensatsiya evaziga olib qo‘yish to‘g‘risidagi Qonun.",
    },
    {
        "group": "mt:presumption_silence",
        "art": 28, "followup_art": 26,
        "code": "JPK 23- va 112-moddalar: aybsizlik prezumpsiyasi, sukut saqlash va qiynoq taqiqi.",
        "u1": "Gumon qilinuvchi o‘zining aybsizligini o‘zi isbotlashi kerakmi?",
        "a1": "<tahlil>\n28-modda 3-qismi shaxs o‘z aybsizligini isbotlashga majbur emasligini belgilaydi.\n</tahlil>\n<javob>\nYo‘q, gumon qilinuvchi yoki ayblanuvchi o‘zining aybsizligini isbotlashi shart emas va istalgan vaqtda sukut saqlash huquqidan foydalanishi mumkin.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 28-moddasi 3-qismi.\n</javob>",
        "u2": "Agar tergovchi sukut saqlagani uchun urib ko‘rsatma olishga harakat qilsa-chi?",
        "t2": "Sukut huquqidan keyingi bosim va zo‘ravonlik holatida 26-modda 2-qism (qiynoqlar taqiqi) va 29-modda 4-qism (noqonuniy dalilning yaroqsizligi) ishlaydi.",
        "j2": "Hech kim qiynoqqa solinishi, zo‘ravonlikka yoki shafqatsiz yoxud inson sha’ni va qadr-qimmatini kamsituvchi muomalaga duchor etilishi mumkin emas. Qonunni buzgan holda bosim ostida olingan ko‘rsatmalardan odil sudlovni amalga oshirishda dalil sifatida foydalanishga yo‘l qo‘yilmaydi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 26-moddasi 2-qismi va 29-moddasi 4-qismi.",
    },
    {
        "group": "mt:labor_vacation",
        "art": 42, "followup_art": 45,
        "code": "Mehnat kodeksi 217- va 231-moddalar: yillik haq to'lanadigan mehnat ta'tili huquqi.",
        "u1": "Fuqaroning munosib mehnat va adolatli ish haqi olish huquqi qaysi moddada berilgan?",
        "a1": "<tahlil>\n42-modda munosib mehnat qilish, ish va kasb tanlash hamda adolatli haq olish huquqini kafolatlaydi.\n</tahlil>\n<javob>\nHar kim munosib mehnat qilish, xavfsizlik va gigiyena talablariga javob beradigan sharoitlarda ishlash hamda mehnatga adolatli haq olish huquqiga ega.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 42-moddasi.\n</javob>",
        "u2": "Xodim yil davomida ishlab, haq to‘lanadigan mehnat ta’tiliga chiqishi ham kafolatlanganmi?",
        "t2": "Dam olish va haq to‘lanadigan ta’til huquqi keyingi modda — 45-modda hamda Mehnat kodeksi bilan tartibga solinadi.",
        "j2": "Ha, yollanib ishlovchi barcha fuqarolar dam olish huquqiga ega bo‘lib, ularga ish vaqtining davomiyligi, dam olish va bayram kunlari hamda har yili haq to‘lanadigan mehnat ta’tili qonun bilan kafolatlanadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 45-moddasi va Mehnat kodeksi.",
    },
    {
        "group": "mt:tax_ambiguity",
        "art": 63, "followup_art": 20,
        "code": "Soliq kodeksi 13-modda & Konstitutsiya 20-modda 5-qismi: ziddiyatlar inson foydasiga hal etiladi.",
        "u1": "Fuqarolarning soliq to‘lash burchi haqidagi qoida Konstitutsiyaning qaysi moddasida yozilgan?",
        "a1": "<tahlil>\n63-modda qonun bilan belgilangan soliqlar va yig‘imlarni to‘lash burchini belgilaydi.\n</tahlil>\n<javob>\nFuqarolar qonun bilan belgilangan soliqlar va yig‘imlarni to‘lashga majburdirlar; soliq va yig‘imlar adolatli bo‘lishi kerak.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 63-moddasi.\n</javob>",
        "u2": "Agar soliq qonunidagi modda noaniq bo‘lib, ikki xil tushunilsa kimga foydali talqin qilinadi?",
        "t2": "Davomiy savolda 20-modda 5-qismi hamda Soliq kodeksi 13-moddasidagi 'noaniqliklar inson foydasiga talqin etiladi' prinsipi qo‘llaniladi.",
        "j2": "Inson bilan davlat organlarining o‘zaro munosabatlarida yuzaga keladigan qonunchilikdagi barcha ziddiyatlar va noaniqliklar inson (soliq to‘lovchi) foydasiga talqin etiladi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 20-moddasi 5-qismi, 63-moddasi va Soliq kodeksi.",
    },
    {
        "group": "mt:appeal_international",
        "art": 55, "followup_art": 133,
        "code": "O'RQ-687 Konstitutsiyaviy sud Qonuni: fuqaro konstitutsiyaviy shikoyati va xalqaro organlarga murojaat.",
        "u1": "Fuqaro o‘z huquqlarini himoya qilish uchun sudga murojaat qilishi mumkinmi?",
        "a1": "<tahlil>\n55-modda har kimga o‘z huquq va erkinliklarini sud orqali himoya qilish kafolatini beradi.\n</tahlil>\n<javob>\nHa, har kimga o‘z huquq va erkinliklarini sud orqali himoya qilish hamda davlat organlarining qonunga xilof qarorlari ustidan sudga shikoyat qilish huquqi kafolatlanadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 55-moddasi.\n</javob>",
        "u2": "Milliy sudlarning barcha bosqichlaridan foydalanib bo‘lgandan keyin Konstitutsiyaviy sudga ham yozsa bo‘ladimi?",
        "t2": "133-modda 4-qismi sudda ko‘rilgan aniq ishda qo‘llanilgan qonun Konstitutsiyaga zid bo‘lsa Konstitutsiyaviy sudga murojaat qilish huquqini beradi.",
        "j2": "Ha, agar sud himoyasining boshqa barcha vositalaridan foydalanib bo‘lingan bo‘lsa va fuqaroning ishida qo‘llanilgan qonun Konstitutsiyaga muvofiq emas deb hisoblansa, u Konstitutsiyaviy sudga shikoyat bilan murojaat qilishga haqli (shuningdek 55-modda bo‘yicha xalqaro huquqni himoya qiluvchi organlarga ham murojaat qilishi mumkin).\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 133-moddasi 4-qismi va 55-moddasi.",
    },
    {
        "group": "mt:child_inclusive_edu",
        "art": 50, "followup_art": 78,
        "code": "Ta'lim to'g'risidagi Qonun & Nogironligi bo'lgan shaxslar Qonuni: inklyuziv ta'lim kafolati.",
        "u1": "Umumiy o‘rta ta’lim majburiy va bepulmi?",
        "a1": "<tahlil>\n50-modda davlat bepul umumiy o‘rta ta’lim olishni kafolatlashini belgilaydi.\n</tahlil>\n<javob>\nHa, davlat bepul umumiy o‘rta ta’lim va boshlang‘ich professional ta’lim olishni kafolatlaydi va umumiy o‘rta ta’lim majburiydir.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 50-moddasi.\n</javob>",
        "u2": "Nogironligi bor bolalarga ham oddiy maktablarda inklyuziv o‘qish huquqi berilganmi?",
        "t2": "50-modda 6-qismi alohida ta’lim ehtiyojli bolalar uchun inklyuziv ta’limni, 78-modda esa bola huquqlari himoyasini mustahkamlaydi.",
        "j2": "Ha, alohida ta’lim ehtiyojlariga ega bo‘lgan bolalar uchun umumiy ta’lim tashkilotlarida inklyuziv ta’lim va tarbiya tashkil etilishi Konstitutsiya bilan to‘g‘ridan-to‘g‘ri ta’minlanadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 50-moddasi 6-qismi va 78-moddasi.",
    },
]


def gen_part_and_distractor_matrix(articles: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    """Generate colloquial + Cyrillic + fine-grained part/distractor hardening examples across key articles."""
    items: list[dict[str, Any]] = []
    # Part-level fine-grained examples from multi-part articles
    for art_n in sorted(articles.keys()):
        if art_n == 0:
            continue
        art = articles[art_n]
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", art["full_text"]).strip()) if 45 <= len(s.strip()) <= 360]
        if len(sents) < 2 or art_n % 2 != 0:
            continue
        part_txt = sents[min(1, len(sents) - 1)]
        q_lat = f"Konstitutsiyaning {art_n}-moddasi ({art['chapter_title']}) ikkinchi/keyingi bandlarida qanday muhim qo‘shimcha kafolat belgilangan?"
        prompt = v2.build_rag_prompt(q_lat, articles, [art_n], v2.INST_FACTUAL, distractor_first_prob=0.55)
        tahlil = f"{art_n}-modda matnining asosiy qismi va keyingi qoidasi tekshirildi; chalg‘ituvchi moddalar rad etildi."
        javob = f"Konstitutsiyaviy normaga ko‘ra, {part_txt[0].lower() + part_txt[1:]}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_n}-moddasi."
        items.append(v2.make_example(f"v3_subpart_{art_n}", f"const:art_{art_n}", "v3_qism_chuqur", prompt, tahlil, javob, q_lat))

        if art_n % 4 == 1:
            q_cyr = v2.latin_to_cyrillic_uz(f"Конституциянинг {art_n}-моддаси бўйича қандай муҳим қоида назарда тутилган?")
            p_cyr = v2.build_rag_prompt(q_cyr, articles, [art_n], v2.INST_FACTUAL, distractor_first_prob=0.45)
            items.append(v2.make_example(f"v3_subpart_{art_n}_cyr", f"const:art_{art_n}", "v3_kirill_qism", p_cyr, tahlil, javob, q_cyr))

    # Expanded distractor-hardened pairs (especially fixing Art. 28 / Art. 132 over-selection)
    confused_pairs = [
        (35, 28, "Vijdon erkinligi va e’tiqod huquqi haqida Konstitutsiya qanday kafolat bergan?"),
        (21, 132, "Inson huquq va erkinliklari qaysi maqsadlarda va qanday tartibda cheklanishi mumkin?"),
        (71, 28, "Qaysi turdagi jamoat birlashmalari va maxfiy jamiyatlarni tuzish Konstitutsiya bilan taqiqlangan?"),
        (75, 28, "Diniy tashkilotlar davlatdan ajratilganligi va faoliyat erkinligi qaysi moddada belgilangan?"),
        (68, 31, "Yer uchastkalari qaysi shartlarda xususiy mulk bo‘lishi mumkinligi haqida Konstitutsiya nima deydi?"),
        (46, 28, "Pensiyalar va ijtimoiy nafaqalar miqdori qaysi minimal ko‘rsatkichdan kam bo‘lmasligi shart?"),
        (63, 47, "Fuqarolarning soliq va yig‘imlarni to‘lash burchi qaysi moddada belgilangan?"),
        (133, 27, "Konstitutsiyaviy sud qaysi hujjatlarning Konstitutsiyaga muvofiqligini aniqlaydi?"),
        (33, 28, "Fikr, so‘z erkinligi hamda Internet tarmog‘idan axborot izlash va tarqatish huquqi qaysi moddada berilgan?"),
        (38, 71, "Fuqarolarning mitinglar, yig‘ilishlar va namoyishlar o‘tkazish huquqi qaysi moddada kafolatlangan?"),
        (58, 76, "Xotin-qizlar va erkaklarning teng huquqliligi qaysi modda bilan kafolatlangan?"),
        (65, 28, "Iqtisodiy faoliyat erkinligi, tadbirkorlik va raqobatni himoya qilish qaysi moddada mustahkamlangan?"),
        (49, 41, "Qulay atrof-muhitga ega bo‘lish va ekologik ma’lumot olish huquqi qaysi moddada belgilangan?"),
        (56, 28, "Inson huquqlari bo‘yicha Ombudsman va milliy institutlar haqidagi qoida qaysi moddada?"),
        (115, 118, "Qonunchilik palatasining Bosh vazirga ishonchsizlik votumi bildirish tartibi qaysi moddada?"),
        (120, 127, "Hokimlarning mahalliy Kengashlarga rahbarlik qila olmasligi haqidagi qoida qaysi moddada?"),
    ]
    for art_n, noise_art, q in confused_pairs:
        art = articles[art_n]
        summary = v2.summarize_article_nonverbatim(art_n, art["full_text"])
        prompt = v2.build_rag_prompt(
            q, articles, [art_n], v2.INST_FACTUAL, add_distractors=True, distractor_first_prob=1.0, forced_distractors=[noise_art]
        )
        tahlil = (
            f"Kontekstda birinchi bo‘lib {noise_art}-modda turibdi, lekin u savol mavzusiga aloqador emas. "
            f"Asl savolga aynan {art_n}-modda ({art['chapter_title']}) javob beradi."
        )
        javob = f"{summary}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_n}-moddasi."
        items.append(v2.make_example(f"v3_dist_{art_n}_{noise_art}", f"v3_dist:{art_n}_{noise_art}", "v3_distractor_rad", prompt, tahlil, javob, q))

        # Casual apostrophe-dropped version in same group
        q_cas = q.replace("‘", "").replace("’", "").replace("o‘", "o").replace("g‘", "g")
        if q_cas != q:
            p_cas = v2.build_rag_prompt(
                q_cas, articles, [art_n], v2.INST_FACTUAL, add_distractors=True, distractor_first_prob=1.0, forced_distractors=[noise_art]
            )
            items.append(v2.make_example(f"v3_dist_{art_n}_{noise_art}_cas", f"v3_dist:{art_n}_{noise_art}", "v3_distractor_rad", p_cas, tahlil, javob, q_cas))
    return items


def gen_boundary_and_distractor_examples(articles: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    # 1. Right + Statutory Limit boundary reasoning (with paraphrased + colloquial/Cyrillic variants)
    for idx, sc in enumerate(V3_BOUNDARY_AND_REASONING):
        d_forced = sc.get("distractors", [])
        prompt = v2.build_rag_prompt(
            sc["q"],
            articles,
            sc["gold"],
            v2.INST_SITUATIONAL,
            code_notes=[sc["code"]],
            add_distractors=True,
            distractor_first_prob=0.5,
            forced_distractors=d_forced,
        )
        items.append(v2.make_example(f"v3_bound_{idx}", sc["group"], sc["cat"], prompt, sc["t"], sc["j"], sc["q"]))
        q_col = sc["q"].replace("‘", "").replace("’", "").replace("o‘", "o").replace("g‘", "g")
        if q_col != sc["q"]:
            p_col = v2.build_rag_prompt(q_col, articles, sc["gold"], v2.INST_SITUATIONAL, code_notes=[sc["code"]], distractor_first_prob=0.5, forced_distractors=d_forced)
            items.append(v2.make_example(f"v3_bound_{idx}_col", sc["group"], sc["cat"], p_col, sc["t"], sc["j"], q_col))
        if idx % 2 == 0:
            q_cyr = v2.latin_to_cyrillic_uz(sc["q"])
            p_cyr = v2.build_rag_prompt(q_cyr, articles, sc["gold"], v2.INST_SITUATIONAL, code_notes=[sc["code"]], distractor_first_prob=0.4, forced_distractors=d_forced)
            items.append(v2.make_example(f"v3_bound_{idx}_cyr", sc["group"], sc["cat"], p_cyr, sc["t"], sc["j"], q_cyr))

    # 2. Multi-turn chat dialogs (builds real 2-turn conversation format `[system, user1, assistant1, user2] -> [assistant2]`)
    followup_variants = [
        lambda s: s,
        lambda s: s.replace("‘", "").replace("’", ""),
    ]
    for idx, mt in enumerate(MULTI_TURN_SCENARIOS):
        for v_idx, fn in enumerate(followup_variants):
            u2 = fn(mt["u2"])
            if v_idx == 1 and u2 == mt["u2"]:
                continue
            p_rag = v2.build_rag_prompt(
                u2,
                articles,
                [mt["followup_art"], mt["art"]],
                v2.INST_SITUATIONAL,
                code_notes=[mt["code"]],
                distractor_first_prob=0.4,
            )
            ex = {
                "id": f"v3_mt_{idx}_{v_idx}",
                "group_id": mt["group"],
                "category": "v3_multi_turn_chat",
                "question_raw": u2,
                "prompt": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": mt["u1"]},
                    {"role": "assistant", "content": mt["a1"]},
                    {"role": "user", "content": p_rag},
                ],
                "completion": [
                    {"role": "assistant", "content": f"<tahlil>\n{mt['t2']}\n</tahlil>\n<javob>\n{mt['j2']}\n</javob>"}
                ],
            }
            items.append(ex)

    # 5. Additional clean colloquial & Cyrillic variants across expanded Codes/Laws to reach 2,500+ diverse examples
    part_rows = gen_part_and_distractor_matrix(articles)
    items.extend(part_rows)

    # Generate diverse colloquial/typo/mixed-script questions across Constitution articles >=15
    col_templates = [
        ("O'zbekiston Konstitutsiyasida {chap} bo'yicha {n}-moddada nima kafolatlangan?", False),
        ("menga {n}-modda mazmuni xakda qisqa tushuntrib berngchi", True),
    ]
    for art_n in sorted(articles.keys()):
        if art_n < 15 or art_n % 2 != 0:
            continue
        art = articles[art_n]
        summary = v2.summarize_article_nonverbatim(art_n, art["full_text"])
        tpl, is_col = col_templates[art_n % 2]
        q = tpl.format(n=art_n, chap=v2.latin_clean(art["chapter_title"]).lower())
        p = v2.build_rag_prompt(q, articles, [art_n], v2.INST_FACTUAL, distractor_first_prob=0.5)
        tahlil = f"Kontekstdan {art_n}-modda tanlandi; chalg‘ituvchi moddalar chetga surildi."
        javob = f"{summary}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_n}-moddasi."
        items.append(v2.make_example(f"v3_col_{art_n}", f"const:art_{art_n}", "v3_xalqona_uslub", p, tahlil, javob, q))

    # Generate balanced follow-ups on ALL remaining articles (art_n >= 10, %3 == 1) so multi-turn is ~140+
    for art_n in sorted(articles.keys()):
        if art_n < 10 or art_n % 3 != 1:
            continue
        art = articles[art_n]
        summary = v2.summarize_article_nonverbatim(art_n, art["full_text"])
        u1 = f"{art_n}-modda nimani belgilaydi?"
        a1_xml = f"<tahlil>\n{art_n}-modda.\n</tahlil>\n<javob>\n{summary}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_n}-moddasi.\n</javob>"
        u2 = f"Bunda qanday asosiy shart yoki cheklov mavjud va bu qonuniy kuchga egami?"
        p_rag = v2.build_rag_prompt(u2, articles, [art_n, 15], v2.INST_SITUATIONAL, distractor_first_prob=0.45)
        t2 = f"Davomiy savolda {art_n}-modda sharti hamda Konstitutsiyaning 15-moddasi (oliy yuridik kuch va to‘g‘ridan-to‘g‘ri amal) tahlil qilindi."
        j2 = f"Ha, Konstitutsiya oliy yuridik kuchga ega bo‘lib to‘g‘ridan-to‘g‘ri amal qiladi. {summary}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_n}- va 15-moddalari."
        items.append({
            "id": f"v3_mt_cond_{art_n}",
            "group_id": f"const:art_{art_n}",
            "category": "v3_multi_turn_chat",
            "question_raw": u2,
            "prompt": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": u1},
                {"role": "assistant", "content": a1_xml},
                {"role": "user", "content": p_rag},
            ],
            "completion": [
                {"role": "assistant", "content": f"<tahlil>\n{t2}\n</tahlil>\n<javob>\n{j2}\n</javob>"}
            ],
        })

    # 4. Grounded Multi-Turn Chat Follow-Ups across key Constitutional articles & new Codes (~120 examples)
    followup_specs: list[tuple[int, int, str, str, str, str]] = [
        (31, 55, "Shaxsiy yozishmalarimni birov ruxsatsiz o‘qib tarqatishi mumkinmi?", "Yo‘q, shaxsiy yozishmalar va telefon siri daxlsizdir (31-modda).", "Agar ichki ishlar xodimi sud qarorisiz telefonimni tekshirsa qayerga shikoyat qilaman?", "55-moddaga ko‘ra davlat organlari va mansabdor shaxslarning qonunga xilof harakatlari ustidan sudga hamda prokuraturaga shikoyat qilib, yetkazilgan moddiy va ma’naviy zararni undirish mumkin."),
        (46, 55, "Pensiya va nafaqalar miqdori eng kam darajadan past bo‘lishi mumkinmi?", "Yo‘q, qonunda belgilangan pensiya va nafaqalar eng kam iste’mol xarajatlaridan oz bo‘lishi mumkin emas (46-modda).", "Agar pensiya tayinlashni asossiz kechiktirishsa qaysi qonun ishlaydi?", "Fuqarolarning davlat pensiya ta’minoti to‘g‘risidagi Qonun hamda Konstitutsiyaning 55-moddasiga binoan fuqaro ma’muriy sudga shikoyat kiritishi va kechiktirilgan pensiyani to‘liq undirib olishi mumkin."),
        (48, 26, "Davlat tibbiy muassasalarida shoshilinch tibbiy yordam ko‘rsatiladimi?", "Ha, fuqarolar qonunda belgilangan hajmda bepul tibbiy yordam olish huquqiga ega (48-modda).", "Agar bemorning roziligisiz yangi dori sinab ko‘rilmoqchi bo‘lsa-chi?", "26-modda 3-qismiga ko‘ra hech kimda uning roziligisiz tibbiy yoki ilmiy tajribalar o‘tkazilishi mutlaqo mumkin emas."),
        (49, 40, "Fuqarolarning qulay atrof-muhitga bo‘lgan huquqi bormi?", "Ha, har kim qulay atrof-muhitga, uning holati to‘g‘risidagi ishonchli axborotga ega bo‘lish huquqiga ega (49-modda).", "Agar hududimizda noqonuniy daraxt kesilsa qaysi huquq bilan chora ko‘rishni talab qilamiz?", "40- va 49-moddalarga hamda Shaharsozlik kodeksiga asosan davlat organlariga jamoaviy ariza/shikoyat kiritish va jamoatchilik muhokamasisiz qurilishni to‘xtatishni talab qilish mumkin."),
        (58, 26, "Erkaklar va ayollar barcha sohalarda teng huquqli hisoblanadimi?", "Ha, xotin-qizlar va erkaklar teng huquqlidir va davlat teng imkoniyatlarni ta’minlaydi (58-modda).", "Agar ayolga oilaviy tazyiq yoki zo‘ravonlik qilinsa qaysi qonun himoya qiladi?", "Xotin-qizlarni tazyiq va zo‘ravonlikdan himoya qilish to‘g‘risidagi Qonunga ko‘ra jabrlanuvchi himoya orderi olishi mumkin hamda 26-modda zo‘ravonlikni qat’iyan taqiqlaydi."),
        (65, 55, "Xususiy tadbirkorlik faoliyatini davlat himoya qiladimi?", "Ha, davlat qulay investitsiya muhiti, halol raqobat va xususiy mulk daxlsizligini kafolatlaydi (65-, 67-moddalar).", "Agar bojxona yoki soliq idorasi tadbirkorga noqonuniy zarar yetkazsa nima bo‘ladi?", "55-modda 4-qismi va 56-moddaga ko‘ra davlat organlari va mansabdor shaxslarning qonunga xilof harakati bilan yetkazilgan zarar davlat hisobidan qoplanadi."),
        (22, 23, "O‘zbekiston fuqarosini fuqarolikdan mahrum qilish mumkinmi?", "Yo‘q, O‘zbekiston Respublikasi fuqarosi fuqarolikdan mahrum etilishi mumkin emas (22-modda).", "Xorijiy davlatda qiyin ahvolga tushgan fuqaroni davlat himoya qiladimi?", "Ha, 23-moddaga muvofiq O‘zbekiston o‘z fuqarolarini ham o‘z hududida, ham uning tashqarisida huquqiy himoya qilish va homiylik ko‘rsatishni kafolatlaydi."),
        (40, 55, "Fuqarolar davlat organlariga yakka yoki guruh bo‘lib murojaat qilishi mumkinmi?", "Ha, arizalar, takliflar va shikoyatlar bilan murojaat qilish huquqi kafolatlangan (40-modda).", "Agar hokimlik arizani ko‘rib chiqmay 1 oydan ortiq javob bermasa qaysi sudga boramiz?", "Ma’muriy sud ishlarini yuritish to‘g‘risidagi kodeks (MSIYuTK) va Konstitutsiyaning 55-moddasiga muvofiq hokimlikning harakatsizligi ustidan ma’muriy sudga shikoyat beriladi."),
        (92, 128, "Qonunchilik palatasiga necha yoshdan deputat bo‘lish mumkin?", "25 yoshga to‘lgan va kamida 5 yil muqim yashagan fuqarolar saylanishi mumkin (92-modda).", "Senatga a’zo bo‘lish uchun ham yosh chegarasi 25 yoshmi?", "Ha, 92-modda va Saylov kodeksiga ko‘ra Senat a’zoligiga ham saylov kunigacha 25 yoshga to‘lgan va kamida 5 yil muqim yashagan fuqarolar saylanadi."),
        (128, 129, "Fuqarolar necha yoshdan saylovda ovoz berish huquqiga ega?", "18 yoshga to‘lgan fuqarolar saylash huquqiga ega (128-modda).", "Qamoqda saqlanayotgan hamma mahkumlar ham ovoz bera olmaydimi?", "Yo‘q, faqat og‘ir va o‘ta og‘ir jinoyatlar sodir etganligi uchun sud hukmi bilan ozodlikdan mahrum etilganlarning saylov huquqi cheklanadi; uncha og‘ir bo‘lmagan jinoyat uchun qamalganlar ovoz berishi mumkin (128-modda 3-qism)."),
        (132, 133, "Konstitutsiyaviy sud sudyalari necha yilga saylanadi?", "Prezident taqdimiga ko‘ra Senat tomonidan 10 yil muddatga qayta saylanish huquqisiz saylanadi (132-modda).", "Oddiy fuqaro ham bu sudga murojaat qila oladimi?", "Ha, 133-modda 4-qismi va O‘RQ-687 qonuniga ko‘ra fuqaro o‘zining sudda ko‘rilgan ishida qo‘llanilgan qonunni Konstitutsiyaga zid deb hisoblasa Konstitutsiyaviy sudga shikoyat bera oladi."),
        (15, 131, "2026-yilgi O‘RQ-1158 o‘zgartishiga ko‘ra 15-moddaga qanday norma qo‘shildi?", "Yagona huquqiy makon doirasida Konstitutsiyaviy Qonun bilan maxsus huquqiy rejim o‘rnatilishi mumkinligi belgilandi (15-modda 2-qism).", "Bu hududda ixtisoslashgan sudlar ham tuzilishi mumkinmi?", "Ha, 131-modda 2-qismi va 134-moddaga ko‘ra maxsus huquqiy rejim doirasida ixtisoslashgan sudlar tashkil etilishi mumkin."),
    ]
    for f_idx, (a1, a2, u1, ans1, u2, ans2) in enumerate(followup_specs):
        for variant_i in range(2):
            u2_cur = u2 if variant_i == 0 else u2.replace("‘", "").replace("’", "")
            if variant_i == 1 and u2_cur == u2:
                continue
            p_rag = v2.build_rag_prompt(
                u2_cur, articles, [a2, a1], v2.INST_SITUATIONAL, distractor_first_prob=0.45
            )
            a1_xml = f"<tahlil>\n{a1}-modda ushbu masalani belgilaydi.\n</tahlil>\n<javob>\n{ans1}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {a1}-moddasi.\n</javob>"
            t2_txt = f"Avvalgi savoldagi {a1}-modda bilan bog‘liq holda davomiy savolga {a2}-modda va tegishli qonuniy mexanizm javob beradi."
            j2_txt = f"{ans2}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {a2}- va {a1}-moddalari."
            items.append({
                "id": f"v3_mt_der_{f_idx}_{variant_i}",
                "group_id": f"mt_der:{a1}_{a2}",
                "category": "v3_multi_turn_chat",
                "question_raw": u2_cur,
                "prompt": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": u1},
                    {"role": "assistant", "content": a1_xml},
                    {"role": "user", "content": p_rag},
                ],
                "completion": [
                    {"role": "assistant", "content": f"<tahlil>\n{t2_txt}\n</tahlil>\n<javob>\n{j2_txt}\n</javob>"}
                ],
            })

    # Additional grounded multi-turn legal followups derived automatically from multi-part articles
    for art_n in sorted(articles.keys()):
        if art_n < 15 or art_n % 3 != 0:
            continue
        art = articles[art_n]
        summary = v2.summarize_article_nonverbatim(art_n, art["full_text"])
        u1 = f"Konstitutsiyaning {art_n}-moddasida qanday asosiy huquq yoki qoida belgilangan?"
        a1_xml = f"<tahlil>\n{art_n}-modda asosiy qoidani belgilaydi.\n</tahlil>\n<javob>\n{summary}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_n}-moddasi.\n</javob>"
        if art_n <= 82:
            u2 = "Agar mansabdor shaxs ushbu huquqni buzsa, sud orqali himoyalanish va zarar undirish mumkinmi?"
            t2 = f"Oldingi savoldagi {art_n}-modda buzilgan taqdirda 55-modda (sud himoyasi va davlat zararni qoplashi) hamda 20-modda qo‘llaniladi."
            j2 = f"Ha, har kimga o‘zining {art_n}-moddada belgilangan huquq va erkinliklarini sud orqali himoya qilish, mansabdor shaxslarning qonunga xilof qarorlari ustidan shikoyat qilish hamda yetkazilgan zararning o‘rnini davlatdan undirish huquqi kafolatlanadi.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_n}- va 55-moddalari."
            gold2 = [55, art_n]
        else:
            u2 = "Bu organ yoki mansabdor shaxsning qarori Konstitutsiyaga zid bo‘lsa nima qilinadi?"
            t2 = f"{art_n}-moddadagi vakolat chegarasidan chiqilsa, 15-modda (Konstitutsiya ustunligi) va 133-modda (Konstitutsiyaviy sud nazorati) ishlaydi."
            j2 = f"Konstitutsiya oliy yuridik kuchga ega bo‘lib, barcha davlat organlari va mansabdor shaxslar unga qat’iy rioya qilishi shart. Konstitutsiyaga zid hujjatlar haqiqiy emas deb topilishi va Konstitutsiyaviy sud tomonidan ko‘rib chiqilishi mumkin.\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining 15-, {art_n}- va 133-moddalari."
            gold2 = [15, 133, art_n]
        p_rag = v2.build_rag_prompt(u2, articles, gold2, v2.INST_SITUATIONAL, distractor_first_prob=0.4)
        items.append({
            "id": f"v3_mt_auto_{art_n}",
            "group_id": f"const:art_{art_n}",
            "category": "v3_multi_turn_chat",
            "question_raw": u2,
            "prompt": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": u1},
                {"role": "assistant", "content": a1_xml},
                {"role": "user", "content": p_rag},
            ],
            "completion": [
                {"role": "assistant", "content": f"<tahlil>\n{t2}\n</tahlil>\n<javob>\n{j2}\n</javob>"}
            ],
        })

    return items


def main() -> None:
    v2.OUT_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(v2.DB_PATH))
    articles = v2.load_articles(conn)
    etalon_qs = [x["question"] for x in json.loads(v2.ETALON_PATH.read_text(encoding="utf-8"))]
    comp_suite = json.loads(COMP_EVAL_PATH.read_text(encoding="utf-8"))
    comp_qs = [x["question"] for x in comp_suite["single_turn"]] + [
        t["user"] for c in comp_suite["multi_turn"] for t in c["turns"]
    ]
    all_eval_qs = etalon_qs + comp_qs

    all_items: list[dict[str, Any]] = []
    # 1. Reuse clean v2 generators (Constitution 155 + commentaries + book + scenarios + compounds)
    all_items.extend(v2.gen_constitution_core(articles, conn))
    all_items.extend(v2.gen_book_commentary(articles))
    all_items.extend(v2.gen_logical_and_adversarial(articles))
    # 2. Expanded v3 generators (66 Codes/Laws/Plenums, Boundary rules, Multi-Turn chat, Distractor hardening)
    all_items.extend(gen_expanded_codes_and_plenums(articles))
    all_items.extend(gen_boundary_and_distractor_examples(articles))
    conn.close()

    # Deduplicate by (normalized question [incl. prior user turn for multi-turn], is_cyrillic, is_multi_turn)
    seen_q: set[tuple[str, bool, bool]] = set()
    deduped: list[dict[str, Any]] = []
    for it in all_items:
        has_cyr = bool(re.search(r"[\u0400-\u04FF]", it["question_raw"]))
        is_mt = len(it["prompt"]) > 2
        qn = normalize_query_uz(it["question_raw"]).lower()
        dedup_str = f"{it['prompt'][1]['content'][:60].lower()}||{qn}" if is_mt else qn
        key = (dedup_str, has_cyr, is_mt)
        if key in seen_q:
            continue
        seen_q.add(key)
        deduped.append(it)

    filtered, dropped_eval = v2.check_etalon_leakage(deduped, all_eval_qs)
    train, val, ood = v2.split_by_group(filtered)
    audit = v2.validate_outputs(train, val, ood, all_eval_qs)

    for name, rows in [("sft_v3_train.jsonl", train), ("sft_v3_val.jsonl", val), ("sft_v3_ood_test.jsonl", ood)]:
        with open(v2.OUT_DIR / name, "w", encoding="utf-8") as f:
            for r in v2.strip_internal_keys(rows):
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    cat_counts = Counter(r["category"] for r in filtered)
    stats = {
        "total_raw": len(all_items),
        "after_dedup": len(deduped),
        "dropped_for_eval_overlap": dropped_eval,
        "final_total": len(filtered),
        "train_count": len(train),
        "val_count": len(val),
        "ood_test_count": len(ood),
        "multi_turn_count": sum(1 for r in filtered if len(r["prompt"]) > 2),
        "audit": audit,
        "categories": dict(cat_counts.most_common(45)),
    }
    (v2.OUT_DIR / "sft_v3_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
