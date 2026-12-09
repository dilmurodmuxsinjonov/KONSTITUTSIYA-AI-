"""Main Konstitutsiya AI Agent Service combining 4-stage Hybrid RAG, local LLM, and Verifier."""

from __future__ import annotations

import re
import time
from typing import Any, AsyncIterator

from app.agent.llm_client import OllamaClient
from app.agent.orchestrator import LegalMicroOrchestrator, should_orchestrate
from app.agent.prompts import DIRECT_SYSTEM_PROMPT, SYSTEM_PROMPT, build_user_prompt
from app.agent.verifier import ConstitutionalVerifier
from app.config import Settings, detect_hardware_profile
from app.core.security import AirGapEnforcer, compute_integrity_seal
from app.core.text_uz import normalize_uz
from app.knowledge.retriever import ConstitutionalRetriever


_OFF_TOPIC_TRIVIA_CUES: tuple[str, ...] = (
    "ob-havo", "yomg'ir", "qor yog'", "palov", "osh pishir", "ovqat pishir",
    "retsept", "sabzi", "guruch", "futbol", "valyuta kursi", "dollar kursi", "kripto narx",
)
_LEGAL_DOMAIN_RE = re.compile(
    r"\b(?:modda\w*|konstitutsi\w*|qonun\w*|kodeks\w*|huquq\w*|sud\w*|davlat\w*|"
    r"prezident\w*|parlament\w*|senat\w*|hokim\w*|prokuror\w*|advokat\w*|militsiya\w*|"
    r"ish|ishga|ishdan|ishda|ishchi\w*|mehnat\w*|maosh\w*|soliq\w*|mulk\w*|uy-joy\w*|"
    r"nikoh\w*|bola\w*|pensiya\w*|saylov\w*|jarima\w*|jazo\w*|shikoyat\w*|murojaat\w*|"
    r"ariza\w*|fuqaro\w*|shaxs\w*|tazyiq\w*|bojxona\w*|vazir\w*|vasiylik\w*|bob\w*|bo'lim\w*)\b"
)
_OFF_TOPIC_REFUSAL = (
    "Kechirasiz, men faqat O‘zbekiston Respublikasi Konstitutsiyasi va amaldagi qonunchiligi "
    "(kodeks hamda qonunlar) bo‘yicha huquqiy savollarga javob beraman. "
    "Iltimos, konstitutsiyaviy yoki huquqiy masala yuzasidan savol bering."
)


