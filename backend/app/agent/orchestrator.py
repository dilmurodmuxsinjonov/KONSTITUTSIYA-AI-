"""V3 Legal Micro-Orchestrator: decomposes multi-issue queries into per-issue retrieval, micro-generation, local verification, and deterministic composition."""

from __future__ import annotations

import re
import time
from typing import Any

from app.agent.llm_client import OllamaClient
from app.agent.prompts import SYSTEM_PROMPT, _build_numeric_helper
from app.agent.verifier import ConstitutionalVerifier
from app.knowledge.retriever import ConstitutionalRetriever, RetrievalResult
from app.core.text_uz import normalize_uz


def decompose_for_micro_orchestrator(question: str) -> list[str]:
    """Split a multi-issue Uzbek legal query into 2..5 self-contained sub-tasks."""
    q_clean = re.sub(r"\s+", " ", question.strip())
    if not q_clean:
        return []

    raw_sents = [
        p.strip()
        for p in re.split(r"(?<=[?;])\s+|(?<=[a-zA-Zа-яА-Яo‘g‘ʻʼ'\)])\.\s+", q_clean)
        if len(p.strip()) >= 14
    ]
    if len(raw_sents) < 2:
        return []

    # Detect Pattern B: case fact sentences followed by "Ushbu uchta holatga ... baho bering"
    summary_re = re.compile(
        r"\b(?:ushbu|mazkur|yuqoridagi)\s+(?:uchta|ikkita|to['‘’ʼ]?rtta|barcha|har\s+bir)?\s*"
        r"(?:holat|harakat|talab|qoida|masala|fikr)\w*\b.*?\b(?:baho\s+bering|baholang|tekshiring|aniqlang)\b",
        flags=re.I,
    )
    fact_sents: list[str] = []
    q_or_cmd_sents: list[str] = []
    summary_lens = ""
    for i, s in enumerate(raw_sents):
        if not summary_lens and summary_re.search(normalize_uz(s)):
            summary_lens = s
            continue
        if "?" in s or re.search(
            r"\b(?:tushuntiring|aniqlang|sanab\s+o['‘’ʼ]?ting|keltiring|baho\s+bering|baholang|tekshiring)\b",
            normalize_uz(s),
            flags=re.I,
        ):
            q_or_cmd_sents.append(s)
        else:
            fact_sents.append(s)

    sub_tasks: list[str] = []
    if summary_lens and len(fact_sents) >= 2:
        # Pair each concrete violation/fact sentence with the overarching legal lens
        lens_hint = re.sub(
            r"^(?:Ushbu|Mazkur)\s+(?:uchta|ikkita|barcha)?\s*(?:holatlarga|harakatlarga|talablarga|fikrlarga)\s*",
            "",
            summary_lens,
            flags=re.I,
        ).strip()
        # Drop pure 1-sentence scene intro if >3 fact sentences (e.g. "Tadbirkor ... yuritadi." before 3 violations)
        if len(fact_sents) >= 4 and not re.search(
            r"\b(?:taqiq|rad|olib\s+qo['‘’ʼ]?y|aralash|majbur|ruxsat|berilma|yopiq|chekl|inkor|buz|to['‘’ʼ]?xtat|oshkor)\w*\b",
            normalize_uz(fact_sents[0]),
            flags=re.I,
        ):
            fact_sents = fact_sents[1:]
        for f in fact_sents[:4]:
            sub_tasks.append(f"{f} (Huquqiy mezon: {lens_hint})")
        for extra_q in q_or_cmd_sents[:2]:
            sub_tasks.append(extra_q)
    elif len(q_or_cmd_sents) >= 2:
        # Pattern A / C: multiple explicit questions or commands; attach short premise or Q1 topic if pronouns appear
        premise = fact_sents[0] if len(fact_sents) == 1 else (" ".join(fact_sents[:2]) if fact_sents else "")
        anchor_topic = premise if premise else q_or_cmd_sents[0][:140]
        for idx, qs in enumerate(q_or_cmd_sents[:5]):
            if idx == 0 and premise:
                sub_tasks.append(f"{premise} {qs}")
            elif idx > 0 and anchor_topic and re.search(r"\b(?:ular|uning|bunday|ushbu|mazkur|bu)\b", normalize_uz(qs), flags=re.I):
                sub_tasks.append(f"{anchor_topic} — {qs}")
            else:
                sub_tasks.append(qs)
    elif len(raw_sents) >= 3:
        # Pattern D: L4 narrative + multi-topic final instruction -> split narrative into 2-3 focused chunks
        if summary_re.search(normalize_uz(raw_sents[-1])) or len(raw_sents[-1]) > 110:
            lens = raw_sents[-1]
            body_sents = raw_sents[:-1]
            # Group body sentences into at most 4 sub-tasks
            if len(body_sents) <= 4:
                for bs in body_sents:
                    sub_tasks.append(f"{bs} ({lens[:160]})")
            else:
                mid = len(body_sents) // 2
                sub_tasks.append(" ".join(body_sents[:mid]) + f" ({lens[:160]})")
                sub_tasks.append(" ".join(body_sents[mid:]) + f" ({lens[:160]})")
        else:
            sub_tasks = raw_sents[:5]

    return sub_tasks[:5]


