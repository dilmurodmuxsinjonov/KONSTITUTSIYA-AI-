"""Main Konstitutsiya AI Agent Service combining 4-stage Hybrid RAG, local LLM, and Verifier."""

from __future__ import annotations

import time
from typing import Any, AsyncIterator

from app.agent.llm_client import OllamaClient
from app.agent.prompts import SYSTEM_PROMPT, build_user_prompt
from app.agent.verifier import ConstitutionalVerifier
from app.config import Settings, detect_hardware_profile
from app.core.security import AirGapEnforcer, compute_integrity_seal
from app.knowledge.retriever import ConstitutionalRetriever


class KonstitutsiyaAgentService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.hw_profile = detect_hardware_profile()
        self.retriever = ConstitutionalRetriever(settings.root_dir, device=settings.embedding_device)
        self.verifier = ConstitutionalVerifier(settings.root_dir, self.retriever.articles_cache)
        self.llm = OllamaClient(settings.ollama_base_url)
        self.active_model: str = str(self.hw_profile["recommended_fallback"])
        self.integrity_seal: str = compute_integrity_seal(settings.root_dir, self.active_model)

    async def startup(self) -> None:
        self.active_model = await self.llm.select_best_model(self.settings.preferred_model, self.hw_profile)
        self.integrity_seal = compute_integrity_seal(self.settings.root_dir, self.active_model)
        await self.llm.warmup(self.active_model)

    async def shutdown(self) -> None:
        await self.llm.close()

    async def ask(self, question: str, model_override: str | None = None) -> dict[str, Any]:
        t0 = time.perf_counter()
        model = model_override or self.active_model
        retrieval = self.retriever.retrieve(question, top_k=self.settings.max_context_articles)
        user_prompt = build_user_prompt(question, retrieval)

        llm_res = await self.llm.chat(model, SYSTEM_PROMPT, user_prompt)
        verification = self.verifier.verify(llm_res["content"], question, retrieval)

        # Single fast deterministic repair pass if an invalid article or 1992 trap was caught
        if verification.needs_repair:
            repair_prompt = (
                f"{user_prompt}\n\n"
                f"DIQQAT, TUZATISH TALAB ETILADI: {verification.repair_reason}\n"
                f"Faqat yuqoridagi KONSTITUTSIYA KONTEKSTIdagi moddalarga tayanib qayta to‘g‘ri javob yoz."
            )
            llm_res = await self.llm.chat(model, SYSTEM_PROMPT, repair_prompt)
            verification = self.verifier.verify(llm_res["content"], question, retrieval)

        total_ms = round((time.perf_counter() - t0) * 1000)
        return {
            "answer": verification.clean_answer,
            "reasoning_summary": verification.reasoning_summary,
            "cited_articles": verification.cited_articles,
            "citations_detail": verification.citations_detail,
            "question_type": retrieval.question_type,
            "retrieval_ms": retrieval.latency_ms,
            "latency_ms": total_ms,
            "tokens_per_sec": llm_res["tokens_per_sec"],
            "model_used": model,
            "offline_locked": AirGapEnforcer.is_enabled(),
            "integrity_seal": self.integrity_seal,
        }

    async def stream_ask(self, question: str, model_override: str | None = None) -> AsyncIterator[dict[str, Any]]:
        t0 = time.perf_counter()
        model = model_override or self.active_model
        retrieval = self.retriever.retrieve(question, top_k=self.settings.max_context_articles)
        user_prompt = build_user_prompt(question, retrieval)

        yield {
            "event": "context",
            "question_type": retrieval.question_type,
            "retrieval_ms": retrieval.latency_ms,
            "candidate_articles": [a.article_number for a in retrieval.articles],
        }

        collected: list[str] = []
        async for tok in self.llm.stream_chat(model, SYSTEM_PROMPT, user_prompt):
            collected.append(tok)
            yield {"event": "token", "token": tok}

        raw_full = "".join(collected)
        verification = self.verifier.verify(raw_full, question, retrieval)
        if verification.needs_repair:
            repair_prompt = (
                f"{user_prompt}\n\nDIQQAT, TUZATISH: {verification.repair_reason}\n"
                f"Faqat KONTEKSTdagi amaldagi 2026 moddalariga tayanib javob yoz."
            )
            llm_res = await self.llm.chat(model, SYSTEM_PROMPT, repair_prompt)
            verification = self.verifier.verify(llm_res["content"], question, retrieval)

        total_ms = round((time.perf_counter() - t0) * 1000)
        yield {
            "event": "done",
            "answer": verification.clean_answer,
            "reasoning_summary": verification.reasoning_summary,
            "cited_articles": verification.cited_articles,
            "citations_detail": verification.citations_detail,
            "latency_ms": total_ms,
            "model_used": model,
            "offline_locked": AirGapEnforcer.is_enabled(),
            "integrity_seal": self.integrity_seal,
        }
