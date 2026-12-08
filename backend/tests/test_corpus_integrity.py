"""Verification tests for the 2026 Constitution corpus, legal library, books, and enriched knowledge files."""

import json
import pathlib

ROOT = pathlib.Path(r"d:\model10101")


def test_constitution_2026_complete_and_updated():
    path = ROOT / "data" / "processed" / "konstitutsiya_2026.json"
    assert path.exists(), "konstitutsiya_2026.json missing"
    data = json.loads(path.read_text(encoding="utf-8"))

    assert data["stats"]["sections"] == 6
    assert data["stats"]["chapters"] == 27
    assert data["stats"]["articles"] == 155
    assert data["stats"]["commentaries_count"] >= 100
    assert data["preamble"].strip() != ""

    arts = {a["article_number"]: a for a in data["articles"]}
    assert set(arts.keys()) == set(range(1, 156))

    # Verify all 5 articles amended by O'RQ-1158 (13.07.2026, effective 25.07.2026)
    assert "maxsus huquqiy rejim" in arts[15]["full_text"].lower()
    assert "24¹)" in arts[109]["full_text"]
    assert "Prezidenti Administratsiyasi" in arts[109]["full_text"]
    assert arts[131]["part_count"] >= 2
    assert "maxsus huquqiy rejim" in arts[131]["full_text"].lower()
    assert "maxsus huquqiy rejim" in arts[134]["full_text"].lower()
    assert "maxsus huquqiy rejim" in arts[151]["full_text"].lower()

    # Verify Section 6 (154-155) has no stray XXVII chapter attached
    assert arts[154]["section_number"] == 6
    assert arts[154]["chapter_number"] is None
    assert arts[155]["section_number"] == 6
    assert arts[155]["chapter_number"] is None

    # Verify toolbar garbage from lex.uz was stripped
    for a in data["articles"]:
        assert "Аудиони тинглаш" not in a["full_text"]
        assert "Ҳужжатга таклиф юбориш" not in a["full_text"]


def test_constitution_cyrillic_parallel_exists():
    path = ROOT / "data" / "processed" / "konstitutsiya_2026_kirill.json"
    assert path.exists()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["stats"]["articles"] == 155


def test_legal_library_and_books_populated():
    manifest_path = ROOT / "data" / "legal_library" / "manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["total_laws"] >= 24

    slugs = {item["slug"] for item in manifest["laws"]}
    for required in [
        "orq_837_konstitutsiya_togrisida_2023",
        "orq_1158_maxsus_huquqiy_rejim_2026",
        "orq_982_vazirlar_mahkamasi_2024",
        "orq_687_konstitutsiyaviy_sud",
        "oliy_sud_plenum_16_konstitutsiya_sharh_2023",
        "konstitutsiya_1992_eski_tahrir_arxiv",
    ]:
        assert required in slugs, f"Missing legal source: {required}"

    md_book = ROOT / "data" / "books" / "ozbekiston_konstitutsiyasi_2026_rasmiy_sharhli.md"
    assert md_book.exists() and md_book.stat().st_size > 100_000


def test_enriched_knowledge_files_valid():
    for fname in [
        "constitutional_facts_matrix.json",
        "situational_concepts_uz.json",
        "legacy_traps_1992.json",
        "few_shot_exemplars.json",
        "qa_bank_10k_stats.json",
    ]:
        p = ROOT / "data" / "enriched" / fname
        assert p.exists(), f"Missing {fname}"
        content = json.loads(p.read_text(encoding="utf-8"))
        assert len(content) > 0


def test_qa_bank_10k_populated():
    import sqlite3

    stats = json.loads((ROOT / "data" / "enriched" / "qa_bank_10k_stats.json").read_text(encoding="utf-8"))
    assert stats["final_count"] >= 10000
    assert stats["placeholder_defects"] == 0
    assert stats["cjk_defects"] == 0
    assert stats["empty_defects"] == 0

    con = sqlite3.connect(str(ROOT / "data" / "db" / "konstitutsiya_2026.db"))
    qa_cnt = con.execute("SELECT COUNT(*) FROM search_units WHERE unit_type = 'qa_bank'").fetchone()[0]
    con.close()
    assert qa_cnt >= 10000, f"Expected >= 10,000 qa_bank rows in DB, got {qa_cnt}"
