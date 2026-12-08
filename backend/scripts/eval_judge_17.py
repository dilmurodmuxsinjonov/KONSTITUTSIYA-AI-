"""Evaluates all 17 judge panel questions live against /api/v1/ask and saves structured metrics."""

from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import time
from typing import Any

import httpx

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.text_uz import normalize_uz  # noqa: E402

ASK_URL = "http://127.0.0.1:8000/api/v1/ask"

JUDGE_QUESTIONS: list[dict[str, Any]] = [
    {
        "id": "J01",
        "title": "Davlat suvereniteti va xalq hokimiyatchiligi",
        "question": "O‘zbekiston Respublikasida davlat hokimiyatining birdan-bir manbai kim va u bu hokimiyatni qanday shakllarda amalga oshiradi?",
        "expected_articles": [7],
        "key_concepts": ["xalq", "bevosita", "vakillik organlari"],
    },
    {
        "id": "J02",
        "title": "Konstitutsiyaning oliy yuridik kuchi",
        "question": "Konstitutsiya normalarining to‘g‘ridan-to‘g‘ri amal qilishi deganda nimani tushunasiz va qonun hujjatlari Konstitutsiyaga zid bo‘lsa, qanday huquqiy oqibat yuzaga keladi?",
        "expected_articles": [15, 16],
        "key_concepts": ["to'g'ridan-to'g'ri", "oliy yuridik", "zid"],
    },
    {
        "id": "J03",
        "title": "Hokimiyatlar bo'linishi",
        "question": "Qonun chiqaruvchi, ijro etuvchi va sud hokimiyatlarining o‘zaro tiyib turish va manfaatlar muvozanati tizimi qanday ifodalangan?",
        "expected_articles": [11],
        "key_concepts": ["bo'linish", "muvozanat", "tiyib"],
    },
    {
        "id": "J04",
        "title": "Qayta ko'rib chiqilmaydigan qoidalar",
        "question": "Konstitutsiyaning qaysi normalarini yoki tamoyillarini o‘zgartirish / qayta ko‘rib chiqish mumkin emas (yoki alohida murakkab tartib talab etadi)?",
        "expected_articles": [1, 154],
        "key_concepts": ["1-modda", "qayta ko'rib chiqilishi mumkin emas", "uchdan ikki"],
    },
    {
        "id": "J05",
        "title": "Shaxsiy daxlsizlik va ushlab turish muddati",
        "question": "Fuqaro sud qarorisiz qancha muddat ushlab turilishi mumkin va ushlab turish chog‘ida unga qanday huquqlar tushuntirilishi shart?",
        "expected_articles": [27],
        "key_concepts": ["48 soat", "tushunarli tilda", "asoslar"],
    },
    {
        "id": "J06",
        "title": "Aybsizlik prezumpsiyasi va himoya huquqi",
        "question": "Jinoyat sodir etganlikda ayblanayotgan shaxsning huquqlari va sudgacha bo‘lgan bosqichda advokat ishtirokining ahamiyati nimada?",
        "expected_articles": [28, 29],
        "key_concepts": ["aybsiz", "qarindosh", "advokat"],
    },
    {
        "id": "J07",
        "title": "Mulk huquqi va investitsiyalar kafolati",
        "question": "Davlat mulk huquqini, xususiy mulk daxlsizligini va tadbirkorlik erkinligini qanday kafolatlaydi?",
        "expected_articles": [65, 66, 67],
        "key_concepts": ["teng", "tadbirkor", "investitsiya"],
    },
    {
        "id": "J08",
        "title": "Ijtimoiy va ekologik huquqlar",
        "question": "Fuqarolarning munosib mehnat, ta’lim, tibbiy yordam va qulay atrof-muhitga bo‘lgan huquqlari Konstitutsiyada qanday mustahkamlangan?",
        "expected_articles": [42, 48, 49, 50],
        "key_concepts": ["42", "48", "49", "50"],
    },
    {
        "id": "J09",
        "title": "Qonunchilik jarayoni va veto huquqi",
        "question": "Oliy Majlis tomonidan qabul qilingan qonun Prezident tomonidan qaytarilsa, parlament uni qanday tartibda va qanday ovoz bilan qayta ko‘rib chiqib, kuchga kiritishi mumkin?",
        "expected_articles": [99],
        "key_concepts": ["uchdan ikki", "14 kun"],
    },
    {
        "id": "J10",
        "title": "Hokimlar va xalq deputatlari Kengashlari",
        "question": "Viloyat, tuman va shahar hokimlarining vakolatlari hamda xalq deputatlari Kengashlari bilan munosabatlari qanday tartibga solinadi?",
        "expected_articles": [120, 121, 123],
        "key_concepts": ["raisi", "egallashi mumkin emas", "hisobdor"],
    },
    {
        "id": "J11",
        "title": "Konstitutsiyaviy sud",
        "question": "O‘zbekiston Respublikasi Konstitutsiyaviy sudining asosiy vakolatlari nimalardan iborat va uning qarorlari qanday yuridik kuchga ega?",
        "expected_articles": [133],
        "key_concepts": ["muvofiqligini", "qat'iy", "shikoyat"],
    },
    {
        "id": "J12",
        "title": "O'RQ-1158 Konstitutsiyaviy Qonunning predmeti",
        "question": "2026-yil 13-iyulda qabul qilingan O‘RQ-1158-sonli Konstitutsiyaviy Qonun qaysi institutning huquqiy maqomi va faoliyatini belgilaydi?",
        "expected_articles": [15, 151],
        "key_concepts": ["toshkent xalqaro moliya markazi", "maxsus huquqiy rejim"],
    },
    {
        "id": "J13",
        "title": "Maxsus huquqiy rejim va ustuvorlik",
        "question": "Moliya markazi hududida qanday maxsus huquqiy tartib amal qiladi va milliy qonunchilik hamda xalqaro majburiyatlar bilan qanday nisbatda qo‘llaniladi?",
        "expected_articles": [15, 151],
        "key_concepts": ["ustuvorlik", "konstitutsiyasi", "moliya markazi"],
    },
    {
        "id": "J14",
        "title": "Moliya markazi faoliyati va nizolar",
        "question": "Ushbu O‘RQ-1158 Toshkent xalqaro moliya markazi qonuniga muvofiq qanday moliyaviy/investitsiyaviy faoliyat turlari nazarda tutilgan va nizolarni hal etishda qanday mexanizmlar (jumladan, xalqaro tijorat sudi/arbitraj) qo‘llaniladi?",
        "expected_articles": [15, 151],
        "key_concepts": ["investitsiya", "tijorat sudi", "arbitraj"],
    },
    {
        "id": "J15",
        "title": "Kazus 1: Ma'muriy ushlab turish",
        "question": "Fuqaro sud qarorisiz sutkaning muayyan soatlaridan oshiq muddat ushlab turildi va unga advokat chaqirish huquqi tushuntirilmadi. Qanday konstitutsiyaviy normalar buzilgan?",
        "expected_articles": [27, 29],
        "key_concepts": ["48 soat", "27", "29", "advokat"],
    },
    {
        "id": "J16",
        "title": "Kazus 2: Kompensatsiyasiz buzish",
        "question": "Mahalliy ijro hokimiyati organi vakili o‘z qarori bilan fuqaroning turar joyini kompensatsiyasiz buzish to‘g‘risida ko‘rsatma berdi. Bu holat konstitutsiyaviy kafolatlarga qanchalik mos keladi?",
        "expected_articles": [47],
        "key_concepts": ["sud", "oldindan", "teng qiymat"],
    },
    {
        "id": "J17",
        "title": "Kazus 3: Qonun ijodkorligi",
        "question": "Qonunchilik palatasi qabul qilgan qonun Senat tomonidan rad etilsa yoki Prezident tomonidan e’tiroz bilan qaytarilsa, qanday huquqiy tartib-taomillar ishga tushadi?",
        "expected_articles": [99],
        "key_concepts": ["kelishuv komissiyasi", "uchdan ikki", "14 kun"],
    },
]


