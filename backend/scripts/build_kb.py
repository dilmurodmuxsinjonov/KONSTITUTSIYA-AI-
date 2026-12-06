"""Builds data/db/konstitutsiya_2026.db SQLite + FTS5 + BGE-M3 vector index."""

from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(r"d:\model10101")
sys.path.insert(0, str(ROOT / "backend"))

from app.knowledge.indexer import build_database  # noqa: E402


def main() -> None:
    import torch
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Building DB using device={dev}...")
    stats = build_database(ROOT, device=dev)
    print("Database built successfully:", json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
