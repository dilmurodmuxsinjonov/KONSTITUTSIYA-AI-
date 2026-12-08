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


def test_law_graph_clusters_and_orq1158_retrieval():
    retriever = ConstitutionalRetriever(ROOT, device="cpu")
    cluster_cases = [
        ("O'zbekistonda davlat hokimiyatining birdan-bir manbai kim va u qanday shakllarda amalga oshiradi?", {7, 10}),
        ("Konstitutsiya to'g'ridan-to'g'ri amal qilishi va zid qonunlarning huquqiy oqibati nima?", {15, 16}),
        ("Qonun chiqaruvchi, ijro etuvchi va sud hokimiyatlarining o'zaro tiyib turish tizimi qanday?", {11}),
        ("Konstitutsiyaning qaysi normalarini qayta ko'rib chiqish va o'zgartirish mumkin emas?", {1, 154, 155}),
        ("Jinoyat sodir etganlikda ayblanayotgan shaxsning aybsizlik prezumpsiyasi va advokat huquqi", {28, 29}),
        ("Davlat xususiy mulk daxlsizligi, investitsiya va tadbirkorlik erkinligini qanday kafolatlaydi?", {65, 66, 67}),
        ("Fuqarolarning mehnat, tibbiy yordam, atrof-muhit va ta'lim huquqlari qanday mustahkamlangan?", {42, 48, 49, 50}),
        ("Viloyat va tuman hokimlarining Kengashlar bilan munosabatlari va hisobdorligi qanday?", {120, 121, 123}),
    ]
    for q, req_set in cluster_cases:
        arts = {a.article_number for a in retriever.retrieve(q, top_k=5).articles}
        assert req_set.issubset(arts), f"Missing {req_set - arts} for query: {q!r}; got={arts}"

    res_veto = retriever.retrieve(
        "Oliy Majlis qabul qilgan qonun Prezident tomonidan qaytarilsa 2/3 ovoz bilan qayta ko'rib chiqiladimi?",
        top_k=5,
    )
    assert res_veto.articles[0].article_number == 99

    res_court = retriever.retrieve(
        "Konstitutsiyaviy sudning asosiy vakolatlari va qarorlarining qat'iy yuridik kuchi qanday?",
        top_k=5,
    )
    assert res_court.articles[0].article_number == 133

    res_moliya = retriever.retrieve(
        "O'RQ-1158 Toshkent xalqaro moliya markazi maxsus huquqiy rejimi va nizolarni hal etish mexanizmlari",
        top_k=5,
    )
    assert {15, 151}.issubset({a.article_number for a in res_moliya.articles})
    assert any("moliya markazi" in n.lower() for n in res_moliya.supplementary_notes)
