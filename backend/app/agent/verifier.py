"""Deterministic Output Verifier: extracts <tahlil>/<javob>, validates article citations (1..155),
blocks 1992 legacy hallucinations, strips stray non-Uzbek characters, and attaches official quotes."""

from __future__ import annotations

import json
import pathlib
import re
from dataclasses import dataclass, field
from typing import Any

from app.core.text_uz import normalize_query_uz, normalize_uz
from app.knowledge.retriever import RetrievalResult

_CJK_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]+")
_TAHLIL_RE = re.compile(r"<tahlil>\s*(.*?)\s*</tahlil>", flags=re.S | re.I)
_JAVOB_RE = re.compile(r"<javob>\s*(.*?)\s*</javob>", flags=re.S | re.I)
_STRAY_TAG_RE = re.compile(r"(?:</?(?:tahlil|javob)>?|/(?:tahlil|javob)>)", flags=re.I)


@dataclass
class VerificationResult:
    clean_answer: str
    reasoning_summary: str
    cited_articles: list[int]
    invalid_articles_caught: list[int] = field(default_factory=list)
    legacy_traps_caught: list[str] = field(default_factory=list)
    citations_detail: list[dict[str, Any]] = field(default_factory=list)
    needs_repair: bool = False
    repair_reason: str = ""


