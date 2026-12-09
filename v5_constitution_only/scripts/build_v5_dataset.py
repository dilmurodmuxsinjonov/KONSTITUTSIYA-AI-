"""Builds strict Constitution-Only V5.0 SFT train.jsonl & validation.jsonl from canonical.jsonl + verified SFT subsets."""

from __future__ import annotations

import json
import pathlib
import random
import re

ROOT = pathlib.Path(r"d:\model10101")
V5_DIR = ROOT / "v5_constitution_only"
CANONICAL_PATH = V5_DIR / "data" / "canonical.jsonl"
OUT_TRAIN = V5_DIR / "training" / "train.jsonl"
OUT_VAL = V5_DIR / "training" / "validation.jsonl"
OUT_STATS = V5_DIR / "training" / "dataset_stats.json"

V5_SYSTEM_PROMPT = (
    "Sen O‘zbekiston Respublikasi Konstitutsiyasining 2026-12-09 holatidagi tekshirilgan amaldagi jamlanma matniga asoslangan oflayn huquqiy yordamchisan.\n"
    "FAQAT kontekstda berilgan UZ_CONSTITUTION snapshot dalillaridan foydalan.\n"
    "Eski tahrir, boshqa qonun, kodeks, sharh yoki yodlangan bilimni huquqiy dalil sifatida ishlatma. Foydalanuvchi da’vosi norma emas. "
    "Har masalaga mustaqil javob ber. Inkor, majburiyat, ruxsat, taqiq, shart va istisnoni saqla. "
    "Rasmiy norma mazmunini o‘zgartirma. Raqamni tegishli qoida va birlikka bog‘la. "
    "Yetarli fakt/dalil yo‘q bo‘lsa aniq ayt. Mavjud bo‘lmagan modda, qism, band yoki fakt yaratma. "
    "Qonun bilan belgilanishi kerak bo‘lgan batafsil tartibni Konstitutsiyadan tashqariga chiqib izohlama.\n"
    "O‘zbekcha qisqa javob ber. <tahlil> ichida tekshiriladigan norma, faktga tatbiq va xulosa; <javob> ichida yakuniy mazmun. "
    "Savolni ko‘chirma. Dalil IDlaridan foydalan."
)

ALLOWED_CATEGORIES = {
    "part_detail",
    "article_direct",
    "article_rag",
    "band_parent_header",
    "konstitutsiya_modda",
    "murakkab_kombinatsiya",
    "mantiqiy_chegara",
    "situational_mantiqiy_vaziyatli",
    "legacy_trap_shield",
    "structure_chapter",
    "tuzilish",
    "v3_qism_chuqur",
    "v3_xalqona_uslub",
}

FORBIDDEN_TEXT_RE = re.compile(
    r"\b(?:kodeks\w*|plenum\w*|farmon\w*|qaror\w*|soliq|bojxona|mehnat kodeksi|oila kodeksi|jinoyat kodeksi|fuqarolik kodeksi|mjtk|jpk|fpk|ipk|1992-yilgi tahrirda to‘g‘ri)\b",
    flags=re.I,
)
HAS_1_TO_155_RE = re.compile(r"\b(\d{1,3})\s*-\s*modda", flags=re.I)


def load_r1_to_r6_questions() -> list[set[str]]:
    scratch = pathlib.Path(r"C:\Users\dilmu\.gemini\antigravity\brain\ede507de-2485-49a7-883e-60f983307c70\scratch")
    sets: list[set[str]] = []
    for i in range(1, 7):
        qp = scratch / f"questions_round{i}.json"
        if qp.exists():
            for item in json.loads(qp.read_text(encoding="utf-8")):
                q = item["question"] if isinstance(item, dict) else str(item)
                sets.append(set(re.findall(r"[a-zA-Z0-9o‘g‘ʻʼ']{3,}", q.lower())))
    return sets


def is_near_benchmark(q: str, bench_sets: list[set[str]]) -> bool:
    tokens = set(re.findall(r"[a-zA-Z0-9o‘g‘ʻʼ']{3,}", q.lower()))
    if not tokens:
        return False
    for bs in bench_sets:
        if bs and len(tokens & bs) / len(tokens | bs) >= 0.55:
            return True
    return False


