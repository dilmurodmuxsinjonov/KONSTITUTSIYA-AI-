"""Competition Benchmark Runner scoring answers according to Rules Sections 6 & 7."""

from __future__ import annotations

import json
import pathlib
from typing import Any

import numpy as np

from app.agent.service import KonstitutsiyaAgentService
from app.core.text_uz import normalize_uz


async def run_team_benchmark(
    agent: KonstitutsiyaAgentService,
    limit: int = 40,
    model_override: str | None = None,
    time_limit_sec: float = 30.0,
) -> dict[str, Any]:
    bench_path = agent.settings.root_dir / "data" / "enriched" / "etalon_benchmark_40.json"
    items = json.loads(bench_path.read_text(encoding="utf-8"))[:limit]

    embedder = agent.retriever.embedder
    results: list[dict[str, Any]] = []
    by_category: dict[str, dict[str, Any]] = {}

    for item in items:
        res = await agent.ask(item["question"], model_override=model_override)
        ans_norm = normalize_uz(res["answer"]).lower()
        ref_norm = normalize_uz(item["reference_answer"]).lower()

        # 1. Semantic similarity with reference answer (0..3.0) + Key concept recall (0..2.0) => correctness 0..5.0
        vecs = np.asarray(embedder.encode([ans_norm, ref_norm], normalize_embeddings=True, show_progress_bar=False))
        sim = float(vecs[0] @ vecs[1])
        sim_score = min(3.0, max(0.0, (sim - 0.25) / 0.45 * 3.0))

        concepts = [normalize_uz(c).lower() for c in item["key_concepts"]]
        concept_hits = sum(1 for c in concepts if c in ans_norm) if concepts else 1
        concept_ratio = concept_hits / len(concepts) if concepts else 1.0
        concept_score = round(2.0 * concept_ratio, 2)
        score_correctness = round(min(5.0, sim_score + concept_score), 2)

        # 2. Article citation accuracy (0..3.0)
        req_arts = set(item["required_articles"])
        cited_arts = set(res["cited_articles"])
        if not req_arts:
            # Anti-hallucination refusal question (e.g., 165-modda does not exist)
            citation_score = 3.0 if ("mavjud emas" in ans_norm or "155" in ans_norm) else 0.0
        elif cited_arts:
            tp = len(req_arts & cited_arts)
            prec = tp / len(cited_arts)
            rec = tp / len(req_arts)
            f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
            # Do not over-penalize when all required articles are cited alongside related supporting articles
            if req_arts.issubset(cited_arts):
                citation_score = round(max(2.2, 3.0 * f1), 2)
            else:
                citation_score = round(3.0 * f1, 2)
        else:
            citation_score = 0.0

        # 3. Completeness & clarity (0..2.0)
        word_cnt = len(ans_norm.split())
        score_completeness = 2.0 if 12 <= word_cnt <= 180 else (1.5 if word_cnt > 5 else 0.5)

        is_correct = score_correctness >= 3.0 and (citation_score >= 1.5 or not req_arts)
        # Strict Rule Section 7: Wrong answer gets 0 speed bonus
        if is_correct:
            ratio = max(0.0, 1.0 - (res["latency_ms"] / (time_limit_sec * 1000.0)))
            speed_bonus = round(2.0 * ratio, 2)
        else:
            speed_bonus = 0.0

        total_score = round(score_correctness + citation_score + score_completeness + speed_bonus, 2)

        row = {
            "id": item["id"],
            "category": item["category"],
            "difficulty": item["difficulty"],
            "question": item["question"],
            "answer": res["answer"],
            "reference_answer": item["reference_answer"],
            "required_articles": item["required_articles"],
            "cited_articles": res["cited_articles"],
            "is_correct": is_correct,
            "score_correctness": score_correctness,
            "score_citation": citation_score,
            "score_completeness": score_completeness,
            "speed_bonus": speed_bonus,
            "total_score": total_score,
            "latency_ms": res["latency_ms"],
        }
        results.append(row)

        cat = by_category.setdefault(item["category"], {"count": 0, "correct": 0, "score_sum": 0.0, "latency_sum": 0})
        cat["count"] += 1
        cat["correct"] += int(is_correct)
        cat["score_sum"] += total_score
        cat["latency_sum"] += res["latency_ms"]

    n = len(results) or 1
    cat_summary = {
        k: {
            "count": v["count"],
            "accuracy_pct": round(100.0 * v["correct"] / v["count"], 1),
            "avg_score": round(v["score_sum"] / v["count"], 2),
            "avg_latency_ms": round(v["latency_sum"] / v["count"]),
        }
        for k, v in sorted(by_category.items())
    }

    return {
        "model_used": model_override or agent.active_model,
        "total_questions": len(results),
        "correct_count": sum(1 for r in results if r["is_correct"]),
        "accuracy_pct": round(100.0 * sum(1 for r in results if r["is_correct"]) / n, 1),
        "citation_hit_pct": round(
            100.0 * sum(1 for r in results if r["score_citation"] >= 1.5) / n, 1
        ),
        "avg_total_score_out_of_12": round(sum(r["total_score"] for r in results) / n, 2),
        "avg_latency_ms": round(sum(r["latency_ms"] for r in results) / n),
        "by_category": cat_summary,
        "details": results,
    }