class ConstitutionalVerifier:
    def __init__(self, root_dir: pathlib.Path, articles_cache: dict[int, dict[str, Any]]) -> None:
        self.articles_cache = articles_cache
        traps_path = root_dir / "data" / "enriched" / "legacy_traps_1992.json"
        self.legacy_traps = json.loads(traps_path.read_text(encoding="utf-8"))

    def parse_xml_blocks(self, raw_text: str) -> tuple[str, str]:
        tahlil = ""
        m_t = _TAHLIL_RE.search(raw_text)
        if m_t:
            tahlil = m_t.group(1).strip()

        m_j = _JAVOB_RE.search(raw_text)
        if m_j:
            javob = m_j.group(1).strip()
        else:
            # Strip partial/unclosed tags if model finished without </javob> or emitted stray /javob>
            stripped = _TAHLIL_RE.sub("", raw_text).strip()
            javob = stripped if len(stripped) >= 80 else raw_text
        javob = _STRAY_TAG_RE.sub("", javob).strip()

        # Strip any accidental CJK/foreign tokens
        javob = _CJK_RE.sub("", javob).strip()
        tahlil = _CJK_RE.sub("", tahlil).strip()
        return tahlil, javob

    def verify(
        self,
        raw_llm_output: str,
        question: str,
        retrieval: RetrievalResult,
        constitution_only: bool = False,
    ) -> VerificationResult:
        tahlil, javob = self.parse_xml_blocks(raw_llm_output)
        norm_q = normalize_query_uz(question).lower()
        norm_ans = normalize_uz(javob)

        # Remove literal placeholder "X-modda" if model echoed prompt instructions
        javob = re.sub(r"\bX-modda\b\.?", "", javob).strip()
        # Guard against unprompted O'RQ-1158 / fabricated date injection when none of the 5 amended articles (15, 109, 131, 134, 151) were asked/retrieved
        retrieved_nums = {ra.article_number for ra in retrieval.articles}
        amended_set = {15, 109, 131, 134, 151}
        if not (retrieved_nums & amended_set) and "1158" not in norm_q and "2026" not in norm_q:
            javob = re.sub(
                r"[^.!?\n]*O['‘’ʻ`]?RQ-1158[^.!?\n]*[.!?]\s*",
                "",
                javob,
                flags=re.I,
            ).strip()
        norm_ans = normalize_uz(javob)

        # 1. Extract Constitution article citations (supports "27-modda", grouped "27-, 28-, 29-, 41-, 55-moddalari", ranges "59–64-moddalar")
        # Strip external Code/Law article mentions (Codes, O'RQ-1158, Moliya markazi, ... to'g'risida laws, Plenum) within the same clause/sentence
        ans_const_only = re.sub(
            r"(?:[a-z'ʻʼ‘’\-]+\s+(?:kodeksi?(?:ning|ga|da|dan|ni)?|protsessual\s+kodeksi?\w*)|\b(?:jk|jpk|mjtk|fk|fpk|ipk|jik|msiyutk)\b|o'rq-\d+(?:\s+qonun\w*)?|(?:toshkent\s+xalqaro\s+)?moliya\s+markazi\w*|(?:[a-z'ʻʼ‘’\-]+\s+){1,5}to'g'risida(?:gi|[\"”'»]?gi)?\b|(?:oliy\s+sud\s+)?plenum\w*(?:\s+qaror\w*)?|(?:konstitutsiyaviy\s+)?qonun(?:ining|i|ning)\b)(?:(?!konstitutsi)[^.\n;]){0,110}?\b\d{1,3}(?:[¹²³⁴⁵⁶⁷⁸⁹]+)?(?:\s*(?:,|[-–]|va|hamda|yoki|modda\w*|(?:\d{1,2}\s*[-–]?\s*qism\w*))+\s*\d{1,3}(?:[¹²³⁴⁵⁶⁷⁸⁹]+)?)*\s*[-–,]?\s*modda\w*",
            " ",
            norm_ans,
            flags=re.I,
        )
        found_nums: list[int] = []
        for m in re.finditer(r"\b(\d{1,3})\s*-\s*modda", ans_const_only, flags=re.I):
            found_nums.append(int(m.group(1)))
        for grp in re.finditer(r"((?:\b\d{1,3}\s*[-–]?\s*,?\s*(?:va|hamda)?\s*)+)modda", ans_const_only, flags=re.I):
            for num_s in re.findall(r"\b(\d{1,3})\b", grp.group(1)):
                found_nums.append(int(num_s))
        for rng in re.finditer(r"\b(\d{1,3})\s*[–-]\s*(\d{1,3})\s*-\s*modda", ans_const_only, flags=re.I):
            a_start, a_end = int(rng.group(1)), int(rng.group(2))
            if 1 <= a_start < a_end <= 155 and (a_end - a_start) <= 10:
                found_nums.extend(range(a_start, a_end + 1))

        # Grounding cross-check: if the answer text quotes a retrieved article verbatim, ensure that true article is included
        ans_tokens = {w for w in re.findall(r"[a-z']{5,}", norm_ans.lower())}
        if len(ans_tokens) >= 6 and retrieval.articles:
            best_art = None
            best_overlap = 0.0
            for ra in retrieval.articles[:3]:
                art_tokens = {w for w in re.findall(r"[a-z']{5,}", normalize_uz(ra.full_text).lower())}
                if not art_tokens:
                    continue
                overlap = len(ans_tokens & art_tokens) / max(1, len(ans_tokens))
                if overlap > best_overlap:
                    best_overlap = overlap
                    best_art = ra.article_number
            if best_art and best_overlap >= 0.48 and best_art not in found_nums:
                found_nums.insert(0, best_art)
                javob = f"{javob}\n(Aniqlashtirilgan asos: {best_art}-modda)"
        valid_cited: list[int] = []
        invalid_cited: list[int] = []

        asks_external_code = bool(
            re.search(
                r"\b(?:kodeks\w*|qonun(?:i|ida|iga|idan|ining|lar\w*)?|mjtk|jpk|fpk|ipk|jik|msiyutk|plenum)\b",
                norm_q.lower(),
            )
        )
        asks_moliya_special = "1158" in norm_q or "moliya markaz" in norm_q
        allowed_const_arts = {ra.article_number for ra in retrieval.articles if 1 <= ra.article_number <= 155}
        if not asks_external_code and not asks_moliya_special:
            for q_art_m in re.finditer(r"\b(\d{1,3})\s*-\s*modda", norm_q, flags=re.I):
                q_art = int(q_art_m.group(1))
                if 1 <= q_art <= 155:
                    allowed_const_arts.add(q_art)

        # Allow mentioning a requested out-of-range number ONLY when stating it does not exist (whole-word match so "yo'qotish" doesn't match "yo'q")
        denying_nonexistent = bool(
            re.search(r"\bmavjud emas\b|\b155\s*ta modda\b|\byo'q\b", norm_ans.lower())
        )
        ungrounded_const_cited: list[int] = []
        for num in found_nums:
            if 1 <= num <= 155:
                if num in allowed_const_arts and num not in valid_cited:
                    valid_cited.append(num)
                elif (
                    not asks_external_code
                    and not asks_moliya_special
                    and num not in allowed_const_arts
                    and num not in ungrounded_const_cited
                ):
                    ungrounded_const_cited.append(num)
            elif not denying_nonexistent:
                invalid_cited.append(num)

        # Detect ungrounded external code citations when supplementary_notes exist OR strict constitution_only mode is enabled
        unrequested_ext_codes: list[str] = []
        if not asks_external_code and not asks_moliya_special and (constitution_only or retrieval.supplementary_notes):
            notes_low = " ".join(retrieval.supplementary_notes or []).lower()
            ext_code_pat = re.compile(
                r"\b([A-Za-zO‘o‘G‘g‘ʻʼ']+\s+kodeks(?:i|ining)?\s+\d+(?:-\d+)?\s*-\s*modda\w*)",
                flags=re.I,
            )
            for m in ext_code_pat.finditer(norm_ans):
                code_prefix = m.group(1).split()[0].lower()
                if code_prefix not in notes_low:
                    unrequested_ext_codes.append(m.group(1))

        # 2. Check 1992 legacy hallucinations (check negation strictly within a local +-90 char window)
        traps_caught: list[str] = []
        for trap in self.legacy_traps:
            pat = re.compile(trap["legacy_pattern"], flags=re.I)
            for m in pat.finditer(norm_ans):
                win = norm_ans[max(0, m.start() - 90) : min(len(norm_ans), m.end() + 90)].lower()
                if not any(neg in win for neg in ("noto'g'ri", "mumkin emas", "taqiqlanadi", "1992", "ilgari", "eski", "emas")):
                    traps_caught.append(trap["id"])
                    break

        asked_invalid = [int(m) for m in re.findall(r"\b(\d{3,4})\s*-\s*modda", norm_q) if int(m) > 155]
        needs_repair = False
        repair_reason = ""
        if invalid_cited:
            needs_repair = True
            repair_reason = f"Mavjud bo'lmagan modda raqamlari keltirilgan: {invalid_cited}. Konstitutsiyada faqat 1–155-moddalar mavjud."
        elif ungrounded_const_cited:
            needs_repair = True
            repair_reason = (
                f"Kontekstda berilmagan Konstitutsiya moddalari keltirilgan: {ungrounded_const_cited}. "
                f"Faqat KONSTITUTSIYA KONTEKSTIdagi {sorted(allowed_const_arts)} moddalariga tayan."
            )
        elif unrequested_ext_codes:
            needs_repair = True
            repair_reason = (
                f"Savolda so'ralmagan tashqi kodeks havolalari keltirilgan: {unrequested_ext_codes}. "
                f"Faqat Konstitutsiya normalariga asoslanib javob ber."
            )
        elif traps_caught:
            needs_repair = True
            repair_reason = f"1992-yilgi eski Konstitutsiya ma'lumoti aralashgan: {traps_caught}."
        elif not asked_invalid and not retrieval.structural_summary and not asks_moliya_special:
            from app.agent.prompts import extract_required_issues

            # Polarity & Constitutional Scope Validator (catches inverted legal conclusions)
            polarity_errors: list[str] = []
            ans_low_p = norm_ans.lower()
            for m_imm in re.finditer(r"\b(?:butunlay\s+ozod|har\s+qanday\s+javobgarlikdan\s+ozod)\b", ans_low_p):
                win_p = ans_low_p[max(0, m_imm.start() - 30) : min(len(ans_low_p), m_imm.end() + 45)]
                if not any(neg in win_p for neg in ("emas", "anglatmaydi", "yo'q", "ozod etmaydi")):
                    polarity_errors.append("Daxlsizlik mutlaq javobgarlikdan ozodlikni ANGLATMAYDI (protsessual kafolat).")
                    break
            for m_cap in re.finditer(r"\b(?:poytaxt\w*|konstitutsiya\w*)\b.{0,45}\boddiy\s+qonun\b", ans_low_p):
                win_c = ans_low_p[max(0, m_cap.start() - 20) : min(len(ans_low_p), m_cap.end() + 45)]
                if not any(neg in win_c for neg in ("mumkin emas", "emas", "taqiqlan", "yetarli emas", "bo'lmaydi")):
                    polarity_errors.append("Konstitutsiya yoki poytaxtni oddiy qonun bilan o'zgartirib BO'LMAYDI (154-modda: 2/3 konstitutsiyaviy qonun yoki referendum).")
                    break

            if polarity_errors:
                needs_repair = True
                repair_reason = "Mantiqiy inkor/tasdiq xatosi aniqlandi: " + " ".join(polarity_errors)
            raw_no_footer = re.sub(r"(?im)^.*huquqiy\s+asos\s*:.*$", "", javob).strip()
            body_no_footer = normalize_uz(raw_no_footer)
            q_toks = re.findall(r"[a-z']{4,}", norm_q.lower())
            a_toks = re.findall(r"[a-z']{4,}", body_no_footer.lower())
            q_set = set(q_toks)
            novel_toks = [t for t in a_toks if t not in q_set]
            q_4grams = {tuple(q_toks[i : i + 4]) for i in range(max(0, len(q_toks) - 3))}
            a_4grams = [tuple(a_toks[i : i + 4]) for i in range(max(0, len(a_toks) - 3))]
            echo_ratio = (sum(1 for g in a_4grams if g in q_4grams) / len(a_4grams)) if a_4grams else 0.0

            is_question_echo = (
                raw_no_footer.count("?") >= 2
                or (echo_ratio >= 0.35 and len(novel_toks) < 28)
            )
            if not needs_repair and is_question_echo:
                needs_repair = True
                repair_reason = (
                    "Javobda savol matni yoki vaziyat faktlari takrorlangan, ammo huquqiy tahlil va xulosa yozilmagan! "
                    "Savolni ASLO ko'chirma — har bir holatga KONSTITUTSIYA KONTEKSTIdagi moddalar asosida aniq norma va huquqiy baho yoz."
                )
            elif not needs_repair:
                req_issues = extract_required_issues(question)
                if len(req_issues) >= 2:
                    _generic_words = {
                        "qanday", "qancha", "qaysi", "mumkin", "mumkinmi", "muvofiq", "muvofiqmi",
                        "qonuniy", "qonuniymi", "huquqiy", "konstitutsiyaviy", "konstitutsiya",
                        "respublikasi", "ozbekiston", "amaldagi", "tartibda", "baho", "bering",
                        "baholang", "tushuntir", "aniqla", "yorit", "alohida", "masala", "holat",
                        "harakat", "modda", "asosida", "nazaridan", "barcha", "uchta", "ikkita",
                    }
                    # Strip sentences that merely echo a question sentence before checking issue coverage
                    q_sents = [set(re.findall(r"[a-z']{4,}", normalize_uz(s).lower())) for s in req_issues]
                    non_echo_sents: list[str] = []
                    for sent in re.split(r"(?<=[.!?])\s+|\n+", raw_no_footer):
                        s_norm = normalize_uz(sent).lower()
                        s_words = set(re.findall(r"[a-z']{4,}", s_norm))
                        if not s_words:
                            continue
                        if sent.strip().endswith("?"):
                            continue
                        max_ov = max((len(s_words & qw) / max(1, len(s_words)) for qw in q_sents), default=0.0)
                        if max_ov >= 0.85 and "modda" not in s_norm:
                            continue
                        non_echo_sents.append(s_norm)
                    ans_low = " ".join(non_echo_sents)
                    missing_issues: list[str] = []
                    for iss in req_issues:
                        iss_norm = normalize_uz(iss).lower()
                        stems = [
                            w[:5]
                            for w in re.findall(r"[a-z']{5,}", iss_norm)
                            if w not in _generic_words and not w.startswith("konstitut")
                        ]
                        if stems and not any(st in ans_low for st in stems):
                            missing_issues.append(iss[:90])
                    if missing_issues:
                        needs_repair = True
                        repair_reason = (
                            f"Savolning quyidagi majburiy qismlari javobda yoritilmagan: {missing_issues}. "
                            f"Oldingi to'g'ri qismlarni saqlab, aynan shu yetishmayotgan bandlarni ham kontekstdagi moddalar bilan raqamlab to'liq yoz."
                        )
        elif not valid_cited and not (denying_nonexistent and asked_invalid) and retrieval.articles:
            # Grounding safeguard: ensure verified constitutional foundation is explicitly cited
            if asks_moliya_special:
                moliya_const = [ra.article_number for ra in retrieval.articles[:4] if ra.article_number in (15, 151)]
                fallback_arts = moliya_const or ([retrieval.articles[0].article_number] if retrieval.articles[0].article_number > 0 else [])
            else:
                top_art = retrieval.articles[0].article_number
                fallback_arts = [top_art] if top_art > 0 else []
            if fallback_arts:
                art_str = ", ".join(f"{a}-modda" for a in fallback_arts)
                javob = f"{javob}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_str}."
                valid_cited.extend(fallback_arts)
        elif asks_moliya_special and not ({15, 151} & set(valid_cited)):
            moliya_const = [a for a in (15, 151) if a in allowed_const_arts]
            if moliya_const:
                valid_cited = moliya_const + [a for a in valid_cited if a not in moliya_const]
                art_str = ", ".join(f"{a}-modda" for a in moliya_const)
                if "15-modda" not in javob and "151-modda" not in javob:
                    javob = f"{javob}\n\nKonstitutsiyaviy asos: {art_str}."

        # If question asked about >155 Constitutional article explicitly and answer failed to deny it cleanly with 155 total, enforce clean denial
        wrong_154 = bool(re.search(r"154\s*(?:ta)?\s*modda(?:dan)?\s*iborat", norm_ans.lower()))
        clean_155_denial = (
            "155" in norm_ans
            and "mavjud emas" in norm_ans.lower()
            and not wrong_154
            and (str(asked_invalid[0]) in norm_ans if asked_invalid else True)
        )
        if asked_invalid and not asks_external_code and not clean_155_denial:
            javob = (
                f"O‘zbekiston Respublikasi Konstitutsiyasi jami 155 ta moddadan iborat bo‘lib, "
                f"unda {asked_invalid[0]}-modda mavjud emas.\n\n"
                f"Huquqiy asos: Konstitutsiyaning Oltinchi bo‘limi 154–155-moddalar bilan yakunlanadi."
            )
            valid_cited = [154, 155]
            needs_repair = False

        # 3. Attach official verbatim article quotes from 2026 DB
        citations_detail: list[dict[str, Any]] = []
        for art_n in valid_cited:
            art_row = self.articles_cache.get(art_n)
            if art_row:
                citations_detail.append(
                    {
                        "article_number": art_n,
                        "section_title": art_row["section_title"],
                        "chapter_title": art_row["chapter_title"],
                        "official_text": art_row["full_text"],
                        "amendment_note": art_row["amendments"][0] if art_row["amendments"] else "",
                    }
                )

        # Safety net: if ungrounded citations remain in a "Huquqiy asos:" footer line, strip them so prose matches cited_articles
        if ungrounded_const_cited and valid_cited and re.search(r"(?i)huquqiy\s+asos\s*:", javob):
            art_str = ", ".join(f"{a}-modda" for a in valid_cited)
            javob = re.sub(
                r"(?im)^.*huquqiy\s+asos\s*:.*$",
                f"Huquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_str}.",
                javob,
            )

        # Strip dangling numbered/bullet/bold stubs (e.g. "\n\n3.", "\n\n**5.", "\n\n**3.- **Huquqiy oqibat:**") before punctuation trim
        _dangling_re = r"(?:\n+\s*(?:\*\*)?\d{1,2}[.)](?:\*\*)?\s*(?:[-–—*•]+\s*)?(?:\*\*[^:\n*]{1,35}:?\*\*\s*)?|\n+\s*[-•*]\s*)+$"
        javob = re.sub(_dangling_re, "", javob).strip()
        if javob and javob[-1] in ":—,;":
            last_nl = javob.rfind("\n")
            if last_nl > max(40, int(len(javob) * 0.55)):
                javob = javob[:last_nl].strip()
                javob = re.sub(_dangling_re, "", javob).strip()

        # Trim incomplete trailing fragment if generation ever hit max token limit mid-word
        if javob and javob[-1] not in ".!?)\"'’”»":
            last_dot = javob.rfind(".")
            if last_dot > max(40, int(len(javob) * 0.55)):
                javob = javob[: last_dot + 1].strip()

        return VerificationResult(
            clean_answer=javob,
            reasoning_summary=tahlil,
            cited_articles=valid_cited,
            invalid_articles_caught=invalid_cited,
            legacy_traps_caught=traps_caught,
            citations_detail=citations_detail,
            needs_repair=needs_repair,
            repair_reason=repair_reason,
        )
