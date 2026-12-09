"""Adaptive hardware profiler and application configuration."""

from __future__ import annotations

import os
import pathlib
import subprocess
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    root_dir: pathlib.Path = pathlib.Path(__file__).resolve().parents[2]
    ollama_base_url: str = "http://127.0.0.1:11434"
    preferred_model: str = "auto"  # 'auto' | 'konstitutsiya-uz-ft:2b-q6' | 'konstitutsiya-uz-ft:2b' | 'konstitutsiya-uz-ft:4b' | 'konstitutsiya-uz:8b' | 'konstitutsiya-uz:4b'
    embedding_device: str = "cpu"  # Keep 100% of GPU VRAM free for the LLM
    competition_mode: bool = False
    constitution_only: bool = True
    max_context_articles: int = 5
    enable_dual_router: bool = True  # Prefers gemma3:12b when available (falls back to 2b-q6 + qwen3:8b)


def detect_gpu_vram_mb() -> int:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        ).strip()
        if out:
            return int(out.splitlines()[0].strip())
    except Exception:
        pass
    return 0


def detect_hardware_profile() -> dict[str, str | int]:
    vram_mb = detect_gpu_vram_mb()
    cpu_count = os.cpu_count() or 4
    if vram_mb >= 5500:
        tier = "gpu_high"
        recommended_fallback = "konstitutsiya-uz:8b"
    elif vram_mb >= 3000:
        tier = "gpu_medium"
        recommended_fallback = "konstitutsiya-uz-ft:2b-q6"
    else:
        tier = "cpu_only"
        recommended_fallback = "konstitutsiya-uz-ft:2b-q6"
    return {
        "tier": tier,
        "vram_mb": vram_mb,
        "cpu_cores": cpu_count,
        "recommended_fallback": recommended_fallback,
    }


@lru_cache
def get_settings() -> Settings:
    return Settings()
