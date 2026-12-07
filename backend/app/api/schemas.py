"""Pydantic v2 API schemas."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    model: str | None = None
    history: list[ChatHistoryItem] = Field(default_factory=list, max_length=20)


class PredictRequest(BaseModel):
    question: str | None = None
    prompt: str | None = None
    query: str | None = None
    text: str | None = None
    input: str | None = None
    model: str | None = None


class CitationDetail(BaseModel):
    article_number: int
    section_title: str
    chapter_title: str
    official_text: str
    amendment_note: str = ""


class AskResponse(BaseModel):
    answer: str
    reasoning_summary: str
    cited_articles: list[int]
    citations_detail: list[CitationDetail]
    question_type: str
    retrieval_ms: float
    latency_ms: int
    tokens_per_sec: float
    model_used: str
    offline_locked: bool
    integrity_seal: str


class BatchAskRequest(BaseModel):
    questions: list[str] = Field(..., min_length=1, max_length=200)
    model: str | None = None


class OpenAIMessage(BaseModel):
    role: str
    content: str


class OpenAIChatRequest(BaseModel):
    model: str = "konstitutsiya-uz"
    messages: list[OpenAIMessage]
    stream: bool = False
    temperature: float | None = None


class BenchmarkRunRequest(BaseModel):
    limit: int = Field(default=40, ge=1, le=108)
    model: str | None = None
    time_limit_sec: float = 30.0
