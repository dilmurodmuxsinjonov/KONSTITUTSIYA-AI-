"""Builds data/db/konstitutsiya_2026.db from processed Constitution JSON, enriched matrices, and 25 laws."""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import sqlite3
from typing import Any

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import numpy as np
from sentence_transformers import SentenceTransformer

from app.core.text_uz import normalize_uz, stem_text_uz
from app.knowledge.schema import init_db


def _extract_chapeau(full_body: str, max_len: int = 180) -> str:
    """Extract concise opening chapeau sentence from a long clause for sub-chunk context."""
    first_dot = full_body.find(". ", 30, max_len)
    if first_dot > 0:
        return full_body[: first_dot + 1].strip()
    if len(full_body) <= max_len:
        return full_body.strip()
    return full_body[:max_len].rsplit(" ", 1)[0].strip()


def _split_long_clause(text: str, max_len: int = 920, overlap: int = 120) -> list[str]:
    """Split long statute clauses on sentence/word boundaries without dropping trailing paragraphs."""
    if len(text) <= 1050:
        return [text]
    chunks: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(n, start + max_len)
        if end < n:
            cut = max(text.rfind(". ", start + 400, end), text.rfind("; ", start + 400, end))
            if cut > start + 400:
                end = cut + 1
            else:
                ws = text.rfind(" ", start + 400, end)
                if ws > start + 400:
                    end = ws
        piece = text[start:end].strip()
        if piece and len(piece) >= 40:
            chunks.append(piece)
        if end >= n:
            break
        start = max(end - overlap, start + 300)
    return chunks or [text[:max_len]]