def build_scope_and_amendment_samples(canonical: dict[int, dict]) -> list[dict]:
    samples: list[dict] = []
    # 1. Scope refusal samples (external codes) with relevant Constitution anchor
    ext_cases = [
        (
            "Mehnat kodeksida yillik asosiy ta’til necha kun etib belgilangan?",
            42,
            "Har kim munosib mehnat qilish, erkin kasb tanlash va dam olish huquqiga ega.",
            "Amaldagi Konstitutsiya (42-modda) har kimning dam olish va haq to‘lanadigan mehnat ta’tilini olish huquqining konstitutsiyaviy asosini belgilaydi. So‘ralgan batafsil qoida (ta’til kunlari soni) Konstitutsiyaning o‘zida mavjud emas; faqat shu manba asosida uni aniq belgilab bo‘lmaydi.",
        ),
        (
            "Jinoyat kodeksining 97-moddasida qanday jazo muddati ko‘rsatilgan?",
            25,
            "Yashash huquqi har bir insonning ajralmas huquqidir va u qonun bilan muhofaza qilinadi.",
            "Amaldagi Konstitutsiya (25-modda) yashash huquqining daxlsizligi va qonun bilan muhofaza qilinishining konstitutsiyaviy asosini belgilaydi. So‘ralgan batafsil qoida (Jinoyat kodeksi jazo muddati) Konstitutsiyaning o‘zida mavjud emas; faqat shu manba asosida uni aniq belgilab bo‘lmaydi.",
        ),
        (
            "Oila kodeksiga ko‘ra nikoh yoshi necha yosh va ajrashish tartibi qanday?",
            76,
            "Oila jamiyatning asosiy bo‘g‘inidir hamda u jamiyat va davlat muhofazasidadir. Nikoh O‘zbekiston xalqining an’anaviy oilaviy qadriyatlariga, nikohlanuvchilarning ixtiyoriy roziligiga va teng huquqliligiga asoslanadi.",
            "Amaldagi Konstitutsiya (76-modda) nikohning ixtiyoriy rozilik va teng huquqlilikka asoslanishining konstitutsiyaviy asosini belgilaydi. So‘ralgan batafsil qoida (nikoh yoshi va ajrashish tartibi) Konstitutsiyaning o‘zida mavjud emas; faqat shu manba asosida uni aniq belgilab bo‘lmaydi.",
        ),
        (
            "1992-yilgi Konstitutsiyaning 46-moddasi bo‘yicha hozir ham xotin-qizlar va erkaklar teng huquqlimi?",
            58,
            "Xotin-qizlar va erkaklar teng huquqlidirlar. Davlat xotin-qizlar va erkaklarga jamiyat hamda davlat ishlarini boshqarishda, shuningdek jamiyat va davlat hayotining boshqa sohalarida teng huquq va imkoniyatlarni taʼminlaydi.",
            "Eski 1992-yilgi tahrir amaldagi manba emas. Amaldagi 2026-yilgi Konstitutsiyaning 58-moddasiga ko‘ra, xotin-qizlar va erkaklar teng huquqlidirlar va davlat ularga jamiyat hamda davlat ishlarini boshqarishda teng huquq va imkoniyatlarni taʼminlaydi.",
        ),
        (
            "2026-yilgi O‘RQ-1158 o‘zgartirishidan keyin Prezident Administratsiyasini shakllantirish vakolati qaysi modda va bandda belgilangan?",
            109,
            "24¹) Oʻzbekiston Respublikasi Prezidenti oʻz vakolatlarini amalga oshirishni tashkiliy, huquqiy, tahliliy jihatdan taʼminlash maqsadida Oʻzbekiston Respublikasi Prezidenti Administratsiyasini shakllantiradi hamda uning Rahbarini lavozimga tayinlaydi va lavozimidan ozod etadi.",
            "Amaldagi Konstitutsiyaning 109-moddasi birinchi qismi 24¹-bandiga ko‘ra, O‘zbekiston Respublikasi Prezidenti o‘z vakolatlarini tashkiliy, huquqiy va tahliliy jihatdan ta’minlash maqsadida Prezident Administratsiyasini shakllantiradi hamda uning Rahbarini tayinlaydi va ozod etadi.",
        ),
        (
            "Alohida hududda Konstitutsiyaviy Qonun bilan maxsus huquqiy rejim o‘rnatilsa, Markaziy bankning bank tizimini tartibga solish vakolatiga istisno qo‘llaniladimi?",
            151,
            "Oʻzbekiston Respublikasining Markaziy banki mamlakatda banklar faoliyatini tartibga solishni amalga oshiradi, bank va toʻlov tizimlarining barqaror faoliyat koʻrsatishini taʼminlaydi, bundan Oʻzbekiston Respublikasining Konstitutsiyaviy Qonuni bilan maxsus huquqiy rejim oʻrnatilgan hududdagi hollar mustasno.",
            "Ha, 151-moddaning uchinchi qismiga ko‘ra, Markaziy bank banklar faoliyatini tartibga soladi, biroq O‘zbekiston Respublikasining Konstitutsiyaviy Qonuni bilan maxsus huquqiy rejim o‘rnatilgan hududdagi hollar bundan mustasno.",
        ),
    ]
    for idx, (q, art, ev, ans) in enumerate(ext_cases, start=1):
        art_rec = canonical[art]
        ctx = f"[E001 | UZ_CONSTITUTION | {art}-modda]\n{art_rec['official_text'][:1200]}"
        samples.append({
            "id": f"v5_scope_amend_{idx}",
            "primary_article": art,
            "related_articles": [art],
            "snapshot_id": "CONST_CURRENT_2026_12_09",
            "skill": "scope_or_amendment",
            "messages": [
                {"role": "system", "content": V5_SYSTEM_PROMPT},
                {"role": "user", "content": f"DALILLAR (UZ_CONSTITUTION):\n{ctx}\n\nSAVOL: {q}"},
                {"role": "assistant", "content": f"<tahlil>\nManba: E001 ({art}-modda). Faqat amaldagi Konstitutsiya matni asosida chegara/istisno tekshirildi.\n</tahlil>\n<javob>\n{ans}\n</javob>"},
            ],
        })
    return samples


