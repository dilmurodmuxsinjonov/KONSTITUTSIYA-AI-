"""OpenAI-compatible /v1/chat/completions endpoint for automated judge evaluation harnesses."""

from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import APIRouter, Request

from app.api.schemas import OpenAIChatRequest

router = APIRouter(prefix="/v1", tags=["OpenAI-Compatible"])


@router.post("/chat/completions")
async def chat_completions(req: OpenAIChatRequest, request: Request) -> dict[str, Any]:
    agent = request.app.state.agent
    user_messages = [m.content for m in req.messages if m.role == "user"]
    question = user_messages[-1] if user_messages else ""
    history = [{"role": m.role, "content": m.content} for m in req.messages[:-1] if m.role in ("user", "assistant")]
    res = await agent.ask(question, history=history or None)

    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:12]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": res["model_used"],
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": res["answer"]},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        },
        "konstitutsiya_meta": {
            "cited_articles": res["cited_articles"],
            "latency_ms": res["latency_ms"],
            "integrity_seal": res["integrity_seal"],
        },
    }
