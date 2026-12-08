"""Deep CPU RAG retrieval audit across all 60 single-turn + 8 multi-turn T2 V3 evaluation prompts."""

from __future__ import annotations

import json
import math
import pathlib
import statistics
import sys
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.agent.service import KonstitutsiyaAgentService  # noqa: E402
from app.knowledge.retriever import ConstitutionalRetriever  # noqa: E402


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[lo], 2)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 2)


def _load_cases() -> list[dict[str, Any]]:
    raw = json.loads((ROOT / "data" / "enriched" / "competition_eval_v3.json").read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = []
    for item in raw["single_turn"]:
        cases.append({
            "id": item["id"],
            "tier": item["tier"],
            "query": item["question"],
            "raw_question": item["question"],
            "expected_articles": [int(x) for x in item.get("expected_articles", [])],
        })
    for mt in raw["multi_turn"]:
        t1 = mt["turns"][0]["user"]
        t2 = mt["turns"][1]["user"]
        rq = KonstitutsiyaAgentService._build_retrieval_query(t2, [{"role": "user", "content": t1}])
        cases.append({
            "id": f"{mt['id']}_T2",
            "tier": "multi_turn_t2",
            "query": rq,
            "raw_question": t2,
            "expected_articles": [int(x) for x in mt["turns"][1].get("expected_articles", [])],
        })
    return cases


def main() -> None:
    retriever = ConstitutionalRetriever(ROOT)
    cases = _load_cases()

    # Pass 1: warmup pass across all queries so OS SQLite cache and ONNX allocator settle
    for case in cases:
        retriever.retrieve(case["query"], top_k=4)

    # Pass 2: measured warm pass
    details: list[dict[str, Any]] = []
    by_tier: dict[str, list[dict[str, Any]]] = {}
    for case in cases:
        res = retriever.retrieve(case["query"], top_k=4)
        retrieved = [a.article_number for a in res.articles[:4]]
        exp = set(case["expected_articles"])
        ret_set = set(retrieved)
        if exp:
            any_hit = bool(exp & ret_set)
            full_recall = exp.issubset(ret_set)
            recall = len(exp & ret_set) / len(exp)
            missing = sorted(exp - ret_set)
        else:
            any_hit = True
            full_recall = True
            recall = None
            missing = []

        rec = {
            "id": case["id"],
            "tier": case["tier"],
            "expected_articles": sorted(exp),
            "retrieved_articles_top4": retrieved,
            "any_hit": any_hit,
            "full_recall": full_recall,
            "recall": round(recall, 4) if recall is not None else None,
            "missing_articles": missing,
            "latency_ms": round(res.latency_ms, 2),
            "question_type": res.question_type,
        }
        details.append(rec)
        by_tier.setdefault(case["tier"], []).append(rec)

    scored = [d for d in details if d["recall"] is not None]
    all_lats = sorted(d["latency_ms"] for d in details)

    tier_summary: dict[str, Any] = {}
    for tier, rows in by_tier.items():
        t_scored = [r for r in rows if r["recall"] is not None]
        t_lats = sorted(r["latency_ms"] for r in rows)
        tier_summary[tier] = {
            "total_queries": len(rows),
            "scored_queries": len(t_scored),
            "hit_at_4_pct": round(100.0 * sum(r["any_hit"] for r in t_scored) / len(t_scored), 1) if t_scored else None,
            "full_recall_pct": round(100.0 * sum(r["full_recall"] for r in t_scored) / len(t_scored), 1) if t_scored else None,
            "avg_recall_pct": round(100.0 * statistics.mean(r["recall"] for r in t_scored), 1) if t_scored else None,
            "p50_ms": _percentile(t_lats, 50),
            "p95_ms": _percentile(t_lats, 95),
            "max_ms": round(max(t_lats), 2),
        }

    missed_partial_or_full = [d for d in scored if not d["full_recall"]]
    missed_total = [d for d in scored if not d["any_hit"]]

    report = {
        "total_queries": len(details),
        "scored_queries": len(scored),
        "empty_expected_ids": [d["id"] for d in details if d["recall"] is None],
        "hit_at_4_pct": round(100.0 * sum(d["any_hit"] for d in scored) / len(scored), 1),
        "full_recall_pct": round(100.0 * sum(d["full_recall"] for d in scored) / len(scored), 1),
        "avg_recall_pct": round(100.0 * statistics.mean(d["recall"] for d in scored), 1),
        "latency_warm_ms": {
            "mean": round(statistics.mean(all_lats), 2),
            "p50": _percentile(all_lats, 50),
            "p95": _percentile(all_lats, 95),
            "max": round(max(all_lats), 2),
        },
        "by_tier": tier_summary,
        "missed_full_recall_ids": [d["id"] for d in missed_partial_or_full],
        "missed_total_ids": [d["id"] for d in missed_total],
        "missed_details": missed_partial_or_full,
        "details": details,
    }

    out_path = ROOT / "data" / "db" / "retrieval_audit_v3.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    summary_print = {k: v for k, v in report.items() if k not in {"details", "missed_details"}}
    print(json.dumps(summary_print, ensure_ascii=False, indent=2))
    print("\nMISSED DETAILS:")
    for m in missed_partial_or_full:
        print(f"  {m['id']} ({m['tier']}): exp={m['expected_articles']} got={m['retrieved_articles_top4']} missing={m['missing_articles']}")


if __name__ == "__main__":
    main()