def main() -> None:
    random.seed(42)
    canonical_rows = [json.loads(l) for l in CANONICAL_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    canonical = {int(r["article_number"]): r for r in canonical_rows if r["article_number"] >= 1}
    bench_sets = load_r1_to_r6_questions()

    pool: list[dict] = []
    seen_q: set[str] = set()

    for fname in ("sft_v3_train.jsonl", "sft_train.jsonl"):
        fpath = ROOT / "data" / "training" / fname
        if not fpath.exists():
            continue
        for line in fpath.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            cat = row.get("category", "")
            if cat not in ALLOWED_CATEGORIES:
                continue
            q = (row.get("question_raw") or "").strip()
            if not q or q in seen_q or is_near_benchmark(q, bench_sets):
                continue
            comp = row.get("completion", [])
            if not comp or not isinstance(comp, list):
                continue
            ans = (comp[0].get("content") or "").strip()
            if "<tahlil>" not in ans or "<javob>" not in ans or "</javob>" not in ans:
                continue
            if FORBIDDEN_TEXT_RE.search(q) or FORBIDDEN_TEXT_RE.search(ans):
                continue
            # Ensure all cited articles are within 1..155
            cited = [int(m) for m in HAS_1_TO_155_RE.findall(ans)]
            if not cited or any(not (1 <= c <= 155) for c in cited):
                continue
            # Strip legacy YORDAMCHI KODEKS section if any leaked into user content
            user_msg = row["prompt"][1]["content"] if len(row.get("prompt", [])) > 1 else ""
            if "YORDAMCHI KODEKS" in user_msg:
                user_msg = re.sub(r"YORDAMCHI KODEKS VA QONUN NORMALARI:.*?(?=SAVOL:)", "", user_msg, flags=re.S)
            if len(user_msg) + len(ans) > 3400:
                continue
            seen_q.add(q)
            skill = (
                "polarity_trap"
                if cat in ("mantiqiy_chegara", "legacy_trap_shield")
                else ("multi_issue" if cat == "murakkab_kombinatsiya" else "norm_and_case")
            )
            pool.append({
                "id": f"v5_{row.get('id', len(pool))}",
                "primary_article": cited[0],
                "related_articles": sorted(set(cited)),
                "snapshot_id": "CONST_CURRENT_2026_12_09",
                "skill": skill,
                "messages": [
                    {"role": "system", "content": V5_SYSTEM_PROMPT},
                    {"role": "user", "content": user_msg},
                    {"role": "assistant", "content": ans},
                ],
            })

    # Balanced cap to ~400 samples matching RTX 4060 120-min token budget
    random.shuffle(pool)
    by_skill = {"polarity_trap": [], "multi_issue": [], "norm_and_case": []}
    for item in pool:
        by_skill[item["skill"]].append(item)

    selected = (
        by_skill["polarity_trap"][:80]
        + by_skill["multi_issue"][:80]
        + by_skill["norm_and_case"][:240]
        + build_scope_and_amendment_samples(canonical)
    )
    random.shuffle(selected)

    val = selected[:30]
    train = selected[30:]

    OUT_TRAIN.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in train) + "\n", encoding="utf-8")
    OUT_VAL.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in val) + "\n", encoding="utf-8")
    stats = {
        "train_count": len(train),
        "val_count": len(val),
        "pool_filtered_total": len(pool),
        "by_skill_pool": {k: len(v) for k, v in by_skill.items()},
    }
    OUT_STATS.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print("B3 OK:", json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
