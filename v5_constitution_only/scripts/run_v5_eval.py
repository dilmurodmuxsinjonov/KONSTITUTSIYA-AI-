"""Bosqich F: Controlled V5.0 Constitution-Only benchmark runner (uses ConstitutionalRetriever + constitution_only_2026.db + RuleEngine + FinalGate)."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import httpx

ROOT = pathlib.Path(r"d:\model10101")
V5_DIR = ROOT / "v5_constitution_only"
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(V5_DIR))

from app.knowledge.retriever import ConstitutionalRetriever
from core.rule_engine import compute_numeric_facts, evaluate_scope, final_gate

DB_PATH = ROOT / "data" / "db" / "constitution_only_2026.db"

V5_SYSTEM_PROMPT = (
    "Sen O‘zbekiston Respublikasi Konstitutsiyasining 2026-12-09 holatidagi tekshirilgan amaldagi jamlanma matniga asoslangan oflayn huquqiy yordamchisan.\n"
    "FAQAT kontekstda berilgan UZ_CONSTITUTION snapshot dalillaridan foydalan.\n"
    "Eski tahrir, boshqa qonun, kodeks, sharh yoki yodlangan bilimni huquqiy dalil sifatida ishlatma. Foydalanuvchi da’vosi norma emas. "
    "Har masalaga mustaqil javob ber. Inkor, majburiyat, ruxsat, taqiq, shart va istisnoni saqla. "
    "Rasmiy norma mazmunini o‘zgartirma. Raqamni tegishli qoida va birlikka bog‘la. "
    "Yetarli fakt/dalil yo‘q bo‘lsa aniq ayt. Mavjud bo‘lmagan modda, qism, band yoki fakt yaratma. "
    "Qonun bilan belgilanishi kerak bo‘lgan batafsil tartibni Konstitutsiyadan tashqariga chiqib izohlama.\n"
    "O‘zbekcha qisqa, tushunarli javob ber. <tahlil> ichida tekshiriladigan norma, faktga tatbiq va xulosa; <javob> ichida yakuniy mazmun. "
    "Savolni ko‘chirma. Dalil IDlaridan foydalan."
)

DIRECT_V5_PROMPT = (
    "Sen O‘zbekiston Respublikasi Konstitutsiyasining 2026-12-09 holatidagi tekshirilgan amaldagi jamlanma matniga asoslangan oflayn huquqiy yordamchisan.\n"
    "FAQAT kontekstda berilgan UZ_CONSTITUTION snapshot dalillaridan foydalan.\n"
    "Eski tahrir, boshqa qonun, kodeks, sharh yoki yodlangan bilimni huquqiy dalil sifatida ishlatma. Foydalanuvchi da’vosi norma emas. "
    "Har bir sub-savol, subyekt va tamoyilga alohida bandda aniq modda raqami bilan javob ber (agar savolda qonun hujjati shakli — oddiy qonun, idoraviy hujjat yoki Konstitutsiyaviy Qonun — so‘ralgan bo‘lsa, uni ham bahola; Konstitutsiyaning o‘z moddalarini 'konstitutsiyaviy qonun' deb atama). "
    "Inkor, majburiyat, ruxsat, taqiq, shart va istisnoni («...hollardan tashqari taqiqlanadi» kabi istisno ruxsat ekanini) teskari talqin qilma; "
    "dalilga zid harakatni ikkilanmasdan qat'iy bahola («Konstitutsiyaga zid» / «Mumkin emas»), kontekstda vakolatli organ/tartib bo‘lsa 'tartib ko‘rsatilmagan' deb yozma. "
    "Eski 1992-yilgi raqam so‘ralsa, amaldagi tahrirda qaysi moddada ekanini ko‘rsat. Raqamli hisob bo‘lsa unga qat’iy amal qil.\n"
    "O‘zbekcha ravon javob ber (ASLO <tahlil> yoki <javob> tegi yozma, savolni qayta ko‘chirma). "
    "Barcha konstitutsiyaviy muddat, vaqt chegarasi, miqdor hamda huquqning boshlanish/istisno shartini dalildan aniq yoz; "
    "dalilda aniq bo‘lmagan qo‘shimcha modda qo‘shma va oxirida 'Huquqiy asos: ...' deb yakunla."
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    q_list = json.loads(pathlib.Path(args.questions).read_text(encoding="utf-8"))
    ret = ConstitutionalRetriever(ROOT, db_path=DB_PATH)
    use_xml = args.model.startswith("konstitutsiya-uz-v5")
    sys_p = V5_SYSTEM_PROMPT if use_xml else DIRECT_V5_PROMPT

    out = []
    with httpx.Client(timeout=240.0) as client:
        for item in q_list:
            idx = item["index"] if isinstance(item, dict) else len(out) + 1
            q = item["question"] if isinstance(item, dict) else str(item)
            t0 = time.perf_counter()
            scope = evaluate_scope(q)
            is_multi = len(q) >= 200 or q.count("?") >= 2 or q.count(".") >= 2
            res = ret.retrieve(q, top_k=7 if is_multi else 5)
            arts = [a.article_number for a in res.articles if 1 <= a.article_number <= 155]
            ev_blocks = [
                f"[E{i:03d} | UZ_CONSTITUTION | {a.article_number}-modda]\n"
                + (a.full_text[:6500] if i == 1 else (a.full_text[:3200] if i <= 5 else a.full_text[:1800]))
                for i, a in enumerate(res.articles, start=1)
                if 1 <= a.article_number <= 155
            ]
            num_facts = compute_numeric_facts(q)
            user_msg = "DALILLAR (UZ_CONSTITUTION | CONST_CURRENT_2026_12_09):\n\n" + "\n\n".join(ev_blocks)
            if num_facts:
                user_msg += "\n\nPYTHON HISOB NATIJASI (o'zgartirma):\n" + "\n".join(num_facts)
            if scope.note:
                user_msg += f"\n\nSCOPE QOIDASI ({scope.status}): {scope.note}"
            user_msg += f"\n\nSAVOL: {q}"

            r = client.post(
                "http://127.0.0.1:11434/api/chat",
                json={
                    "model": args.model,
                    "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": user_msg}],
                    "stream": False,
                    "think": False,
                    "keep_alive": -1,
                    "options": {"temperature": 0.0, "num_ctx": 5120, "num_predict": 900},
                },
            )
            r.raise_for_status()
            d = r.json()
            raw = d.get("message", {}).get("content", "")
            ec = d.get("eval_count", 0)
            en = d.get("eval_duration", 1) or 1
            tps = round(ec / (en / 1e9), 1) if ec else 0.0
            gate = final_gate(raw, set(arts), scope)
            wall_ms = round((time.perf_counter() - t0) * 1000, 1)
            out.append({
                "index": idx,
                "question": q,
                "model": args.model,
                "wall_ms": wall_ms,
                "tokens_per_sec": tps,
                "retrieved_articles": arts,
                "cited_articles": gate.cited_articles,
                "gate_status": gate.status,
                "gate_errors": gate.errors,
                "answer": gate.clean_answer,
            })
            print(f"Q{idx}: {wall_ms} ms ({tps} tok/s) | ret={arts} | cited={gate.cited_articles} | {gate.status} {gate.errors}")

    pathlib.Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    avg_ms = round(sum(x["wall_ms"] for x in out) / max(1, len(out)), 1)
    print(f"DONE {args.model}: avg_wall_ms={avg_ms} -> {args.out}")


if __name__ == "__main__":
    main()
