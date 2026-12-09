"""Builds isolated Constitution-Only SQLite + FTS5 + BGE-M3 DB at data/db/constitution_only_2026.db."""

from __future__ import annotations

import json
import os
import pathlib
import re
import sqlite3
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import numpy as np
from sentence_transformers import SentenceTransformer

ROOT = pathlib.Path(r"d:\model10101")
sys.path.insert(0, str(ROOT / "backend"))

from app.core.text_uz import normalize_uz, stem_text_uz
from app.knowledge.indexer import _extract_chapeau, _split_long_clause
from app.knowledge.schema import init_db

V5_DIR = ROOT / "v5_constitution_only"
CANONICAL_PATH = V5_DIR / "data" / "canonical.jsonl"
MANIFEST_PATH = V5_DIR / "data" / "manifest.json"
SRC_JSON = ROOT / "data" / "processed" / "konstitutsiya_2026.json"
OUT_DB = ROOT / "data" / "db" / "constitution_only_2026.db"


def main() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    raw_src = json.loads(SRC_JSON.read_text(encoding="utf-8"))
    records = [json.loads(line) for line in CANONICAL_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]

    if OUT_DB.exists():
        OUT_DB.unlink()
    OUT_DB.parent.mkdir(parents=True, exist_ok=True)

    embedder = SentenceTransformer(str(ROOT / "models" / "bge-m3"), device="cpu", local_files_only=True)

    conn = sqlite3.connect(str(OUT_DB))
    init_db(conn)

    for k, v in manifest.items():
        conn.execute(
            "INSERT OR REPLACE INTO kb_manifest(key, value) VALUES (?, ?)",
            (str(k), json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict, bool)) else str(v)),
        )
    conn.execute("INSERT OR REPLACE INTO kb_manifest(key, value) VALUES ('constitution_only', 'true')")

    for sec in raw_src.get("sections", []):
        conn.execute(
            """INSERT INTO sections(section_number, roman_title, title, full_header, chapter_count, start_article, end_article, article_count)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                sec["section_number"],
                sec.get("roman_title", ""),
                sec.get("title", ""),
                sec.get("full_header", ""),
                sec.get("chapter_count", 0),
                sec.get("start_article", 0),
                sec.get("end_article", 0),
                sec.get("article_count", 0),
            ),
        )

    for ch in raw_src.get("chapters", []):
        conn.execute(
            """INSERT INTO chapters(chapter_number, section_number, roman_title, title, full_header, start_article, end_article, article_count)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                ch["chapter_number"],
                ch["section_number"],
                ch.get("roman_title", ""),
                ch.get("title", ""),
                ch.get("full_header", ""),
                ch.get("start_article", 0),
                ch.get("end_article", 0),
                ch.get("article_count", 0),
            ),
        )

    units: list[dict[str, object]] = []
    for rec in records:
        art_num = int(rec["article_number"])
        sec_num = int(rec.get("section_number") or 0)
        ch_num = int(rec.get("chapter_number") or 0)
        sec_title = str(rec.get("section_title") or "Muqaddima")
        ch_title = str(rec.get("chapter_title") or "Muqaddima")
        full_text = str(rec["official_text"])
        amend_json = json.dumps(rec.get("amendments") or [], ensure_ascii=False)

        if art_num >= 1:
            conn.execute(
                """INSERT INTO articles(article_number, section_number, chapter_number, section_title, chapter_title, full_text, amendments_json, commentaries_json, cross_refs_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, '[]', '[]')""",
                (art_num, sec_num, ch_num, sec_title, ch_title, full_text, amend_json),
            )

        if rec["record_type"] == "preamble":
            header = "Muqaddima (Oʻzbekiston Respublikasi Konstitutsiyasi)"
            ctx = f"{header}\n{full_text}"
            units.append({
                "unit_type": "preamble",
                "article_number": 0,
                "source_title": "Oʻzbekiston Respublikasi Konstitutsiyasi (2026)",
                "display_header": header,
                "raw_text": full_text,
                "contextual_text": ctx,
            })
            continue

        parts = rec.get("parts") or [full_text]
        for p_idx, part_txt in enumerate(parts, start=1):
            part_txt = str(part_txt).strip()
            if not part_txt:
                continue
            header = f"{art_num}-modda ({p_idx}-qism) — {ch_title}"
            for chunk in _split_long_clause(part_txt):
                ctx = f"Oʻzbekiston Respublikasi Konstitutsiyasi | {sec_title} | {ch_title} | {art_num}-modda ({p_idx}-qism): {chunk}"
                units.append({
                    "unit_type": "part",
                    "article_number": art_num,
                    "source_title": "Oʻzbekiston Respublikasi Konstitutsiyasi (2026)",
                    "display_header": header,
                    "raw_text": chunk,
                    "contextual_text": ctx,
                })
            # Also index numbered bands (e.g., 24), 24¹)) separately with parent chapeau
            chapeau = _extract_chapeau(part_txt)
            for bm in re.finditer(r"(?m)^\s*(\d+(?:¹|²|³)?\))\s+(.+?)(?=\n\s*\d+(?:¹|²|³)?\)|\Z)", part_txt, flags=re.S):
                band_lbl, band_body = bm.group(1), re.sub(r"\s+", " ", bm.group(2)).strip()
                if len(band_body) < 12:
                    continue
                b_raw = f"{chapeau} {band_lbl} {band_body}".strip()
                b_hdr = f"{art_num}-modda {band_lbl} band — {ch_title}"
                b_ctx = f"Oʻzbekiston Respublikasi Konstitutsiyasi | {art_num}-modda {band_lbl}: {b_raw}"
                units.append({
                    "unit_type": "band",
                    "article_number": art_num,
                    "source_title": "Oʻzbekiston Respublikasi Konstitutsiyasi (2026)",
                    "display_header": b_hdr,
                    "raw_text": b_raw,
                    "contextual_text": b_ctx,
                })

    texts = [str(u["contextual_text"]) for u in units]
    embs = embedder.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
    embs = np.asarray(embs, dtype=np.float32)

    for u, emb in zip(units, embs):
        norm = normalize_uz(str(u["contextual_text"])).lower()
        stem = stem_text_uz(norm)
        cur = conn.execute(
            """INSERT INTO search_units(unit_type, article_number, source_title, display_header, raw_text, contextual_text, normalized_text, stemmed_text, embedding)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                u["unit_type"],
                u["article_number"],
                u["source_title"],
                u["display_header"],
                u["raw_text"],
                u["contextual_text"],
                norm,
                stem,
                emb.tobytes(),
            ),
        )
        uid = cur.lastrowid
        conn.execute(
            "INSERT INTO search_units_fts(unit_id, article_number, normalized_text, stemmed_text) VALUES (?, ?, ?, ?)",
            (uid, u["article_number"], norm, stem),
        )

    conn.commit()
    conn.close()
    print(f"B2 OK: {OUT_DB} | units={len(units)} | articles=155 + preamble")


if __name__ == "__main__":
    main()