class KonstitutsiyaAgentService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.hw_profile = detect_hardware_profile()
        v5_db = settings.root_dir / "data" / "db" / "constitution_only_2026.db"
        db_path = v5_db if (settings.constitution_only and v5_db.exists()) else None
        self.retriever = ConstitutionalRetriever(settings.root_dir, device=settings.embedding_device, db_path=db_path)
        self.verifier = ConstitutionalVerifier(settings.root_dir, self.retriever.articles_cache)
        self.llm = OllamaClient(settings.ollama_base_url)
        self.orchestrator = LegalMicroOrchestrator(self.retriever, self.llm, self.verifier)
        self.available_models: list[str] = []
        self.active_model: str = str(self.hw_profile["recommended_fallback"])
        self.integrity_seal: str = compute_integrity_seal(settings.root_dir, self.active_model)

    async def startup(self) -> None:
        self.available_models = await self.llm.list_models()
        self.active_model = await self.llm.select_best_model(self.settings.preferred_model, self.hw_profile)
        self.integrity_seal = compute_integrity_seal(self.settings.root_dir, self.active_model)
        await self.llm.warmup(self.active_model)

    async def shutdown(self) -> None:
        await self.llm.close()

    @staticmethod
    def _build_retrieval_query(question: str, history: list[dict[str, str]] | None) -> str:
        """Enrich truly short/anaphoric follow-ups with prior topic without hijacking self-contained questions."""
        if not history:
            return question
        last_user = next(
            (t.get("content", "").strip() for t in reversed(history) if t.get("role") == "user" and t.get("content")),
            "",
        )
        if not last_user:
            return question
        q_low = question.strip().lower()
        words = q_low.split()
        has_explicit_art = bool(re.search(r"\b\d{1,3}\s*-\s*modda", q_low))
        is_short = len(words) <= 6 and not has_explicit_art
        has_anaphora = bool(
            re.search(
                r"(?:\b(?:bu|bunda|bunday|shu|shunday|o['‘’]?sha|uning|unga|uni|ular|bundan|shunda|qayerda|qayerga|kimdan)\b|-chi\b|чи\b)",
                q_low,
            )
        )
        # Only prepend Turn 1 when the follow-up is genuinely short/anaphoric (e.g. <11 words AND anaphora, or <=6 words)
        if is_short or (has_anaphora and len(words) <= 11 and not has_explicit_art):
            return f"{last_user[:160]} {question}"
        return question

    @staticmethod
    def _is_clearly_off_topic(question: str, history: list[dict[str, str]] | None) -> bool:
        """Reject explicit non-legal daily trivia only when zero legal cues exist."""
        if history:
            return False
        low = normalize_uz(question).lower()
        has_trivia = any(cue in low for cue in _OFF_TOPIC_TRIVIA_CUES)
        has_legal = bool(_LEGAL_DOMAIN_RE.search(low))
        return has_trivia and not has_legal

    @staticmethod
    def _select_routed_model(
        question: str,
        retrieval: Any,
        default_model: str,
        available_models: list[str],
    ) -> str:
        """Deterministic <1ms complexity router between fast 2B-Q6 and strong direct model."""
        fast_model = "konstitutsiya-uz-ft:2b-q6"
        strong_model = (
            "gemma3:12b"
            if "gemma3:12b" in available_models
            else ("qwen3:8b" if "qwen3:8b" in available_models else default_model)
        )
        # Avoid VRAM reload thrashing when heavy 12B model is pinned on 8GB GPU
        if strong_model == "gemma3:12b" or fast_model not in available_models:
            return strong_model
        low_q = normalize_uz(question).lower()
        if "1158" in low_q or "moliya markaz" in low_q:
            return strong_model
        q_type = getattr(retrieval, "question_type", "factual")
        clause_count = int(getattr(retrieval, "clause_count", 1))
        if (
            q_type in ("exact_article", "direct_article", "structural")
            and clause_count <= 1
            and len(question.split()) <= 12
            and not any(k in low_q for k in ("1992", "eski", "mumkinmi", "emas", "taqiq", "cheklov"))
        ):
            return fast_model
        return strong_model

    async def ask(
        self,
        question: str,
        model_override: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        model = model_override or self.active_model
        if self._is_clearly_off_topic(question, history):
            return {
                "answer": _OFF_TOPIC_REFUSAL,
                "reasoning_summary": "Savol huquqiy yoki konstitutsiyaviy sohaga oid emasligi aniqlandi.",
                "cited_articles": [],
                "citations_detail": [],
                "question_type": "off_topic",
                "retrieval_ms": 0.0,
                "latency_ms": round((time.perf_counter() - t0) * 1000),
                "tokens_per_sec": 0.0,
                "model_used": model,
                "offline_locked": AirGapEnforcer.is_enabled(),
                "integrity_seal": self.integrity_seal,
            }
        retrieval_query = self._build_retrieval_query(question, history)
        is_multi_issue_q = len(retrieval_query) >= 200 or retrieval_query.count("?") >= 2 or retrieval_query.count(".") >= 2
        top_k = max(self.settings.max_context_articles, 7) if is_multi_issue_q else self.settings.max_context_articles
        retrieval = self.retriever.retrieve(retrieval_query, top_k=top_k)
        if not model_override and self.settings.enable_dual_router:
            model = self._select_routed_model(question, retrieval, model, self.available_models)
        is_direct = "-ft:" not in model
        if not is_direct and "2b" in model.lower() and not history and should_orchestrate(question, retrieval):
            orch_res = await self.orchestrator.run(question, model, retrieval)
            return {
                **orch_res,
                "latency_ms": round((time.perf_counter() - t0) * 1000),
                "model_used": model,
                "offline_locked": AirGapEnforcer.is_enabled(),
                "integrity_seal": self.integrity_seal,
            }
        sys_prompt = DIRECT_SYSTEM_PROMPT if is_direct else SYSTEM_PROMPT
        user_prompt = build_user_prompt(question, retrieval, direct_mode=is_direct)
        num_predict = (
            (880 if is_multi_issue_q else 600)
            if is_direct
            else (1150 if (is_multi_issue_q or retrieval.clause_count >= 2 or retrieval.question_type == "situational_logical") else 900)
        )

        llm_res = await self.llm.chat(model, sys_prompt, user_prompt, num_predict=num_predict, history=history)
        verification = self.verifier.verify(llm_res["content"], question, retrieval, constitution_only=self.settings.constitution_only)

        # Single fast deterministic repair pass if an invalid article or 1992 trap was caught
        if verification.needs_repair:
            repair_prompt = (
                f"{user_prompt}\n\n"
                f"DIQQAT, TUZATISH TALAB ETILADI: {verification.repair_reason}\n"
                f"Faqat yuqoridagi KONSTITUTSIYA KONTEKSTIdagi moddalarga tayanib qayta to‘g‘ri javob yoz."
            )
            llm_res = await self.llm.chat(model, sys_prompt, repair_prompt, num_predict=num_predict, history=history)
            verification = self.verifier.verify(llm_res["content"], question, retrieval, constitution_only=self.settings.constitution_only)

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

    async def stream_ask(
        self,
        question: str,
        model_override: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        t0 = time.perf_counter()
        model = model_override or self.active_model
        if self._is_clearly_off_topic(question, history):
            yield {
                "event": "context",
                "question_type": "off_topic",
                "retrieval_ms": 0.0,
                "candidate_articles": [],
            }
            yield {"event": "token", "token": _OFF_TOPIC_REFUSAL}
            yield {
                "event": "done",
                "answer": _OFF_TOPIC_REFUSAL,
                "reasoning_summary": "Savol huquqiy yoki konstitutsiyaviy sohaga oid emasligi aniqlandi.",
                "cited_articles": [],
                "citations_detail": [],
                "question_type": "off_topic",
                "retrieval_ms": 0.0,
                "latency_ms": round((time.perf_counter() - t0) * 1000),
                "tokens_per_sec": 0.0,
                "model_used": model,
                "offline_locked": AirGapEnforcer.is_enabled(),
                "integrity_seal": self.integrity_seal,
            }
            return
        retrieval_query = self._build_retrieval_query(question, history)
        is_multi_issue_q = len(retrieval_query) >= 200 or retrieval_query.count("?") >= 2 or retrieval_query.count(".") >= 2
        top_k = max(self.settings.max_context_articles, 7) if is_multi_issue_q else self.settings.max_context_articles
        retrieval = self.retriever.retrieve(retrieval_query, top_k=top_k)
        if not model_override and self.settings.enable_dual_router:
            model = self._select_routed_model(question, retrieval, model, self.available_models)
        is_direct = "-ft:" not in model
        if not is_direct and "2b" in model.lower() and not history and should_orchestrate(question, retrieval):
            yield {
                "event": "context",
                "question_type": retrieval.question_type,
                "retrieval_ms": retrieval.latency_ms,
                "candidate_articles": [a.article_number for a in retrieval.articles],
            }
            orch_res = await self.orchestrator.run(question, model, retrieval)
            yield {"event": "token", "token": orch_res["answer"]}
            yield {
                "event": "done",
                **orch_res,
                "latency_ms": round((time.perf_counter() - t0) * 1000),
                "model_used": model,
                "offline_locked": AirGapEnforcer.is_enabled(),
                "integrity_seal": self.integrity_seal,
            }
            return
        sys_prompt = DIRECT_SYSTEM_PROMPT if is_direct else SYSTEM_PROMPT
        user_prompt = build_user_prompt(question, retrieval, direct_mode=is_direct)
        num_predict = (
            (880 if is_multi_issue_q else 600)
            if is_direct
            else (1150 if (is_multi_issue_q or retrieval.clause_count >= 2 or retrieval.question_type == "situational_logical") else 900)
        )

        yield {
            "event": "context",
            "question_type": retrieval.question_type,
            "retrieval_ms": retrieval.latency_ms,
            "candidate_articles": [a.article_number for a in retrieval.articles],
        }

        collected: list[str] = []
        gen_t0 = time.perf_counter()
        async for tok in self.llm.stream_chat(model, sys_prompt, user_prompt, num_predict=num_predict, history=history):
            collected.append(tok)
            yield {"event": "token", "token": tok}
        gen_sec = max(0.05, time.perf_counter() - gen_t0)

        raw_full = "".join(collected)
        verification = self.verifier.verify(raw_full, question, retrieval, constitution_only=self.settings.constitution_only)
        if verification.needs_repair:
            repair_prompt = (
                f"{user_prompt}\n\nDIQQAT, TUZATISH: {verification.repair_reason}\n"
                f"Faqat KONTEKSTdagi amaldagi 2026 moddalariga tayanib javob yoz."
            )
            llm_res = await self.llm.chat(model, sys_prompt, repair_prompt, num_predict=num_predict, history=history)
            verification = self.verifier.verify(llm_res["content"], question, retrieval, constitution_only=self.settings.constitution_only)

        total_ms = round((time.perf_counter() - t0) * 1000)
        approx_tok_s = round(max(1, len(raw_full.split())) * 1.6 / gen_sec, 1)
        yield {
            "event": "done",
            "answer": verification.clean_answer,
            "reasoning_summary": verification.reasoning_summary,
            "cited_articles": verification.cited_articles,
            "citations_detail": verification.citations_detail,
            "question_type": retrieval.question_type,
            "retrieval_ms": retrieval.latency_ms,
            "latency_ms": total_ms,
            "tokens_per_sec": approx_tok_s,
            "model_used": model,
            "offline_locked": AirGapEnforcer.is_enabled(),
            "integrity_seal": self.integrity_seal,
        }