async def main() -> None:
    timeout = httpx.Timeout(120.0, connect=10.0)
    results: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=timeout) as client:
        for item in JUDGE_QUESTIONS:
            t0 = time.perf_counter()
            resp = await client.post(ASK_URL, json={"question": item["question"]})
            wall_ms = round((time.perf_counter() - t0) * 1000, 1)
            data = resp.json() if resp.status_code == 200 else {"error": resp.text}
            ans = data.get("answer", "")
            ans_low = normalize_uz(ans).lower()
            cited = [int(x) for x in data.get("cited_articles", [])]
            exp = set(item["expected_articles"])
            art_recall = round(len(exp & set(cited)) / max(1, len(exp)), 3)
            kw_hits = [k for k in item["key_concepts"] if normalize_uz(k).lower() in ans_low]
            kw_ratio = round(len(kw_hits) / max(1, len(item["key_concepts"])), 3)
            results.append({
                "id": item["id"],
                "title": item["title"],
                "status_code": resp.status_code,
                "model_used": data.get("model_used"),
                "wall_ms": wall_ms,
                "retrieval_ms": data.get("retrieval_ms"),
                "tokens_per_sec": data.get("tokens_per_sec"),
                "expected_articles": item["expected_articles"],
                "cited_articles": cited,
                "art_recall": art_recall,
                "kw_hits": kw_hits,
                "kw_ratio": kw_ratio,
                "answer_chars": len(ans),
                "answer": ans,
            })
            print(
                f"{item['id']} ({wall_ms:.0f} ms, {data.get('tokens_per_sec')} tok/s, {len(ans)} ch): "
                f"cited={cited} exp={item['expected_articles']} recall={art_recall:.2f} kw={len(kw_hits)}/{len(item['key_concepts'])}"
            )

    summary = {
        "total": len(results),
        "model_used": results[0].get("model_used") if results else None,
        "all_200": all(r["status_code"] == 200 for r in results),
        "avg_wall_ms": round(sum(r["wall_ms"] for r in results) / len(results), 1),
        "avg_art_recall_pct": round(100 * sum(r["art_recall"] for r in results) / len(results), 1),
        "avg_kw_ratio_pct": round(100 * sum(r["kw_ratio"] for r in results) / len(results), 1),
        "avg_answer_chars": round(sum(r["answer_chars"] for r in results) / len(results), 1),
        "details": results,
    }
    out_path = ROOT / "data" / "db" / "eval_judge_17_report.json"
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nSUMMARY:", json.dumps({k: v for k, v in summary.items() if k != "details"}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