def should_orchestrate(question: str, retrieval: RetrievalResult) -> bool:
    """Decide whether a query benefits from V3 per-issue micro-orchestration."""
    norm_q = normalize_uz(question).lower()
    if retrieval.structural_summary:
        return False
    if "1158" in norm_q or "moliya markaz" in norm_q:
        return False
    if re.search(r"\b\d{3,4}\s*-\s*modda", norm_q):
        asked_nums = [int(m) for m in re.findall(r"\b(\d{3,4})\s*-\s*modda", norm_q)]
        if any(n > 155 for n in asked_nums):
            return False
    sub_tasks = decompose_for_micro_orchestrator(question)
    if len(sub_tasks) < 2:
        return False
    return (
        len(question) >= 175
        or question.count("?") >= 2
        or retrieval.question_type == "situational_logical"
    )


def _build_micro_prompt(sub_task: str, full_question: str, sub_ret: RetrievalResult, idx: int, total: int) -> str:
    """Build a compact, distraction-free prompt with only 2-4 local articles for one sub-task."""
    parts = ["KONSTITUTSIYA KONTEKSTI (2026-yil amaldagi rasmiy tahrir):"]
    for art in sub_ret.articles[:4]:
        cap = 2000
        snip = ""
        if art.matched_snippets and len(art.full_text) > cap:
            snip = "[ENG MOS QISM]:\n" + "\n".join(art.matched_snippets[:2]) + "\n\n[MODDA BOSHI]:\n"
        body = art.full_text if len(art.full_text) <= cap else art.full_text[:cap].rsplit(" ", 1)[0] + "..."
        amend = f"\n[2026 O‘RQ-1158]: {art.amendments[0]}" if art.amendments else ""
        parts.append(f"[{art.article_number}-modda]\n{snip}{body}{amend}")

    num_helper = _build_numeric_helper(sub_task + " " + full_question)
    if num_helper:
        parts.append(num_helper)

    parts.append(f"VAZIFA ({idx}/{total}):\n{sub_task}")
    parts.append(
        "(Ko‘rsatma: FAQAT yuqoridagi bitta VAZIFAga KONSTITUTSIYA KONTEKSTIdagi moddalar asosida javob ber! "
        "Savol matnini qayta ko‘chirma! Avval <tahlil> ichida mos modda, qism va shartni (muddat, ovoz, istisno) aniqla. "
        "So‘ng <javob> ichida 2–4 jumlada aniq konstitutsiyaviy normani, faktga tatbiqini (qonuniy/noqonuniy) va yakuniy xulosani yoz. "
        "Kontekstda yo‘q modda raqamini yoki so‘ralmagan kodeksni ASLO qo‘shma!)"
    )
    return "\n\n".join(parts)


