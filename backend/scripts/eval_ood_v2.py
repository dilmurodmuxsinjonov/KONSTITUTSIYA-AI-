"""
Unseen OOD Generalization & Faithfulness Evaluation Harness:
Compares models directly on held-out `sft_v2_ood_test.jsonl` (zero train overlap)
via Ollama /api/chat with exact runtime think=False settings.
Checks: XML format validity, zero placeholder echoing, citation precision,
dangling-truncation avoidance, latency, and tokens/sec.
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

from app.agent.llm_client import OllamaClient  # noqa: E402
from app.agent.verifier import ConstitutionalVerifier  # noqa: E402
from app.core.text_uz import normalize_uz  # noqa: E402
from app.knowledge.retriever import RetrievalResult  # noqa: E402

OOD_PATH = ROOT / "data" / "training" / "sft_v2_ood_test.jsonl"
_MOD_NUM_RE = re.compile(r"\b(\d{1,3})\s*-\s*modda", flags=re.I)


def extract_expected_const_articles(completion_text: str) -> set[int]:
    javob = completion_text.split("<javob>")[-1].split("</javob>")[0]
    if "Huquqiy asos:" in javob:
        basis = javob.split("Huquqiy asos:")[-1]
    else:
        basis = javob
    # Only constitutional articles 1..155 before other codes or overall
    head = re.split(r"\b(?:kodeks|qonun|plenum|o['‘]rq)\w*", basis, maxsplit=1, flags=re.I)[0]
    nums = {int(x) for x in _MOD_NUM_RE.findall(basis) if 1 <= int(x) <= 155}
    if not nums:
        nums = {int(x) for x in _MOD_NUM_RE.findall(head) if 1 <= int(x) <= 155}
    return nums


async def eval_model_on_ood(model_name: str, samples: list[dict[str, Any]]) -> dict[str, Any]:
    client = OllamaClient()
    await client.warmup(model_name)
    results: list[dict[str, Any]] = []
    latencies: list[float] = []
    tok_rates: list[float] = []

    verifier = ConstitutionalVerifier(ROOT, {})

    for row in samples:
        sys_msg = row["prompt"][0]["content"]
        usr_msg = row["prompt"][1]["content"]
        expected_txt = row["completion"][0]["content"]
        exp_arts = extract_expected_const_articles(expected_txt)

        t0 = time.perf_counter()
        res = await client.chat(model_name, sys_msg, usr_msg, num_predict=460)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        raw = res["content"]

        has_xml = ("<tahlil>" in raw and "</tahlil>" in raw and "<javob>" in raw and "</javob>" in raw)
        tahlil, javob = verifier.parse_xml_blocks(raw)
        has_placeholder = any(tok in raw for tok in ("<raqam>", "<Kodeks>", "X-modda", "to'lmagan"))
        truncated = bool(javob) and (javob[-1] not in ".!?)\"'’”»")

        # Extract Constitution articles from model's Huquqiy asos or <javob>
        ans_norm = normalize_uz(javob)
        cited_nums = {int(x) for x in re.findall(r"\b(\d{1,3})\s*-\s*modda", ans_norm) if 1 <= int(x) <= 155}
        # Strip external code mentions first just like ConstitutionalVerifier
        ans_const = re.sub(
            r"(?:[a-z'ʻʼ‘’\-]+\s+kodeksi?(?:ning|ga|da|dan|ni)?|\bjk\b|\bjpk\b|\bmjtk\b|\bfk\b|o'rq-\d+|qonun\w*)[^.\n;]{0,80}?\b\d{1,3}[^\n.]*",
            " ",
            ans_norm,
            flags=re.I,
        )
        const_cited = {int(x) for x in re.findall(r"\b(\d{1,3})\s*-\s*modda", ans_const) if 1 <= int(x) <= 155}
        # Also allow grouped citations like "27-, 29-modda"
        for grp in re.findall(r"((?:\b\d{1,3}\s*[-–]?\s*,?\s*(?:va|hamda)?\s*)+)modda", ans_const, flags=re.I):
            for x in re.findall(r"\b(\d{1,3})\b", grp):
                if 1 <= int(x) <= 155:
                    const_cited.add(int(x))
        if not const_cited:
            const_cited = cited_nums

        art_hit = bool(exp_arts & const_cited) if exp_arts else True
        full_hit = exp_arts.issubset(const_cited) if exp_arts else True

        latencies.append(elapsed_ms)
        if res["tokens_per_sec"] > 0:
            tok_rates.append(res["tokens_per_sec"])

        results.append({
            "id": row["id"],
            "category": row["category"],
            "expected_arts": sorted(exp_arts),
            "predicted_arts": sorted(const_cited),
            "art_any_hit": art_hit,
            "art_full_hit": full_hit,
            "has_xml": has_xml,
            "has_placeholder": has_placeholder,
            "truncated": truncated,
            "latency_ms": elapsed_ms,
            "tok_s": res["tokens_per_sec"],
        })

    await client.close()
    # Unload tested model cleanly so next model gets full GPU VRAM without contention
    import subprocess
    subprocess.run(["ollama", "stop", model_name], capture_output=True, check=False)
    n = len(results)
    return {
        "model": model_name,
        "samples": n,
        "any_citation_hit_pct": round(100 * sum(r["art_any_hit"] for r in results) / n, 1),
        "full_citation_match_pct": round(100 * sum(r["art_full_hit"] for r in results) / n, 1),
        "xml_valid_pct": round(100 * sum(r["has_xml"] for r in results) / n, 1),
        "placeholder_count": sum(r["has_placeholder"] for r in results),
        "truncated_count": sum(r["truncated"] for r in results),
        "avg_latency_ms": round(statistics.mean(latencies), 1),
        "avg_tok_s": round(statistics.mean(tok_rates), 1) if tok_rates else 0.0,
        "details": results,
    }


async def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=["konstitutsiya-uz-ft:2b", "qwen3.5:2b", "konstitutsiya-uz-ft:4b"])
    parser.add_argument("--limit", type=int, default=35)
    args = parser.parse_args()

    all_ood = [json.loads(l) for l in open(OOD_PATH, encoding="utf-8")]
    # Prioritize logical, compound, trap, and multi-code OOD rows evenly
    priority = [r for r in all_ood if not r["category"].startswith(("konstitutsiya_modda", "tuzilish"))]
    others = [r for r in all_ood if r["category"].startswith(("konstitutsiya_modda", "tuzilish"))]
    samples = (priority + others)[: args.limit]

    reports = []
    for m in args.models:
        rep = await eval_model_on_ood(m, samples)
        summary = {k: v for k, v in rep.items() if k != "details"}
        print(json.dumps(summary, ensure_ascii=False))
        reports.append(rep)

    out_path = ROOT / "data" / "db" / "ood_eval_comparison.json"
    out_path.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved OOD comparison to {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
