"""CLI Benchmark comparing active models across all 9 domains & 40 etalon questions in strict offline mode."""

from __future__ import annotations

import asyncio
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.agent.service import KonstitutsiyaAgentService  # noqa: E402
from app.benchmark.runner import run_team_benchmark  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.core.security import AirGapEnforcer  # noqa: E402


async def run(model_name: str | None, limit: int, offline_strict: bool) -> None:
    if offline_strict:
        AirGapEnforcer.enable()
    settings = get_settings()
    service = KonstitutsiyaAgentService(settings)
    await service.startup()
    try:
        report = await run_team_benchmark(service, limit=limit, model_override=model_name)
        print(f"\n=== BENCHMARK REPORT ({report['model_used']}) ===")
        print(f"Accuracy:      {report['accuracy_pct']}% ({report['correct_count']}/{report['total_questions']})")
        print(f"Citation Hit:  {report['citation_hit_pct']}%")
        print(f"Avg Score:     {report['avg_total_score_out_of_12']} / 12.0")
        print(f"Avg Latency:   {report['avg_latency_ms']} ms")
        print("\nBy Category:")
        for cat, st in report["by_category"].items():
            print(f"  {cat:30s} | acc={st['accuracy_pct']:5.1f}% | score={st['avg_score']:5.2f} | {st['avg_latency_ms']} ms")

        out_path = ROOT / "data" / "db" / f"benchmark_report_{report['model_used'].replace(':', '_')}.json"
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nFull report saved to: {out_path}")
    finally:
        await service.shutdown()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=None)
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--offline-strict", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.model, args.limit, args.offline_strict))
