"""Async Ollama client with automatic fine-tuned model selection, warmup, and streaming."""

from __future__ import annotations

import json
import re
from typing import Any, AsyncIterator

import httpx

_THINK_TAG_RE = re.compile(r"<think>.*?</think>", flags=re.S | re.I)


class OllamaClient:
    def __init__(self, base_url: str = "http://127.0.0.1:11434") -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(base_url=self.base_url, timeout=httpx.Timeout(300.0, connect=5.0))

    async def list_models(self) -> list[str]:
        try:
            r = await self._client.get("/api/tags")
            r.raise_for_status()
            return [m["name"] for m in r.json().get("models", [])]
        except Exception:
            return []

    async def select_best_model(self, preferred: str, hw_profile: dict[str, Any]) -> str:
        available = await self.list_models()
        if preferred != "auto" and preferred in available:
            return preferred
        # Priority: on GPU high (>=5.5GB VRAM), prefer Gemma3-12B or Qwen3-8B for exhaustive accuracy
        if int(hw_profile.get("vram_mb", 0)) >= 5500:
            priority = ["gemma3:12b", "qwen3:8b", "konstitutsiya-uz-ft:2b-q6", "konstitutsiya-uz-ft:2b", "konstitutsiya-uz-ft:4b", "konstitutsiya-uz:8b"]
        else:
            priority = ["konstitutsiya-uz-ft:2b-q6", "konstitutsiya-uz-ft:2b", "konstitutsiya-uz-ft:4b", "konstitutsiya-uz:4b", "konstitutsiya-uz:8b"]
        for candidate in priority:
            if candidate in available:
                return candidate
        return available[0] if available else str(hw_profile.get("recommended_fallback", "konstitutsiya-uz:8b"))

    async def warmup(self, model: str) -> bool:
        try:
            r = await self._client.post(
                "/api/chat",
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": "Tayyor"}],
                    "stream": False,
                    "think": False,
                    "keep_alive": -1,
                    "options": {"num_predict": 1},
                },
            )
            return r.status_code == 200
        except Exception:
            return False

    @staticmethod
    def _build_messages(
        system_prompt: str,
        user_prompt: str,
        history: list[dict[str, str]] | None = None,
    ) -> list[dict[str, str]]:
        """Assemble [system, trimmed recent chat turns, current grounded RAG user prompt]."""
        msgs: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        if history:
            for turn in history[-6:]:
                role = turn.get("role", "")
                content = (turn.get("content") or "").strip()
                if role in ("user", "assistant") and content:
                    if len(content) > 600:
                        content = content[:600].rsplit(" ", 1)[0] + "..."
                    msgs.append({"role": role, "content": content})
        msgs.append({"role": "user", "content": user_prompt})
        return msgs

    async def chat(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        num_predict: int = 580,
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        payload = {
            "model": model,
            "messages": self._build_messages(system_prompt, user_prompt, history),
            "stream": False,
            "think": False,
            "keep_alive": -1,
            "options": {
                "temperature": 0.05,
                "top_p": 0.85,
                "top_k": 20,
                "repeat_penalty": 1.10,
                "num_ctx": 5120,
                "num_predict": num_predict,
            },
        }
        r = await self._client.post("/api/chat", json=payload)
        r.raise_for_status()
        data = r.json()
        raw_content = data.get("message", {}).get("content", "")
        raw_content = _THINK_TAG_RE.sub("", raw_content).strip()
        eval_count = data.get("eval_count", 0)
        eval_ns = data.get("eval_duration", 1) or 1
        return {
            "content": raw_content,
            "eval_count": eval_count,
            "tokens_per_sec": round(eval_count / (eval_ns / 1e9), 1) if eval_count else 0.0,
        }

    async def stream_chat(
        self,
        model: str,
        system_prompt: str,
        user_prompt: str,
        num_predict: int = 580,
        history: list[dict[str, str]] | None = None,
    ) -> AsyncIterator[str]:
        payload = {
            "model": model,
            "messages": self._build_messages(system_prompt, user_prompt, history),
            "stream": True,
            "think": False,
            "keep_alive": -1,
            "options": {
                "temperature": 0.05,
                "top_p": 0.85,
                "top_k": 20,
                "repeat_penalty": 1.10,
                "num_ctx": 5120,
                "num_predict": num_predict,
            },
        }
        async with self._client.stream("POST", "/api/chat", json=payload) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line:
                    continue
                chunk = json.loads(line)
                token = chunk.get("message", {}).get("content", "")
                if token:
                    yield token
                if chunk.get("done"):
                    break

    async def close(self) -> None:
        await self._client.aclose()