class LegalMicroOrchestrator:
    """Executes per-issue retrieval, focused 2B micro-generation, local verification, and deterministic composition."""

    def __init__(
        self,
        retriever: ConstitutionalRetriever,
        llm: OllamaClient,
        verifier: ConstitutionalVerifier,
    ) -> None:
        self.retriever = retriever
        self.llm = llm
        self.verifier = verifier

    async def run(
        self,
        question: str,
        model: str,
        base_retrieval: RetrievalResult,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        sub_tasks = decompose_for_micro_orchestrator(question)
        if len(sub_tasks) < 2:
            sub_tasks = [question]

        total = len(sub_tasks)
        sub_answers: list[str] = []
        sub_reasonings: list[str] = []
        cited_articles: list[int] = []
        tps_samples: list[float] = []
        total_ret_ms = base_retrieval.latency_ms

        for idx, sub_task in enumerate(sub_tasks, start=1):
            sub_ret = self.retriever.retrieve(sub_task, top_k=4)
            total_ret_ms += sub_ret.latency_ms
            micro_prompt = _build_micro_prompt(sub_task, question, sub_ret, idx, total)

            llm_res = await self.llm.chat(model, SYSTEM_PROMPT, micro_prompt, num_predict=400, history=None)
            if llm_res.get("tokens_per_sec"):
                tps_samples.append(float(llm_res["tokens_per_sec"]))

            ver = self.verifier.verify(llm_res["content"], sub_task, sub_ret)
            # Local anti-echo / emptiness check for a single sub-task
            clean_body = re.sub(r"(?im)^.*huquqiy\s+asos\s*:.*$", "", ver.clean_answer).strip()
            if ver.needs_repair or len(clean_body) < 40:
                reason = ver.repair_reason or "Javob juda qisqa yoki savolni takrorlagan."
                repair_prompt = (
                    f"{micro_prompt}\n\nDIQQAT, TUZATISH: {reason}\n"
                    f"Faqat KONTEKSTdagi moddalar asosida aniq norma va huquqiy xulosa yoz."
                )
                llm_res = await self.llm.chat(model, SYSTEM_PROMPT, repair_prompt, num_predict=400, history=None)
                if llm_res.get("tokens_per_sec"):
                    tps_samples.append(float(llm_res["tokens_per_sec"]))
                ver = self.verifier.verify(llm_res["content"], sub_task, sub_ret)
                clean_body = re.sub(r"(?im)^.*huquqiy\s+asos\s*:.*$", "", ver.clean_answer).strip()

            # Strip leading redundant numbering if model already added "1)"
            clean_body = re.sub(r"^\s*\d{1,2}[.)]\s*", "", clean_body).strip()
            sub_answers.append(f"{idx}) {clean_body}")
            if ver.reasoning_summary:
                sub_reasonings.append(f"{idx}) {ver.reasoning_summary}")
            for art_n in ver.cited_articles:
                if art_n not in cited_articles:
                    cited_articles.append(art_n)

        composed = "\n\n".join(sub_answers)
        if cited_articles:
            art_str = ", ".join(f"{a}-modda" for a in cited_articles)
            composed = f"{composed}\n\nHuquqiy asos: O‘zbekiston Respublikasi Konstitutsiyasining {art_str}."

        citations_detail: list[dict[str, Any]] = []
        for art_n in cited_articles:
            art_row = self.verifier.articles_cache.get(art_n)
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

        avg_tps = round(sum(tps_samples) / len(tps_samples), 1) if tps_samples else 0.0
        return {
            "answer": composed,
            "reasoning_summary": " ".join(sub_reasonings)[:900],
            "cited_articles": cited_articles,
            "citations_detail": citations_detail,
            "question_type": base_retrieval.question_type,
            "retrieval_ms": round(total_ret_ms, 1),
            "latency_ms": round((time.perf_counter() - t0) * 1000),
            "tokens_per_sec": avg_tps,
        }
