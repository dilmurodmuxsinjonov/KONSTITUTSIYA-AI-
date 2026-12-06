"""Integration tests for 4-stage Hybrid RAG Retrieval Recall across all 9 competition domains."""

import json
import pathlib
import sys

ROOT = pathlib.Path(r"d:\model10101")
sys.path.insert(0, str(ROOT / "backend"))

from app.knowledge.retriever import ConstitutionalRetriever  # noqa: E402


def test_retriever_recall_on_40_etalon_questions():
    db_path = ROOT / "data" / "db" / "konstitutsiya_2026.db"
    assert db_path.exists(), "Run backend/scripts/build_kb.py first"

    retriever = ConstitutionalRetriever(ROOT, device="cpu")
    items = json.loads((ROOT / "data" / "enriched" / "etalon_benchmark_40.json").read_text(encoding="utf-8"))

    evaluable = [it for it in items if it["required_articles"]]
    hits = 0
    misses = []

    for it in evaluable:
        res = retriever.retrieve(it["question"], top_k=5)
        got = {a.article_number for a in res.articles}
        req = set(it["required_articles"])
        if req & got:
            hits += 1
        else:
            misses.append((it["id"], it["question"][:60], list(req), list(got)))

    recall = hits / len(evaluable)
    print(f"Retrieval Recall@5: {hits}/{len(evaluable)} ({recall * 100:.1f}%)")
    if misses:
        print("Misses:", misses)
    assert recall >= 0.92, f"Recall@5 too low: {recall:.2%}; misses={misses}"

    # Regression check: noisy real-world stolen-phone detention scenario must retrieve {27, 28, 29}, not Art. 31 at #1
    noisy_q = "agr men telefon sotib olgan bolsam sotuchu menga uni sotgandan son meni qolga olishsa , va bu qurilma ogirlagan bolib chiqsa nima qilishim kerak boladi"
    noisy_res = retriever.retrieve(noisy_q, top_k=5)
    noisy_arts = [a.article_number for a in noisy_res.articles]
    assert {27, 28, 29}.issubset(set(noisy_arts)), f"Expected 27, 28, 29 in {noisy_arts}"
    assert noisy_arts[0] != 31, f"Art. 31 privacy trap must not rank #1: {noisy_arts}"

    # Multi-topic diversity check (U7): both elderly-parent care (80) and inclusive education (50) must be retrieved
    multi_q = "Ota-ona mehnatga layoqatsiz bo'lib qolganda voyaga yetgan farzandlar ularga g'amxo'rlik qilishdan bosh tortsa bo'ladimi va nogironligi bor bola oddiy maktabda o'qishga haqlimi?"
    multi_res = retriever.retrieve(multi_q, top_k=5)
    multi_arts = {a.article_number for a in multi_res.articles}
    assert {80, 50}.issubset(multi_arts), f"Expected both 80 and 50 in multi-topic retrieval: {multi_arts}"

    # Full-Codes Two-Pool retrieval check: JK 128/128¹ + Konstitutsiya 78 must be retrieved on 16-year-old consent query
    jk_q = "16 yoshli qizni bilan 19 yoshli bola birga jinsiy aloqa qilishi mumkinmi ikkalasi ham rozi bo'lsa"
    jk_res = retriever.retrieve(jk_q, top_k=4)
    assert any("128" in n and "jinoyat kodeksi" in n.lower() for n in jk_res.supplementary_notes), jk_res.supplementary_notes
