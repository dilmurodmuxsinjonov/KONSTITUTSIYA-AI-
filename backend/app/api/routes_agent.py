"""Primary competition Agent API endpoints (/api/v1/ask, /stream, /batch, /articles)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.api.schemas import AskRequest, AskResponse, BatchAskRequest, PredictRequest

router = APIRouter(prefix="/api/v1", tags=["Agent"])


@router.post("/ask", response_model=AskResponse)
async def ask_question(req: AskRequest, request: Request) -> dict[str, Any]:
    agent = request.app.state.agent
    history = [h.model_dump() for h in req.history] if req.history else None
    return await agent.ask(req.question, model_override=req.model, history=history)


@router.post("/predict", response_model=AskResponse)
async def predict_compat(req: PredictRequest, request: Request) -> dict[str, Any]:
    """Compatibility alias for clients or harnesses posting to /api/v1/predict."""
    raw = next(
        (v.strip() for v in (req.question, req.prompt, req.query, req.text, req.input) if isinstance(v, str) and v.strip()),
        "",
    )
    if len(raw) < 2:
        raise HTTPException(status_code=422, detail="Savol matni ('question', 'prompt', 'query', 'text' yoki 'input') bo'sh bo'lmasligi kerak.")
    agent = request.app.state.agent
    return await agent.ask(raw[:2000], model_override=req.model)


@router.post("/stream")
async def stream_question(req: AskRequest, request: Request) -> StreamingResponse:
    agent = request.app.state.agent
    history = [h.model_dump() for h in req.history] if req.history else None

    async def event_gen():
        async for item in agent.stream_ask(req.question, model_override=req.model, history=history):
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.post("/batch")
async def batch_ask(req: BatchAskRequest, request: Request) -> dict[str, Any]:
    agent = request.app.state.agent
    results = []
    for idx, q in enumerate(req.questions, start=1):
        res = await agent.ask(q, model_override=req.model)
        results.append({"index": idx, "question": q, **res})
    return {"count": len(results), "results": results}


@router.get("/articles")
async def list_articles(request: Request, search: str = "") -> dict[str, Any]:
    retriever = request.app.state.agent.retriever
    arts = []
    q_low = search.strip().lower()
    for n in range(1, 156):
        a = retriever.articles_cache[n]
        if q_low and q_low not in a["full_text"].lower() and q_low != str(n) and q_low not in a["chapter_title"].lower():
            continue
        arts.append({
            "article_number": n,
            "section_number": a["section_number"],
            "section_title": a["section_title"],
            "chapter_number": a["chapter_number"],
            "chapter_title": a["chapter_title"],
            "full_text": a["full_text"],
            "amendments": a["amendments"],
            "commentaries": a["commentaries"],
        })
    return {"sections": retriever.sections, "chapters": retriever.chapters, "count": len(arts), "articles": arts}


@router.get("/articles/{article_number}")
async def get_article(article_number: int, request: Request) -> dict[str, Any]:
    retriever = request.app.state.agent.retriever
    art = retriever.articles_cache.get(article_number)
    if not art:
        raise HTTPException(status_code=404, detail=f"{article_number}-modda topilmadi (Konstitutsiya 1–155 moddalardan iborat).")
    return art
