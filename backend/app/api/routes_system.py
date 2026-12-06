"""System diagnostics, offline Air-Gap lock, and benchmark endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from app.api.schemas import BenchmarkRunRequest
from app.benchmark.runner import run_team_benchmark
from app.core.security import AirGapEnforcer, compute_integrity_seal

router = APIRouter(prefix="/api/v1", tags=["System"])


@router.get("/status")
async def get_status(request: Request) -> dict[str, Any]:
    agent = request.app.state.agent
    available_models = await agent.llm.list_models()
    return {
        "status": "ready",
        "active_model": agent.active_model,
        "available_models": available_models,
        "hardware": agent.hw_profile,
        "offline_locked": AirGapEnforcer.is_enabled(),
        "integrity_seal": agent.integrity_seal,
        "corpus": {
            "edition": "2026-07-25 (O'RQ-837 + O'RQ-1158)",
            "sections": len(agent.retriever.sections),
            "chapters": len(agent.retriever.chapters),
            "articles": 155,
            "indexed_search_units": len(agent.retriever.unit_ids),
        },
    }


@router.post("/freeze")
async def lock_offline_mode(request: Request) -> dict[str, Any]:
    AirGapEnforcer.enable()
    agent = request.app.state.agent
    agent.integrity_seal = compute_integrity_seal(agent.settings.root_dir, agent.active_model)
    return {
        "offline_locked": True,
        "integrity_seal": agent.integrity_seal,
        "message": "Tashqi tarmoq ulanishlari bloklandi va musobaqa yaxlitlik muhri faollashtirildi.",
    }


@router.post("/benchmark/run")
async def execute_benchmark(req: BenchmarkRunRequest, request: Request) -> dict[str, Any]:
    agent = request.app.state.agent
    return await run_team_benchmark(
        agent,
        limit=req.limit,
        model_override=req.model,
        time_limit_sec=req.time_limit_sec,
    )
