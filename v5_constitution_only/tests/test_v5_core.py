"""Unit & integrity tests for isolated V5.0 Constitution-Only core."""

from __future__ import annotations

import json
import pathlib
import sqlite3
import sys

ROOT = pathlib.Path(r"d:\model10101")
V5_DIR = ROOT / "v5_constitution_only"
sys.path.insert(0, str(V5_DIR))

from core.rule_engine import (
    at_least_fraction,
    compute_numeric_facts,
    evaluate_scope,
    final_gate,
    strict_majority,
)


def test_canonical_155_and_preamble() -> None:
    rows = [json.loads(l) for l in (V5_DIR / "data" / "canonical.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(rows) == 156
    assert rows[0]["id"] == "PREAMBLE"
    nums = {r["article_number"] for r in rows[1:]}
    assert nums == set(range(1, 156))
    art109 = next(r for r in rows if r["article_number"] == 109)
    assert "24¹)" in art109["official_text"]


def test_constitution_only_db_has_zero_external_docs() -> None:
    db = ROOT / "data" / "db" / "constitution_only_2026.db"
    assert db.exists()
    with sqlite3.connect(str(db)) as conn:
        art_cnt = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        ext_cnt = conn.execute("SELECT COUNT(*) FROM search_units WHERE unit_type IN ('law_clause','commentary','concept','fact')").fetchone()[0]
        assert art_cnt == 155
        assert ext_cnt == 0


def test_rule_engine_math_and_scope() -> None:
    assert strict_majority(150) == 76
    assert at_least_fraction(150, 1, 3) == 50
    assert at_least_fraction(150, 2, 3) == 100
    assert at_least_fraction(65, 2, 3) == 44
    assert "yarmidan ko'pi=76 (yetarli emas)" in compute_numeric_facts("150 nafar deputatdan 75 nafari ovoz berdi")[0]
    assert evaluate_scope("Mehnat kodeksida ta'til necha kun?").status == "OUT_OF_SCOPE"
    assert evaluate_scope("1992-yilgi Konstitutsiya 46-modda").status == "MIXED"
    assert evaluate_scope("134-modda Oliy sud maqomi").status == "IN_SCOPE"


def test_final_gate_catches_external_leak_and_truncation() -> None:
    s = evaluate_scope("58-modda")
    g1 = final_gate("<tahlil>58-modda.</tahlil><javob>Oila kodeksi 2-modda bo'yicha teng.</javob>", {58}, s)
    assert "EXTERNAL_SOURCE_LEAK" in g1.errors
    g2 = final_gate("<tahlil>58</tahlil><javob>58-moddaga ko'ra xotin-qizlar va</javob>", {58}, s)
    assert "TRUNCATED" in g2.errors
    g3 = final_gate("<tahlil>58</tahlil><javob>58-moddaga ko'ra xotin-qizlar va erkaklar teng huquqlidirlar.</javob>", {58}, s)
    assert g3.status == "COMPLETE" and g3.cited_articles == [58]
    g4 = final_gate("134-modda fuqarolik, jinoiy, iqtisodiy va ma'muriy sud ishlarini yuritish.", {134}, evaluate_scope("134-modda"))
    assert g4.status == "COMPLETE" and "EXTERNAL_SOURCE_LEAK" not in g4.errors