def build_database(root_dir: pathlib.Path, device: str = "cpu") -> dict[str, Any]:
    const_path = root_dir / "data" / "processed" / "konstitutsiya_2026.json"
    facts_path = root_dir / "data" / "enriched" / "constitutional_facts_matrix.json"
    concepts_path = root_dir / "data" / "enriched" / "situational_concepts_uz.json"
    manifest_path = root_dir / "data" / "legal_library" / "manifest.json"
    model_dir = root_dir / "models" / "bge-m3"
    db_path = root_dir / "data" / "db" / "konstitutsiya_2026.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)

    if db_path.exists():
        db_path.unlink()

    const_data = json.loads(const_path.read_text(encoding="utf-8"))
    facts_data = json.loads(facts_path.read_text(encoding="utf-8"))
    concepts_data = json.loads(concepts_path.read_text(encoding="utf-8"))
    law_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    embedder = SentenceTransformer(str(model_dir), device=device, local_files_only=True)

    conn = sqlite3.connect(str(db_path))
    init_db(conn)

    # 1. Insert Sections, Chapters, Articles
    for sec in const_data["sections"]:
        conn.execute(
            """INSERT INTO sections VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                sec["section_number"], sec["roman_title"], sec["title"], sec["full_header"],
                sec["chapter_count"], sec["start_article"], sec["end_article"], sec["article_count"],
            ),
        )

    for ch in const_data["chapters"]:
        conn.execute(
            """INSERT INTO chapters VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                ch["chapter_number"], ch["section_number"], ch["roman_title"], ch["title"],
                ch["full_header"], ch["start_article"], ch["end_article"], ch["article_count"],
            ),
        )

    # Article 0 = Preamble
    conn.execute(
        """INSERT INTO articles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (0, 0, None, "MUQADDIMA", "Muqaddima", const_data["preamble"], "[]", "[]", "[]"),
    )

    for art in const_data["articles"]:
        conn.execute(
            """INSERT INTO articles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                art["article_number"],
                art["section_number"],
                art["chapter_number"],
                art["section_title"],
                art["chapter_title"],
                art["full_text"],
                json.dumps(art["amendments"], ensure_ascii=False),
                json.dumps(art["lexuz_commentaries"], ensure_ascii=False),
                json.dumps(art["cross_ref_articles"], ensure_ascii=False),
            ),
        )

    # 2. Collect all search units
    units: list[dict[str, Any]] = []

    units.append({
        "unit_type": "part",
        "article_number": 0,
        "source_title": "O'zbekiston Respublikasi Konstitutsiyasi — Muqaddima",
        "display_header": "[Muqaddima]",
        "raw_text": const_data["preamble"],
        "contextual_text": f"[O'zbekiston Respublikasi Konstitutsiyasi | Muqaddima] {const_data['preamble']}",
    })

    for art in const_data["articles"]:
        n = art["article_number"]
        for p in art["parts"]:
            pnum = p["part_number"]
            if p["bands"]:
                # Index header + every band with Parent-Header Injection
                for b in p["bands"]:
                    units.append({
                        "unit_type": "band",
                        "article_number": n,
                        "source_title": f"{n}-modda, {pnum}-qism, {b['band']}-band",
                        "display_header": f"[{art['section_title']} | {art['chapter_title']} | {n}-modda, {pnum}-qism, {b['band']}-band]",
                        "raw_text": b["text"],
                        "contextual_text": b["contextual_text"],
                    })
            else:
                units.append({
                    "unit_type": "part",
                    "article_number": n,
                    "source_title": f"{n}-modda, {pnum}-qism",
                    "display_header": f"[{art['section_title']} | {art['chapter_title']} | {n}-modda, {pnum}-qism]",
                    "raw_text": p["combined_text"],
                    "contextual_text": p["contextual_text"],
                })

        for cm in art["lexuz_commentaries"]:
            units.append({
                "unit_type": "commentary",
                "article_number": n,
                "source_title": f"{n}-modda LexUZ sharhi",
                "display_header": f"[{n}-modda | Rasmiy LexUZ sharhi]",
                "raw_text": cm["text"],
                "contextual_text": f"[{n}-modda ({art['chapter_title']}) | Rasmiy LexUZ sharhi] {cm['text']}",
            })

    # Enriched numerical facts & situational concepts
    for f_item in facts_data["numerical_and_age_facts"]:
        primary_art = f_item["articles"][0]
        kw_str = ", ".join(f_item["keywords"])
        units.append({
            "unit_type": "fact",
            "article_number": primary_art,
            "source_title": f"Konstitutsiyaviy fakt ({', '.join(str(a) for a in f_item['articles'])}-moddalar)",
            "display_header": f"[Aniq Faktlar Matritsasi | {', '.join(f'{a}-modda' for a in f_item['articles'])}]",
            "raw_text": f_item["fact"],
            "contextual_text": f"[Aniq raqam/muddat | {kw_str}] {f_item['fact']}",
        })

    for c_item in concepts_data:
        trig_str = ", ".join(c_item["triggers"])
        for art_n in c_item["articles"]:
            units.append({
                "unit_type": "concept",
                "article_number": art_n,
                "source_title": c_item["concept"],
                "display_header": f"[Vaziyatli Xarita | {art_n}-modda]",
                "raw_text": f"{c_item['concept']}: {trig_str}",
                "contextual_text": f"[{art_n}-modda | {c_item['concept']}] Kalit vaziyatlar: {trig_str}",
            })

    # Index ALL active laws & major Codes lossless (excluding only 1992 archive)
    major_codes = {
        "jinoyat_protsessual_kodeksi", "fuqarolik_kodeksi_1_qism", "fuqarolik_kodeksi_2_qism",
        "jinoyat_kodeksi", "mamuriy_javobgarlik_kodeksi", "mehnat_kodeksi_2022", "oila_kodeksi",
        "saylov_kodeksi", "soliq_kodeksi", "fuqarolik_protsessual_kodeksi", "iqtisodiy_protsessual_kodeksi",
        "mamuriy_sud_ishlari_kodeksi", "jinoyat_ijroiya_kodeksi", "uy_joy_kodeksi", "yer_kodeksi",
        "shaharsozlik_kodeksi", "budjet_kodeksi", "bojxona_kodeksi",
    }

    for law_meta in law_manifest["laws"]:
        slug = law_meta["slug"]
        if "1992" in slug:
            continue
        is_code = slug in major_codes
        law_obj = json.loads((root_dir / law_meta["file"]).read_text(encoding="utf-8"))
        for cl in law_obj.get("clauses", []):
            full_body = re.sub(r"\s+", " ", " ".join(cl.get("paragraphs", []))).strip()
            if len(full_body) < 45:
                continue
            u_type = "code_norm" if is_code else "law_clause"
            parts = _split_long_clause(full_body)
            total_parts = len(parts)
            chapeau = _extract_chapeau(full_body) if total_parts > 1 else ""
            for p_idx, body in enumerate(parts, 1):
                part_tag = f" ({p_idx}/{total_parts})" if total_parts > 1 else ""
                hdr = f"{cl['header']}{part_tag}"
                chunk_body = f"[{cl['header']} — kontekst: {chapeau}] {body}" if (p_idx > 1 and chapeau) else body
                units.append({
                    "unit_type": u_type,
                    "article_number": 0,
                    "source_title": f"{law_obj['title']} ({hdr})",
                    "display_header": f"[{law_obj['title']} | {hdr}]",
                    "raw_text": chunk_body,
                    "contextual_text": f"[{law_obj['title']} | {hdr}] {chunk_body}",
                })

    # Index curated commentary paragraphs from official Constitutional Book & constitution.uz guides
    book_path = root_dir / "data" / "books" / "constitution_book_edition.txt"
    if book_path.exists():
        raw_book = book_path.read_text(encoding="utf-8", errors="ignore")
        paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n{2,}", raw_book)]
        book_added = 0
        for p in paras:
            if len(p) < 180 or len(p) > 1500:
                continue
            p_norm = normalize_uz(p).lower()
            if not any(w in p_norm for w in ("modda", "huquq", "erkinlik", "burch", "sud", "prezident", "oliy majlis", "hokim", "fuqaro")):
                continue
            art_match = re.search(r"\b(\d{1,3})\s*-\s*modda", p_norm)
            ref_art = int(art_match.group(1)) if (art_match and 1 <= int(art_match.group(1)) <= 155) else 0
            units.append({
                "unit_type": "book_guide",
                "article_number": ref_art,
                "source_title": "Konstitutsiya rasmiy kitob sharhi",
                "display_header": f"[Rasmiy Kitob Sharhi | {ref_art}-modda]" if ref_art else "[Rasmiy Kitob Sharhi]",
                "raw_text": p[:950],
                "contextual_text": f"[Konstitutsiya rasmiy kitob sharhi | {ref_art}-modda] {p[:950]}" if ref_art else f"[Konstitutsiya rasmiy kitob sharhi] {p[:950]}",
            })
            book_added += 1
            if book_added >= 220:
                break

    # Pool C: Index 10,000+ verified official Q&A bank (dense semantic assist without crowding FTS5 Pools A/B)
    qa_bank_count = 0
    qa_bank_path = root_dir / "data" / "enriched" / "qa_bank_10k.jsonl"
    if qa_bank_path.exists():
        with qa_bank_path.open("r", encoding="utf-8") as qfh:
            for line in qfh:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                c_arts = row.get("constitution_articles") or []
                primary_art = int(c_arts[0]) if c_arts and 1 <= int(c_arts[0]) <= 155 else 0
                q_txt = row["question"].strip()
                a_txt = row["answer"].strip()
                units.append({
                    "unit_type": "qa_bank",
                    "article_number": primary_art,
                    "source_title": row.get("source_title", "Huquqiy Savol-Javob Banki"),
                    "display_header": f"[Savol-Javob | {row.get('source_article', '')}]",
                    "raw_text": f"Savol: {q_txt}\nAniq javob: {a_txt}",
                    "contextual_text": f"{q_txt} | {a_txt[:320]}",
                })
                qa_bank_count += 1

    # 3. Batch encode all contextual texts with BGE-M3
    texts_to_embed = [normalize_uz(u["contextual_text"]) for u in units]
    embeddings = embedder.encode(
        texts_to_embed,
        batch_size=32,
        normalize_embeddings=True,
        show_progress_bar=False,
    )
    embeddings_f32 = np.asarray(embeddings, dtype=np.float32)

    for idx, u in enumerate(units):
        norm_txt = normalize_uz(u["contextual_text"])
        stem_txt = stem_text_uz(norm_txt)
        emb_blob = embeddings_f32[idx].tobytes()
        cur = conn.execute(
            """INSERT INTO search_units
               (unit_type, article_number, source_title, display_header, raw_text, contextual_text, normalized_text, stemmed_text, embedding)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                u["unit_type"], u["article_number"], u["source_title"], u["display_header"],
                u["raw_text"], u["contextual_text"], norm_txt, stem_txt, emb_blob,
            ),
        )
        unit_id = cur.lastrowid
        if u["unit_type"] != "qa_bank":
            conn.execute(
                """INSERT INTO search_units_fts (unit_id, article_number, normalized_text, stemmed_text)
                   VALUES (?, ?, ?, ?)""",
                (unit_id, u["article_number"], norm_txt, stem_txt),
            )

    # 4. Save manifest & SHA-256
    manifest_meta = {
        "constitution_sha256": const_data["sha256"],
        "edition_effective_date": const_data["edition_effective_date"],
        "embedding_dim": str(embeddings_f32.shape[1]),
        "total_search_units": str(len(units)),
        "qa_bank_count": str(qa_bank_count),
    }
    for k, v in manifest_meta.items():
        conn.execute("INSERT OR REPLACE INTO kb_manifest VALUES (?, ?)", (k, v))

    conn.commit()
    conn.close()

    return {
        "db_path": str(db_path),
        "total_units": len(units),
        "embedding_dim": int(embeddings_f32.shape[1]),
        "db_size_mb": round(db_path.stat().st_size / (1024 * 1024), 2),
    }
