"""FastAPI application entrypoint with lifespan model warmup, Air-Gap option, and offline SPA static serve."""

from __future__ import annotations

from contextlib import asynccontextmanager
import pathlib

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.agent.service import KonstitutsiyaAgentService
from app.api.routes_agent import router as agent_router
from app.api.routes_openai_compat import router as openai_router
from app.api.routes_system import router as system_router
from app.config import get_settings
from app.core.security import AirGapEnforcer


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if settings.competition_mode:
        AirGapEnforcer.enable()
    service = KonstitutsiyaAgentService(settings)
    await service.startup()
    app.state.agent = service
    try:
        yield
    finally:
        await service.shutdown()


app = FastAPI(
    title="Konstitutsiya AI Challenge — Lokal Agent",
    version="2026.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(agent_router)
app.include_router(openai_router)
app.include_router(system_router)

FRONTEND_DIST = get_settings().root_dir / "frontend" / "dist"
if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")


FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="14" fill="#047857"/>'
    '<path d="M20 18h24v6H20zm0 11h24v6H20zm0 11h16v6H20z" fill="#ECFDF5"/>'
    '</svg>'
)


@app.get("/favicon.ico", include_in_schema=False)
async def serve_favicon():
    return Response(content=FAVICON_SVG, media_type="image/svg+xml")


@app.get("/")
async def serve_spa_root():
    index_file = FRONTEND_DIST / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"message": "Konstitutsiya AI Agent API ishlayapti. Frontend build qilinmagan.", "docs": "/docs"}
