"""V5.0 Constitution-Only Scope Gate (L03), Deterministic Rule Engine (L10), and Final Gate (L15)."""

from __future__ import annotations

import json
import math
import pathlib
import re
from dataclasses import dataclass, field

V5_DIR = pathlib.Path(__file__).resolve().parents[1]
REGISTRY_PATH = V5_DIR / "data" / "rule_registry.json"

EXTERNAL_LAW_RE = re.compile(
    r"\b(?:(?:jinoyat|oila|fuqarolik|mehnat|soliq|bojxona|ma['‘’ʼ]?muriy\s+javobgarlik|budjet|"
    r"jinoyat-protsessual|fuqarolik\s+protsessual|iqtisodiy\s+protsessual)\s+kodeks\w*|"
    r"mjtk|jpk|fpk|ipk|jik|plenum\w*|farmon\w*|vazirlar\s+mahkamasi\s+qarori)\b",
    flags=re.I,
)
LEGACY_1992_RE = re.compile(r"\b(?:1992|eski\s+tahrir|oldingi\s+tahrir)\b", flags=re.I)


def strict_majority(n: int) -> int:
    return n // 2 + 1


def at_least_fraction(n: int, a: int, b: int) -> int:
    return (n * a + b - 1) // b


@dataclass
class ScopeResult:
    status: str  # IN_SCOPE | MIXED | OUT_OF_SCOPE
    has_external_law: bool
    has_legacy_1992: bool
    note: str = ""


def evaluate_scope(question: str) -> ScopeResult:
    has_ext = bool(EXTERNAL_LAW_RE.search(question))
    has_leg = bool(LEGACY_1992_RE.search(question))
    has_const_cue = bool(re.search(r"konstitutsiya|modda|prezident|parlament|oliy\s+majlis|senat|sud|huquq|burch", question, flags=re.I))
    if has_ext and not has_const_cue:
        return ScopeResult(
            status="OUT_OF_SCOPE",
            has_external_law=True,
            has_legacy_1992=has_leg,
            note="Savol Konstitutsiyadan tashqari kodeks/qonun haqida; faqat amaldagi Konstitutsiyadagi tegishli asos ko'rsatiladi.",
        )
    if has_ext or has_leg:
        return ScopeResult(
            status="MIXED",
            has_external_law=has_ext,
            has_legacy_1992=has_leg,
            note="Faqat amaldagi 2026-yilgi Konstitutsiya (1–155) normalari qo'llanadi; tashqi qonun/eski tahrir tasdiqlanmaydi.",
        )
    return ScopeResult(status="IN_SCOPE", has_external_law=False, has_legacy_1992=False)


def compute_numeric_facts(question: str) -> list[str]:
    facts: list[str] = []
    pat = re.compile(
        r"(\d{2,3})\s+(?:nafar\s+)?(?:deputat|senator|a['‘’ʼ]?zo)\w*(?:\s+\w+){0,4}?\s+(\d{1,3})\s*(?:nafar|ta|ovoz)",
        flags=re.I,
    )
    seen: set[tuple[int, int]] = set()
    for m in pat.finditer(question):
        total, votes = int(m.group(1)), int(m.group(2))
        if total < 10 or votes > total or (total, votes) in seen:
            continue
        seen.add((total, votes))
        maj = strict_majority(total)
        one_third = at_least_fraction(total, 1, 3)
        two_thirds = at_least_fraction(total, 2, 3)
        facts.append(
            f"Jami {total} dan {votes}: 1/3={one_third} ({'yetarli' if votes>=one_third else 'yetarli emas'}), "
            f"yarmidan ko'pi={maj} ({'yetarli' if votes>=maj else 'yetarli emas'}), "
            f"2/3={two_thirds} ({'yetarli' if votes>=two_thirds else 'yetarli emas'})."
        )
    return facts


@dataclass
class GateResult:
    status: str  # COMPLETE | PARTIAL | OUT_OF_SCOPE
    clean_answer: str
    cited_articles: list[int] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def final_gate(raw_answer: str, allowed_articles: set[int], scope: ScopeResult) -> GateResult:
    errors: list[str] = []
    # Extract <javob> if XML present
    m_j = re.search(r"<javob>(.*?)</javob>", raw_answer, flags=re.S | re.I)
    if m_j:
        text = m_j.group(1)
    else:
        stripped = re.sub(r"<tahlil>.*?</tahlil>", "", raw_answer, flags=re.S | re.I).strip()
        text = stripped if len(stripped) >= 80 else raw_answer
    text = re.sub(r"</?(?:tahlil|javob)>", "", text, flags=re.I).strip()

    # Check truncation (allow ending with punctuation or article reference like "28-modda")
    if text and text[-1] not in ".!?»\"')" and not re.search(r"(?:-modda|\d)$", text, flags=re.I):
        errors.append("TRUNCATED")

    # Check external law mentions in output
    if EXTERNAL_LAW_RE.search(text):
        errors.append("EXTERNAL_SOURCE_LEAK")

    # Check cited article numbers
    cited = []
    for am in re.finditer(r"\b(\d{1,3})\s*-\s*modda", text, flags=re.I):
        num = int(am.group(1))
        if not (1 <= num <= 155):
            errors.append(f"INVALID_ART_{num}")
        elif allowed_articles and num not in allowed_articles:
            errors.append(f"UNGROUNDED_ART_{num}")
        elif num not in cited:
            cited.append(num)

    if scope.status == "OUT_OF_SCOPE" and not cited:
        return GateResult(status="OUT_OF_SCOPE", clean_answer=text, cited_articles=[], errors=errors)
    status = "COMPLETE" if not errors else "PARTIAL"
    return GateResult(status=status, clean_answer=text, cited_articles=cited, errors=errors)
