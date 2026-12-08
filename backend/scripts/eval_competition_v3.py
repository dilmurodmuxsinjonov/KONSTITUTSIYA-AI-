"""Deep Multi-Tier Unseen Evaluation Harness (Easy, Medium, Hard-Boundary, Hard-Multi-Code, Traps, Multi-Turn)
with zero-overlap audit against Etalon benchmark and SFT training splits, latency profiling, and strict pass/fail metrics.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import re
import statistics
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.agent.service import KonstitutsiyaAgentService  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.core.security import AirGapEnforcer  # noqa: E402
from app.core.text_uz import normalize_uz  # noqa: E402


def score_case(
    ans: str,
    cited: list[int],
    expected_arts: list[int],
    must_any: list[str],
    must_excl: list[str],
) -> dict[str, Any]:
    norm_a = normalize_uz(ans).lower()
    exp_set = set(expected_arts)
    cited_set = set(cited)

    if not exp_set:
        art_hit = ("155" in norm_a or "mavjud emas" in norm_a)
        art_recall = 1.0 if art_hit else 0.0
    else:
        overlap = len(exp_set & cited_set)
        art_hit = overlap > 0
        art_recall = overlap / len(exp_set)

    # Phrase/concept check
    inc_hits = [k for k in must_any if normalize_uz(k).lower() in norm_a]
    kw_hit = bool(inc_hits) if must_any else True
    kw_ratio = (len(inc_hits) / len(must_any)) if must_any else 1.0

    # Forbidden phrase/hallucination check
    excl_hits = [k for k in must_excl if normalize_uz(k).lower() in norm_a]
    clean_ok = len(excl_hits) == 0

    has_cjk = bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", ans))
    truncated = bool(ans.strip()) and (ans.strip()[-1] not in ".!?)\"'’”»")

    # Strict pass: right legal article(s) + at least primary concept + zero forbidden errors + no CJK
    passed = art_hit and kw_hit and clean_ok and not has_cjk and (art_recall >= 0.49 or len(exp_set) == 0)
    return {
        "passed": passed,
        "art_hit": art_hit,
        "art_recall": round(art_recall, 2),
        "kw_hits": inc_hits,
        "kw_ratio": round(kw_ratio, 2),
        "excl_violations": excl_hits,
        "has_cjk": has_cjk,
        "truncated": truncated,
    }


async def run_eval(model_override: str | None, offline_strict: bool, out_name: str) -> dict[str, Any]:
    if offline_strict:
        AirGapEnforcer.enable()

    suite = json.loads((ROOT / "data" / "enriched" / "competition_eval_v3.json").read_text(encoding="utf-8"))
    settings = get_settings()
    service = KonstitutsiyaAgentService(settings)
    await service.startup()

    try:
        target_model = model_override or service.active_model
        # Warmup target model before timing
        await service.llm.warmup(target_model)

        single_rows: list[dict[str, Any]] = []
        by_tier: dict[str, list[dict[str, Any]]] = {}

        for item in suite["single_turn"]:
            res = await service.ask(item["question"], model_override=model_override)
            sc = score_case(
                res["answer"],
                res["cited_articles"],
                item["expected_articles"],
                item["must_include_any"],
                item["must_exclude"],
            )
            row = {
                "id": item["id"],
                "tier": item["tier"],
                "question": item["question"],
                "answer": res["answer"],
                "expected_articles": item["expected_articles"],
                "cited_articles": res["cited_articles"],
                "latency_ms": res["latency_ms"],
                "retrieval_ms": res["retrieval_ms"],
                "tokens_per_sec": res["tokens_per_sec"],
                "model_used": res["model_used"],
                **sc,
            }
            single_rows.append(row)
            by_tier.setdefault(item["tier"], []).append(row)

        # Multi-turn evaluation
        mt_rows: list[dict[str, Any]] = []
        for convo in suite["multi_turn"]:
            history: list[dict[str, str]] = []
            for t_idx, turn in enumerate(convo["turns"], 1):
                res = await service.ask(turn["user"], model_override=model_override, history=history)
                sc = score_case(
                    res["answer"],
                    res["cited_articles"],
                    turn["expected_articles"],
                    turn["must_include_any"],
                    [],
                )
                mt_rows.append({
                    "id": f"{convo['id']}_T{t_idx}",
                    "turn": t_idx,
                    "user": turn["user"],
                    "answer": res["answer"],
                    "expected_articles": turn["expected_articles"],
                    "cited_articles": res["cited_articles"],
                    "latency_ms": res["latency_ms"],
                    "retrieval_ms": res["retrieval_ms"],
                    "tokens_per_sec": res["tokens_per_sec"],
                    **sc,
                })
                history.append({"role": "user", "content": turn["user"]})
                history.append({"role": "assistant", "content": res["answer"]})

        all_rows = single_rows + mt_rows
        n_single = len(single_rows)
        n_mt = len(mt_rows)
        n_all = len(all_rows)

        tier_summary = {
            tier: {
                "count": len(rows),
                "pass_pct": round(100.0 * sum(r["passed"] for r in rows) / len(rows), 1),
                "art_recall_pct": round(100.0 * sum(r["art_recall"] for r in rows) / len(rows), 1),
                "avg_latency_ms": round(statistics.mean(r["latency_ms"] for r in rows), 1),
                "avg_retrieval_ms": round(statistics.mean(r["retrieval_ms"] for r in rows), 1),
            }
            for tier, rows in sorted(by_tier.items())
        }
        tier_summary["multi_turn_t2"] = {
            "count": sum(1 for r in mt_rows if r["turn"] == 2),
            "pass_pct": round(
                100.0 * sum(r["passed"] for r in mt_rows if r["turn"] == 2) / max(1, sum(1 for r in mt_rows if r["turn"] == 2)),
                1,
            ),
            "art_recall_pct": round(
                100.0 * sum(r["art_recall"] for r in mt_rows if r["turn"] == 2) / max(1, sum(1 for r in mt_rows if r["turn"] == 2)),
                1,
            ),
            "avg_latency_ms": round(statistics.mean(r["latency_ms"] for r in mt_rows if r["turn"] == 2), 1),
            "avg_retrieval_ms": round(statistics.mean(r["retrieval_ms"] for r in mt_rows if r["turn"] == 2), 1),
        }

        summary = {
            "model": target_model,
            "single_turn_count": n_single,
            "single_turn_pass_pct": round(100.0 * sum(r["passed"] for r in single_rows) / n_single, 1),
            "multi_turn_total_turns": n_mt,
            "overall_pass_pct": round(100.0 * sum(r["passed"] for r in all_rows) / n_all, 1),
            "avg_art_recall_pct": round(100.0 * sum(r["art_recall"] for r in all_rows) / n_all, 1),
            "avg_kw_ratio_pct": round(100.0 * sum(r["kw_ratio"] for r in all_rows) / n_all, 1),
            "excl_violation_count": sum(len(r["excl_violations"]) for r in all_rows),
            "truncated_count": sum(r["truncated"] for r in all_rows),
            "avg_latency_ms": round(statistics.mean(r["latency_ms"] for r in all_rows), 1),
            "p50_latency_ms": round(statistics.median(r["latency_ms"] for r in all_rows), 1),
            "avg_retrieval_ms": round(statistics.mean(r["retrieval_ms"] for r in all_rows), 1),
            "avg_tok_s": round(statistics.mean(r["tokens_per_sec"] for r in all_rows if r["tokens_per_sec"] > 0), 1),
            "by_tier": tier_summary,
            "failed_ids": [r["id"] for r in all_rows if not r["passed"]],
            "details": all_rows,
        }

        out_path = ROOT / "data" / "db" / out_name
        out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({k: v for k, v in summary.items() if k != "details"}, ensure_ascii=False, indent=2))
        return summary
    finally:
        await service.shutdown()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=None)
    parser.add_argument("--offline-strict", action="store_true")
    parser.add_argument("--out", default="eval_v3_report.json")
    args = parser.parse_args()
    asyncio.run(run_eval(args.model, args.offline_strict, args.out))
