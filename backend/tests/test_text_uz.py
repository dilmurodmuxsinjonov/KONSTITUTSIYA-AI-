"""Unit tests for Uzbek normalizer, Cyrillic-to-Latin transliteration, apostrophes, and stemmer."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(r"d:\model10101\backend")))

from app.core.text_uz import (
    cyrillic_to_latin,
    expand_legal_idioms_uz,
    normalize_query_uz,
    normalize_uz,
    split_clauses_uz,
    stem_text_uz,
)


def test_cyrillic_to_latin_constitution_terms():
    s = "Ўзбекистон Республикаси Конституциясининг 27-моддаси ва Ғафур Ғулом"
    res = normalize_uz(s)
    assert "O'zbekiston" in res
    assert "Konstitutsiyasining" in res
    assert "27-moddasi" in res
    assert "G'afur G'ulom" in res


def test_apostrophe_unification():
    variants = ["O‘zbekiston", "Oʻzbekiston", "Oʼzbekiston", "O’zbekiston", "O`zbekiston", "O'zbekiston"]
    normalized = {normalize_uz(v) for v in variants}
    assert normalized == {"O'zbekiston"}


def test_agglutinative_stemmer():
    stems = stem_text_uz("Fuqarolarimizning konstitutsiyadagi huquqlari va burchlaridan")
    assert "fuqaro" in stems
    assert "huquq" in stems
    assert "burch" in stems


def test_clause_splitter():
    q = "Fuqaro sud qarorisiz 60 soat ushlab turildi, hamda unga advokat bilan uchrashishga ruxsat berilmadi."
    clauses = split_clauses_uz(q)
    assert len(clauses) >= 2


def test_colloquial_typo_repair_and_idiom_expansion():
    noisy = "agr men telefon sotib olgan bolsam sotuchu menga uni sotgandan son meni qolga olishsa , va bu qurilma ogirlagan bolib chiqsa nima qilishim kerak boladi"
    repaired = normalize_query_uz(noisy)
    assert "agar" in repaired.lower()
    assert "sotuvchi" in repaired.lower()
    assert "qo'lga" in repaired.lower()
    assert "o'g'irlagan" in repaired.lower()
    expansions = expand_legal_idioms_uz(repaired)
    joined = " ".join(expansions).lower()
    assert "aybsizlik prezumpsiyasi" in joined
    assert "48 soat" in joined
