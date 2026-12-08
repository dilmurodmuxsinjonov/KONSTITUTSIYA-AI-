"""
4-Stage Hybrid Constitutional RAG Retriever:
1. Deterministic Router (Structure SQL + Explicit Article/Chapter/Section + Legacy Trap check)
2. Multi-Clause Decomposition + SQLite FTS5 Root-Stemmed BM25
3. In-Memory NumPy Dense Cosine Similarity (BGE-M3)
4. Reciprocal Rank Fusion (RRF) + Full-Article & Fact-Matrix Context Assembly
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import numpy as np

from app.core.text_uz import (
    UZ_STOPWORDS,
    expand_legal_idioms_uz,
    normalize_query_uz,
    normalize_uz,
    split_clauses_uz,
    stem_text_uz,
)


@dataclass
class RetrievedArticle:
    article_number: int
    section_title: str
    chapter_title: str
    full_text: str
    amendments: list[str]
    score: float
    matched_snippets: list[str] = field(default_factory=list)


@dataclass
class RetrievalResult:
    query_normalized: str
    question_type: str  # 'structural' | 'exact_article' | 'situational_logical' | 'factual'
    articles: list[RetrievedArticle]
    supplementary_notes: list[str]
    structural_summary: str = ""
    latency_ms: float = 0.0
    clause_count: int = 1


class _OnnxBgeM3Embedder:
    """Lightweight CPU INT8 ONNX embedder for BGE-M3 (avoids PyTorch startup overhead)."""

    def __init__(self, onnx_dir: pathlib.Path) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self._tokenizer = Tokenizer.from_file(str(onnx_dir / "tokenizer.json"))
        pad_id = self._tokenizer.token_to_id("<pad>")
        self._tokenizer.enable_padding(pad_id=1 if pad_id is None else pad_id, pad_token="<pad>")
        self._tokenizer.enable_truncation(max_length=512)

        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        opts.intra_op_num_threads = 8
        opts.inter_op_num_threads = 1
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self._session = ort.InferenceSession(
            str(onnx_dir / "model_int8.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )

    def encode(
        self,
        texts: list[str],
        normalize_embeddings: bool = True,
        show_progress_bar: bool = False,
    ) -> np.ndarray:
        encs = self._tokenizer.encode_batch(texts)
        input_ids = np.asarray([e.ids for e in encs], dtype=np.int64)
        attention_mask = np.asarray([e.attention_mask for e in encs], dtype=np.int64)
        out = self._session.run(
            ["sentence_embedding"],
            {"input_ids": input_ids, "attention_mask": attention_mask},
        )[0]
        arr = np.asarray(out, dtype=np.float32)
        if not normalize_embeddings and len(arr):
            return arr
        return arr


class ConstitutionalRetriever:
    def __init__(self, root_dir: pathlib.Path, device: str = "cpu") -> None:
        self.root_dir = root_dir
        self.db_path = root_dir / "data" / "db" / "konstitutsiya_2026.db"
        self.model_dir = root_dir / "models" / "bge-m3"
        onnx_dir = root_dir / "models" / "bge-m3-onnx-int8"

        self._onnx_embedder: _OnnxBgeM3Embedder | None = None
        self.embedder: Any = None
        if (onnx_dir / "model_int8.onnx").exists() and (onnx_dir / "tokenizer.json").exists():
            try:
                self._onnx_embedder = _OnnxBgeM3Embedder(onnx_dir)
                self.embedder = self._onnx_embedder
            except Exception:
                self._onnx_embedder = None
        if self.embedder is None:
            from sentence_transformers import SentenceTransformer

            self.embedder = SentenceTransformer(str(self.model_dir), device=device, local_files_only=True)
        self._emb_cache: dict[str, np.ndarray] = {}
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row

        # Preload normalized BGE-M3 vectors + precomputed stems into RAM for fast search
        rows = self.conn.execute(
            "SELECT id, unit_type, article_number, source_title, display_header, raw_text, stemmed_text, embedding FROM search_units ORDER BY id"
        ).fetchall()

        self.unit_ids: list[int] = []
        self.unit_types: list[str] = []
        self.unit_articles: list[int] = []
        self.unit_headers: list[str] = []
        self.unit_texts: list[str] = []
        self.unit_stems: list[str] = []
        emb_list: list[np.ndarray] = []

        for r in rows:
            self.unit_ids.append(int(r["id"]))
            self.unit_types.append(str(r["unit_type"]))
            self.unit_articles.append(int(r["article_number"]))
            self.unit_headers.append(str(r["display_header"]))
            self.unit_texts.append(str(r["raw_text"]))
            self.unit_stems.append(str(r["stemmed_text"])[:450])
            emb_list.append(np.frombuffer(r["embedding"], dtype=np.float32))

        self.unit_id_to_idx = {uid: idx for idx, uid in enumerate(self.unit_ids)}
        self.emb_matrix = np.vstack(emb_list) if emb_list else np.zeros((0, 1024), dtype=np.float32)
        self.const_unit_indices = np.array(
            [i for i, (t, a) in enumerate(zip(self.unit_types, self.unit_articles)) if t != "qa_bank" and a >= 1],
            dtype=np.int64,
        )
        self.ext_unit_indices = np.array(
            [i for i, (t, a) in enumerate(zip(self.unit_types, self.unit_articles)) if t != "qa_bank" and a == 0],
            dtype=np.int64,
        )
        self.qa_unit_indices = np.array(
            [i for i, t in enumerate(self.unit_types) if t == "qa_bank"],
            dtype=np.int64,
        )

        # Load structural summary & enriched matrices
        self.sections = [dict(r) for r in self.conn.execute("SELECT * FROM sections ORDER BY section_number").fetchall()]
        self.chapters = [dict(r) for r in self.conn.execute("SELECT * FROM chapters ORDER BY chapter_number").fetchall()]
        self.articles_cache: dict[int, dict[str, Any]] = {}
        for r in self.conn.execute("SELECT * FROM articles").fetchall():
            self.articles_cache[int(r["article_number"])] = {
                "article_number": int(r["article_number"]),
                "section_number": int(r["section_number"]),
                "chapter_number": r["chapter_number"],
                "section_title": r["section_title"],
                "chapter_title": r["chapter_title"],
                "full_text": r["full_text"],
                "amendments": json.loads(r["amendments_json"]),
                "commentaries": json.loads(r["commentaries_json"]),
                "cross_refs": json.loads(r["cross_refs_json"]),
            }

        facts_path = root_dir / "data" / "enriched" / "constitutional_facts_matrix.json"
        self.facts_matrix = json.loads(facts_path.read_text(encoding="utf-8"))["numerical_and_age_facts"]
        concepts_path = root_dir / "data" / "enriched" / "situational_concepts_uz.json"
        self.concepts_map = json.loads(concepts_path.read_text(encoding="utf-8"))
        law_graph_path = root_dir / "backend" / "app" / "knowledge" / "law_graph.json"
        self.law_graph_clusters: list[dict[str, Any]] = (
            json.loads(law_graph_path.read_text(encoding="utf-8")).get("clusters", [])
            if law_graph_path.exists()
            else []
        )

        # Pre-warm ONNX session + cache static idiom phrase vectors so runtime calls stay <150ms
        from app.core.text_uz import _LEGAL_IDIOM_EXPANSIONS

        static_phrases = [phrase[:220].strip() for _, phrase in _LEGAL_IDIOM_EXPANSIONS if phrase.strip()]
        if static_phrases:
            self._encode_cached(static_phrases)

    def classify_query(self, norm_q: str) -> str:
        low = norm_q.lower()
        if any(
            kw in low
            for kw in (
                "nechta bo'lim", "nechta bob", "nechta modda", "tuzilishi", "nechanchi bob",
                "qaysi bo'lim", "bobdan iborat", "moddadan iborat", "muqaddima",
            )
        ):
            return "structural"
        if re.search(r"\b\d{1,3}\s*-\s*modda", low):
            return "exact_article"
        if any(
            kw in low
            for kw in (
                "agar", "mumkinmi", "huquqi bormi", "qonuniymi", "buzilgan", "buzildi",
                "holatda", "holat", "javobgar", "ushlab turildi", "rad etdi", "ishdan bo'shat",
                "nomzod bo'la oladimi", "ovoz berish huquqi", "farq", "qanday tartibda",
                "qaror", "qonun", "bo'ladimi", "haqlimi", "kerakmi", "mumkin emasmi", "qamaladimi", "qamalamanmi",
                "qo'lga ol", "o'g'irla", "sotib ol", "nima qilishim", "qanday yo'l",
                "hibs", "shikoyat", "aldab", "majburlab", "oylik bermay", "buzib", "jinsiy aloqa",
                "hatto", "tegishlimi", "cheklan", "taqiqlan", "istalgan", "hamma", "satanizm",
                "sekta", "tuhmat", "haqorat", "soliq", "ijara", "pensiya", "meros", "kompensatsiya",
                "uy-joy", "yer ", "bojxona", "aliment",
            )
        ):
            return "situational_logical"
        return "factual"

    def _build_structural_summary(self, norm_q: str) -> str:
        lines = [
            "KONSTITUTSIYA TUZILISHI (2026-yil rasmiy tahrir): 2023-yil 30-aprelda umumxalq referendumida qabul qilingan, 2023-yil 1-maydan kuchga kirgan (O'RQ-837) va 2026-yil 13-iyuldagi O'RQ-1158-sonli Konstitutsiyaviy Qonun bilan yangilangan (25.07.2026). Tarkibi: Muqaddima, 6 ta bo'lim, 27 ta bob, 155 ta modda."
        ]
        for s in self.sections:
            lines.append(
                f"- {s['full_header']}: {s['chapter_count']} ta bob, {s['start_article']}–{s['end_article']}-moddalar ({s['article_count']} modda)"
            )
        low = norm_q.lower()
        # Add chapter details if chapter mentioned or general structure asked
        if "bob" in low:
            lines.append("BOBLAR RO'YXATI:")
            for c in self.chapters:
                lines.append(
                    f"  * {c['full_header']} ({c['section_number']}-bo'lim): {c['start_article']}–{c['end_article']}-moddalar ({c['article_count']} modda)"
                )
        return "\n".join(lines)

    def _encode_cached(self, texts: list[str]) -> np.ndarray:
        """Encode query/clause strings with an in-memory cache for static idiom phrases."""
        missing = [t for t in texts if t not in self._emb_cache]
        if missing:
            vecs = np.asarray(
                self.embedder.encode(missing, normalize_embeddings=True, show_progress_bar=False),
                dtype=np.float32,
            )
            if len(self._emb_cache) + len(missing) > 512:
                # Keep pre-warmed static idiom vectors pinned and evict oldest user queries
                keys_to_drop = list(self._emb_cache.keys())[32 : 32 + len(missing) + 64]
                for k in keys_to_drop:
                    self._emb_cache.pop(k, None)
            for t, v in zip(missing, vecs):
                self._emb_cache[t] = v
        return np.vstack([self._emb_cache[t] for t in texts])

    def _fts_search(self, query_text: str, limit: int = 25) -> dict[int, int]:
        stem_q = stem_text_uz(query_text)
        tokens = [t for t in stem_q.split() if len(t) >= 3 and t not in UZ_STOPWORDS]
        if not tokens:
            tokens = [t for t in stem_q.split() if len(t) >= 2]
        if not tokens:
            return {}
        fts_expr = " OR ".join(f'"{t}"' if len(t) >= 5 else f'"{t}"*' for t in tokens[:8])
        try:
            rows = self.conn.execute(
                """SELECT unit_id, bm25(search_units_fts) AS rank_score
                   FROM search_units_fts
                   WHERE search_units_fts MATCH ?
                   ORDER BY rank_score
                   LIMIT ?""",
                (fts_expr, limit),
            ).fetchall()
            return {int(r["unit_id"]): idx for idx, r in enumerate(rows)}
        except sqlite3.OperationalError:
            return {}

    def retrieve(self, query: str, top_k: int = 5) -> RetrievalResult:
        import time
        t0 = time.perf_counter()

        norm_q = normalize_query_uz(query)
        q_type = self.classify_query(norm_q)
        low_q = norm_q.lower()

        # 1. Explicit article numbers & structural metadata
        explicit_articles = [
            int(m) for m in re.findall(r"\b(\d{1,3})\s*-\s*modda", low_q) if 1 <= int(m) <= 155
        ]
        article_scores: dict[int, float] = {}
        structural_summary = ""
        if q_type == "structural" or any(w in low_q for w in ("bo'lim", "bob", "tuzilish", "nechta modda", "referendum", "qabul qilingan", "kuchga kirgan")):
            structural_summary = self._build_structural_summary(norm_q)
            matched_sec = None
            for sec in self.sections:
                sec_name = normalize_uz(sec["roman_title"]).lower()
                sec_ordinal = sec_name.split()[0]
                sec_header_norm = normalize_uz(sec["full_header"]).lower()
                sec_topic = sec_header_norm.split(". ", 1)[1].strip() if ". " in sec_header_norm else ""
                if (
                    sec_name in low_q
                    or f"{sec_ordinal} bo'lim" in low_q
                    or f"{sec['section_number']}-bo'lim" in low_q
                    or (sec_topic and len(sec_topic) >= 8 and sec_topic in low_q)
                ):
                    matched_sec = sec
                    explicit_articles.extend([sec["start_article"], sec["end_article"]])
            if matched_sec is not None:
                sec_chs = [c for c in self.chapters if c["section_number"] == matched_sec["section_number"]]
                ch_range = (
                    f"{sec_chs[0]['roman_title'].split()[0]}–{sec_chs[-1]['roman_title'].split()[0]} boblar"
                    if sec_chs
                    else "alohida bobga bo'linmagan"
                )
                structural_summary = (
                    f"[SO'RALGAN BO'LIM ANIQ MA'LUMOTI]: {matched_sec['full_header']} — "
                    f"{matched_sec['chapter_count']} ta bob ({ch_range}), "
                    f"{matched_sec['start_article']}–{matched_sec['end_article']}-moddalar "
                    f"(jami {matched_sec['article_count']} ta modda). "
                    f"Javobda {matched_sec['start_article']}–{matched_sec['end_article']}-moddalar oralig'ini ko'rsat."
                )
                # Ensure section boundary articles rank #1 and #2 ahead of interior articles
                article_scores[matched_sec["start_article"]] = 5.0
                article_scores[matched_sec["end_article"]] = 4.9
            elif not explicit_articles and q_type == "structural":
                explicit_articles.extend([1, 155])
                if any(w in low_q for w in ("referendum", "qabul qilingan", "kuchga kirgan")):
                    structural_summary += "\n(Huquqiy asos uchun 1-modda va O'RQ-837 Konstitutsiyaviy Qonunini ko'rsat.)"

        # Direct chapter match ONLY when "bob" is explicitly asked and at least 2 distinctive words (or exact title) match
        if "bob" in low_q:
            for ch in self.chapters:
                ch_title_norm = normalize_uz(ch["title"]).lower()
                ch_words = [w for w in ch_title_norm.split() if len(w) >= 5 and w not in UZ_STOPWORDS]
                if ch_title_norm in low_q or (len(ch_words) >= 1 and sum(1 for w in ch_words if w in low_q) >= min(2, len(ch_words))):
                    explicit_articles.extend(range(ch["start_article"], ch["end_article"] + 1))
                    if not structural_summary:
                        structural_summary = f"{ch['full_header']}: {ch['start_article']}–{ch['end_article']}-moddalar ({ch['article_count']} ta modda)."

        # 2. Multi-clause + legal idiom query expansion & cached batch dense encoding
        user_clauses = split_clauses_uz(norm_q, max_clauses=2) if len(norm_q.split()) > 12 else [norm_q]
        sub_clause_count = len(user_clauses) - 1 if len(user_clauses) > 1 else 1
        clauses = list(user_clauses)
        idiom_phrases = expand_legal_idioms_uz(low_q)
        if idiom_phrases:
            combined_idiom = " ".join(idiom_phrases)[:220].strip()
            if combined_idiom and combined_idiom not in clauses and len(clauses) < 3:
                clauses.append(combined_idiom)
        q_vecs = self._encode_cached(clauses)
        # Max cosine similarity across clauses for each indexed unit
        sim_matrix = q_vecs @ self.emb_matrix.T  # shape (num_clauses, N)
        max_sims = sim_matrix.max(axis=0)

        # Two-Pool Vector Retrieval:
        # Pool A strictly preserves top-35 Constitutional (1..155) matches regardless of 5,000+ Code clauses
        if len(self.const_unit_indices) > 0:
            c_sub = max_sims[self.const_unit_indices]
            c_top_local = np.argsort(-c_sub)[:35]
            vec_top_const = self.const_unit_indices[c_top_local]
        else:
            vec_top_const = np.array([], dtype=np.int64)
        vec_rank_by_uid = {self.unit_ids[int(i)]: r for r, i in enumerate(vec_top_const)}

        # Pool B searches all 35 active Codes & Laws independently
        if len(self.ext_unit_indices) > 0:
            e_sub = max_sims[self.ext_unit_indices]
            e_top_local = np.argsort(-e_sub)[:18]
            vec_top_ext = self.ext_unit_indices[e_top_local]
        else:
            vec_top_ext = np.array([], dtype=np.int64)
        ext_v_rank_by_uid = {self.unit_ids[int(i)]: r for r, i in enumerate(vec_top_ext)}

        # Pool C searches 10k+ verified Q&A bank independently without crowding Pools A or B
        qa_top_hits: list[tuple[float, int]] = []
        if len(self.qa_unit_indices) > 0:
            qa_sims = sim_matrix[0][self.qa_unit_indices]
            qa_top_local = np.argsort(-qa_sims)[:5]
            for loc_i in qa_top_local:
                sc_qa = float(qa_sims[loc_i])
                if sc_qa >= 0.72:
                    qa_top_hits.append((sc_qa, int(self.qa_unit_indices[loc_i])))

        # Per-clause top Constitution bonus (prevents multi-topic Topic 1 from crowding out Topic 2 without truncating strong #1-#4 hits)
        if len(user_clauses) > 1:
            seen_div: set[int] = set()
            for cl_idx in range(1, len(user_clauses)):
                cl_scores = sim_matrix[cl_idx]
                top_for_cl = np.argsort(-cl_scores)[:15]
                for unit_i in top_for_cl:
                    cand_art = self.unit_articles[unit_i]
                    if 1 <= cand_art <= 155 and cand_art not in seen_div:
                        seen_div.add(cand_art)
                        article_scores[cand_art] = article_scores.get(cand_art, 0.0) + 0.30
                        break

        # 3. FTS5 BM25 search across user clauses (skip static idiom string to avoid slow wildcard scan)
        fts_ranks = self._fts_search(norm_q, limit=28)
        for cl in user_clauses[1:]:
            sub_fts = self._fts_search(cl, limit=14)
            for uid, r in sub_fts.items():
                if uid not in fts_ranks or r < fts_ranks[uid]:
                    fts_ranks[uid] = r

        # 4. Reciprocal Rank Fusion (RRF) aggregated to Articles
        article_snippets: dict[int, list[tuple[float, str]]] = {}
        supplementary_notes: list[str] = []

        for art_n in explicit_articles:
            article_scores[art_n] = max(article_scores.get(art_n, 0.0), 2.0)
            for cref in self.articles_cache.get(art_n, {}).get("cross_refs", []):
                article_scores[cref] = max(article_scores.get(cref, 0.0), 0.35)

        candidate_uids = set(vec_rank_by_uid.keys()) | set(ext_v_rank_by_uid.keys()) | set(fts_ranks.keys())
        ext_scored: list[tuple[float, str]] = []
        is_const_invalid_num = any(int(m) > 155 for m in re.findall(r"\b(\d{3,4})\s*-\s*modda", low_q))
        asks_const_only_words = any(
            k in low_q for k in ("bo'lim", "bob", "tuzilish", "konstitutsiyaga o'zgartirish", "nechta modda")
        )
        q_content_stems = [
            s for s in stem_text_uz(low_q).split()
            if len(s) >= 4 and s not in UZ_STOPWORDS and s not in {"xohl", "tegish", "hatt", "qil", "qilish", "ber"}
        ]

        for uid in candidate_uids:
            idx = self.unit_id_to_idx.get(uid)
            if idx is None:
                continue
            art_n = self.unit_articles[idx]
            u_type = self.unit_types[idx]
            if u_type == "qa_bank":
                continue
            v_rank = vec_rank_by_uid.get(uid, 999)
            e_rank = ext_v_rank_by_uid.get(uid, 999)
            f_rank = fts_ranks.get(uid, 999)

            if art_n == 0:
                if "muqaddima" in low_q and u_type == "part":
                    e_rrf = (1.35 / (50 + e_rank) if e_rank < 999 else 0.0) + (1.15 / (50 + f_rank) if f_rank < 999 else 0.0)
                    article_scores[0] = article_scores.get(0, 0.0) + e_rrf
                    continue
                if is_const_invalid_num or asks_const_only_words:
                    continue
                if u_type in ("law_clause", "code_norm") and (e_rank < 18 or f_rank < 15) and float(max_sims[idx]) >= 0.51:
                    hdr_low = self.unit_headers[idx].lower()
                    txt_low = self.unit_texts[idx].lower()
                    if "oila kodeksi" in hdr_low and "aliment" in (hdr_low + " " + txt_low) and "aliment" not in low_q:
                        continue
                    if "oila kodeksi" in hdr_low and "125-modda" in hdr_low and not any(w in low_q for w in ("aka", "uka", "singil", "opa")):
                        continue
                    if "fuqarolik kodeksi" in hdr_low and "28-modda" in hdr_low and "muomalaga layoqat" not in low_q and "emansipatsiya" not in low_q:
                        continue
                    if "jinoyat-protsessual kodeksi" in hdr_low and "daxlsizlikka ega" in hdr_low and not any(k in low_q for k in ("deputat", "senator", "sudya", "prezident")):
                        continue
                    # Lexical cross-rerank bonus on distinctive query stems + header hits (precomputed stemmed_text)
                    unit_stem_txt = self.unit_stems[idx]
                    stem_hits = sum(1 for st in q_content_stems if st in unit_stem_txt)
                    ext_sc = (
                        (1.4 / (50 + e_rank) if e_rank < 999 else 0.0)
                        + (1.1 / (50 + f_rank) if f_rank < 999 else 0.0)
                        + 0.004 * min(stem_hits, 5)
                    )
                    short_hdr = re.sub(r"^O['‘’ʻ]?ZBEKISTON RESPUBLIKASINING\s+", "", self.unit_headers[idx], flags=re.I)
                    allow_law = (
                        q_type == "situational_logical"
                        or float(max_sims[idx]) >= 0.56
                        or f_rank < 12
                        or stem_hits >= 2
                        or any(k in low_q for k in ("plenum", "o'rq-", "kodeks", "qonun", "ichki ishlar", "iste'molchi", "advokat", "murojaat", "shaxsga doir"))
                    )
                    if (u_type == "code_norm" and (q_type == "situational_logical" or float(max_sims[idx]) >= 0.58 or f_rank < 18)) or (u_type == "law_clause" and allow_law):
                        ext_scored.append((ext_sc, hdr_low.split("|")[0], f"{short_hdr} {self.unit_texts[idx][:230]}"))
                continue

            rrf = (1.35 / (50 + v_rank) if v_rank < 999 else 0.0) + (1.15 / (50 + f_rank) if f_rank < 999 else 0.0)
            if u_type in ("fact", "concept"):
                rrf *= 1.15
            # Fast candidate rerank boost when distinctive stems overlap unit text
            if q_content_stems and u_type in ("part", "band"):
                cand_stem = self.unit_stems[idx]
                hit_c = sum(1 for st in q_content_stems[:6] if st in cand_stem)
                if hit_c:
                    rrf += 0.008 * min(hit_c, 4)

            article_scores[art_n] = article_scores.get(art_n, 0.0) + rrf
            if u_type in ("part", "band", "fact"):
                snips = article_snippets.setdefault(art_n, [])
                snip_text = f"{self.unit_headers[idx]} {self.unit_texts[idx][:360]}"
                if not any(s[1] == snip_text for s in snips):
                    snips.append((rrf + float(max_sims[idx]) * 0.1, snip_text))

        ext_scored.sort(key=lambda x: x[0], reverse=True)
        seen_ext_txt: set[str] = set()
        per_code_counts: dict[str, int] = {}
        for _, code_key, txt in ext_scored:
            if txt in seen_ext_txt:
                continue
            if per_code_counts.get(code_key, 0) >= 2:
                continue
            seen_ext_txt.add(txt)
            per_code_counts[code_key] = per_code_counts.get(code_key, 0) + 1
            supplementary_notes.append(txt)
            if len(supplementary_notes) >= 4:
                break

        has_comparative_note = False
        # Deterministic freedom-of-conscience / speech / assembly vs statutory boundaries ("Ha, lekin...")
        if (
            re.search(r"\b(vijdon\w*|din\w*|e'tiqod\w*|satanizm\w*|sekta\w*|oqim\w*|missioner\w*|ekstrem\w*|nolegal\s+din\w*)\b", low_q)
            and (
                q_type == "situational_logical"
                or re.search(r"\b(hatto|tegish\w*|chekl\w*|taqiql\w*|hamma|istalgan|satanizm\w*|sekta\w*|oqim\w*|ekstrem\w*|nolegal)\b", low_q)
            )
        ):
            supplementary_notes.insert(
                0,
                "[QONUNIY CHEKLOV ME'YORI]: Konstitutsiya 35-modda va «Vijdon erkinligi va diniy tashkilotlar to'g'risida»gi Qonun 4-moddasiga ko'ra har kim xohlagan dinga e'tiqod qilish yoki hech qaysi dinga e'tiqod qilmaslik huquqiga ega. "
                "BIROQ Konstitutsiya 21-modda (2–3-qismlar), 71-modda va 75-modda hamda Vijdon erkinligi Qonuni 4–7-moddalariga ko'ra fuqarolarning sog'lig'i, ijtimoiy axloqiga va boshqalarning huquqlariga tajovuz qilish, "
                "adovat, ekstremizm, missionerlik/prozelitizm targ'iboti va maxfiy yoki ro'yxatdan o'tmagan nolegal diniy oqim/sekta tuzish (Jinoyat kodeksi 156, 216, 216¹, 216², 244¹-moddalar; Ekstremizmga qarshi kurashish Qonuni) QAT'IY TAQIQLANADI.",
            )
            supplementary_notes = supplementary_notes[:3]
            for lim_art, boost in ((35, 0.35), (21, 0.28), (71, 0.22), (75, 0.20)):
                article_scores[lim_art] = article_scores.get(lim_art, 0.0) + boost
            has_comparative_note = True
        elif any(k in low_q for k in ("so'z erkinligi", "fikr bildirish", "tuhmat", "haqorat")) and any(
            k in low_q for k in ("hatto", "tegish", "chekl", "hamma", "istalgan", "tuhmat", "haqorat", "adovat", "yolg'on")
        ):
            supplementary_notes.insert(
                0,
                "[QONUNIY CHEKLOV ME'YORI]: Konstitutsiya 33-modda fikr, so'z va e'tiqod erkinligini kafolatlaydi (81-modda senzura taqiqi), biroq 21-modda (boshqalarning sha'ni, qadr-qimmati, jamoat xavfsizligi va axloqni himoya qilish), 26-modda hamda Jinoyat/MJtK kodekslariga ko'ra tuhmat, haqorat, yolg'on axborot tarqatish va adovat qo'zg'atish qonun bilan cheklanadi va javobgarlikka sabab bo'ladi.",
            )
            supplementary_notes = supplementary_notes[:3]
            for lim_art, boost in ((33, 0.32), (21, 0.26), (26, 0.16)):
                article_scores[lim_art] = article_scores.get(lim_art, 0.0) + boost
            has_comparative_note = True
        # Deterministic legal age/consent boundary note when underage sexual offense / marriage age queried
        if any(k in low_q for k in ("jinsiy aloqa", "nomusga tegish")) and re.search(r"\b(1[4-8])\s*yosh", low_q):
            supplementary_notes.insert(
                0,
                "[KODEKS QIYOSIY ME'YORI]: Jinoyat kodeksi 128-modda faqat 16 yoshga TO'LMAGAN (<16 yosh) shaxsga nisbatan qo'llaniladi; "
                "16 yoshga to'lgan (16–18 yosh) shaxs bilan o'zaro ixtiyoriy, zo'rliksiz va moddiy manfaatdorliksiz jinsiy aloqa JK 128-moddaga kirmaydi, "
                "biroq moddiy qimmatliklar/pul berish orqali bo'lsa JK 128¹-modda (2–4 yil), zo'rlik/qo'rqitish/ojizlikdan foydalanish bo'lsa JK 118-modda (10–15 yil) bilan jazolanadi. "
                "Oila kodeksi 15-moddaga ko'ra nikoh yoshi 18 yosh."
            )
            supplementary_notes = supplementary_notes[:2]
            has_comparative_note = True

        # Deterministic innocent-buyer / stolen-goods disambiguation (prevents FK 395 double-negative inversion)
        if any(k in low_q for k in ("o'g'irla", "o'g'ri")) and any(
            k in low_q for k in ("sotib", "sotuvchi", "qurilma", "telefon", "buyum", "do'kon", "bozor")
        ):
            supplementary_notes.insert(
                0,
                "[KODEKS QIYOSIY ME'YORI]: Jinoyat kodeksi 171-moddaga ko'ra faqat mulkning jinoiy yo'l bilan topilganini BILA TURIB olish javobgarlik keltiradi "
                "(o'g'irlanganligini bilmasdan sotib olgan halol xaridor jinoyatchi emas). "
                "Fuqarolik kodeksi 395-moddaga ko'ra sotilgan tovar uchinchi shaxs foydasiga olib qo'yilganda, sotuvchi sotib oluvchiga yetkazilgan zararni QOPLASHI SHART (Konstitutsiya 41-, 65-moddalar mulk va iste'molchi huquqlarini himoya qiladi). "
                "JPK 23-modda va Konstitutsiya 28-modda bo'yicha gumon qilinuvchi o'z aybsizligini isbotlashga majbur emas; "
                "Konstitutsiya 27-, 29-moddalar ushlashda advokat va 48 soat chegarasini kafolatlaydi."
            )
            supplementary_notes = supplementary_notes[:2]
            has_comparative_note = True

        # Deterministic Situational Concept & Morphological Trigger Boost
        stem_q = stem_text_uz(low_q)
        for c_item in self.concepts_map:
            trig_hits = 0
            for trig in c_item["triggers"]:
                t_norm = normalize_uz(trig).lower()
                t_stem = stem_text_uz(t_norm)
                if t_norm in low_q or (len(t_stem) >= 5 and t_stem in stem_q):
                    trig_hits += 1
            if trig_hits > 0:
                for a_n in c_item["articles"]:
                    article_scores[a_n] = article_scores.get(a_n, 0.0) + 0.18 * trig_hits

        # Boost matching entries in Facts Matrix (require strong overlap so irrelevant facts never pollute prompt)
        fact_hits: list[tuple[int, dict[str, Any]]] = []
        for f_item in self.facts_matrix:
            hits = sum(1 for kw in f_item["keywords"] if normalize_uz(kw).lower() in low_q)
            if hits > 0:
                for a_n in f_item["articles"]:
                    article_scores[a_n] = article_scores.get(a_n, 0.0) + 0.12 * hits
                fact_hits.append((hits, f_item))

        # Contextual disambiguation: "telefon" as a physical bought/stolen object should NOT hijack Art. 31 wiretapping privacy
        privacy_signals = ("tingla", "eshit", "yozishma", "sir", "parol", "tintuv", "pochta", "xabar", "shaxsiy ma'lumot", "tekshir")
        commerce_theft_signals = ("sotib", "sotuvchi", "o'g'irla", "do'kon", "bozor", "qurilma", "chek", "aldab")
        if "telefon" in low_q and any(c in low_q for c in commerce_theft_signals) and not any(p in low_q for p in privacy_signals):
            if 31 in article_scores:
                article_scores[31] *= 0.25
        if any(k in low_q for k in ("telefon", "yozishma", "so'zlashuv", "telekommunikatsiya")) and any(p in low_q for p in ("tingla", "eshit", "sir")):
            article_scores[31] = article_scores.get(31, 0.0) + 0.42

        # Prevent unrelated procedural / local-gov / trial articles from hijacking domain queries
        trial_cues = ("ushlab", "qo'lga", "so'roq", "aybsizlik", "guvohlik", "hibs", "qamoq", "gumon", "ayblan", "sudlan")
        if not any(k in low_q for k in trial_cues):
            if 28 in article_scores and re.search(r"\b(jinsiy aloqa|nomusga tegish|vijdon\w*|din\w*|e'tiqod\w*|satanizm\w*|so'z erkinligi|tuhmat\w*)\b", low_q):
                article_scores[28] *= 0.25
        if 132 in article_scores and not any(k in low_q for k in ("konstitutsiyaviy sud", "132-modda", "133-modda", "konstitutsiyaga zid qonun")):
            if not any(k in low_q for k in ("sud hokimiyati", "ixtisoslashgan")):
                article_scores[132] *= 0.40
        if any(k in low_q for k in ("uy-joy", "uyim", "uyini", "ijara", "ijarachi", "ko'cha", "snos", "buzib", "buzmoqchi", "yerim", "yerini")) and not any(k in low_q for k in ("hibs", "qamoq", "ushla", "48 soat")):
            if 27 in article_scores:
                article_scores[27] *= 0.35
            for h_art in (120, 121, 122, 123):
                if h_art in article_scores and not any(k in low_q for k in ("kengash raisi", "hokim vakolat")):
                    article_scores[h_art] *= 0.25
            article_scores[47] = article_scores.get(47, 0.0) + 0.32
            article_scores[41] = article_scores.get(41, 0.0) + 0.16
            if "yer" in low_q:
                article_scores[68] = article_scores.get(68, 0.0) + 0.22
        if re.search(r"\b(ishonchsizlik\s+votumi\w*)\b", low_q):
            article_scores[115] = article_scores.get(115, 0.0) + 0.45
        if any(k in low_q for k in ("noaniqlik", "ziddiyat", "ikki xil talqin", "kimning foydasiga")):
            article_scores[20] = article_scores.get(20, 0.0) + 0.35
        if "qarindosh" in low_q and "sudlan" in low_q:
            article_scores[28] = article_scores.get(28, 0.0) + 0.40
        if "tazyiq" in low_q or "himoya order" in low_q:
            article_scores[58] = article_scores.get(58, 0.0) + 0.30
            article_scores[26] = article_scores.get(26, 0.0) + 0.25
        if "bojxona" in low_q and any(k in low_q for k in ("zarar", "mulk", "ushlab qol")):
            article_scores[41] = article_scores.get(41, 0.0) + 0.25
            article_scores[55] = article_scores.get(55, 0.0) + 0.25
            article_scores[56] = article_scores.get(56, 0.0) + 0.25
        if any(k in low_q for k in ("qayerga murojaat", "rozi bo'lmasam", "sudga shikoyat")):
            article_scores[55] = article_scores.get(55, 0.0) + 0.38
        if any(k in low_q for k in ("oylik", "maosh", "ish haqi", "zarplata")) and any(k in low_q for k in ("kechiktir", "bermay", "ish beruvchi", "rabotodatel", "jarima", "shtraf")):
            article_scores[42] = article_scores.get(42, 0.0) + 0.55
        if "kodeks" in low_q and any(k in low_q for k in ("konstitutsiyada yo'q", "bekor qilingan")):
            article_scores[15] = article_scores.get(15, 0.0) + 0.45
            supplementary_notes.insert(
                0,
                "[HUQUQIY IYERARXIYA]: O'zbekiston Konstitutsiyasi 1–155-moddalardan iborat oliy yuridik hujjatdir (15-modda). Soliq, Jinoyat, Fuqarolik, Mehnat kabi tarmoq kodekslarining 155 dan katta moddalari alohida amaldagi qonunlar bo'lib, ular Konstitutsiyada yo'qligi sababli bekor qilingan hisoblanmaydi.",
            )
            supplementary_notes = supplementary_notes[:4]

        if any(k in low_q for k in ("1158", "moliya markaz", "13-iyul")):
            article_scores[15] = article_scores.get(15, 0.0) + 0.55
            article_scores[151] = article_scores.get(151, 0.0) + 0.55
            article_scores[131] = article_scores.get(131, 0.0) + 0.25
            if not any(k in low_q for k in ("suverenitet", "154-modda")):
                for noisy_art in (1, 16, 154):
                    if noisy_art in article_scores:
                        article_scores[noisy_art] *= 0.20
            if not any(k in low_q for k in ("prezident", "administratsiya")):
                if 109 in article_scores:
                    article_scores[109] *= 0.30
            moliya_const_note = (
                "[KONSTITUTSIYAVIY ASOS]: 2026-yil 13-iyuldagi O‘RQ-1158-sonli Konstitutsiyaviy Qonun "
                "O‘zbekiston Konstitutsiyasining 15-moddasi (2-qism) va 151-moddasi (3-qism) asosida "
                "Toshkent xalqaro moliya markazi alohida hududining huquqiy maqomi, maxsus huquqiy rejimi "
                "va faoliyatini belgilaydi."
            )
            moliya_filters: list[str] = ["(1-modda."]
            if any(k in low_q for k in ("ustuvor", "tartib", "milliy qonunchilik", "xalqaro majburiyat", "maxsus huquqiy", "rejim")):
                moliya_filters.extend([
                    "(8-modda. Moliya markazida qoʻllaniladigan huquq (1/",
                    "(8-modda. Moliya markazida qoʻllaniladigan huquq (2/",
                ])
            if any(k in low_q for k in ("faoliyat", "moliyaviy", "investitsiy", "nizo", "sud", "arbitraj")):
                moliya_filters.extend([
                    "(3-modda. Moliya markazi, uning maqsadi va vazifalari (5/",
                    "(5-modda. Moliya markazining ishtirokchilari",
                    "(29-modda. Toshkent xalqaro tijorat sudi (13/",
                    "(29-modda. Toshkent xalqaro tijorat sudi (14/",
                ])
            pinned_moliya: list[str] = []
            for mf in moliya_filters[:3]:
                row_m = self.conn.execute(
                    "SELECT source_title, raw_text FROM search_units WHERE unit_type = 'law_clause' AND source_title LIKE ? LIMIT 1",
                    (f"Toshkent xalqaro moliya markazi%{mf}%",),
                ).fetchone()
                if row_m:
                    pinned_moliya.append(f"[{row_m[0]}]: {row_m[1]}")
            other_notes = [n for n in supplementary_notes if n not in pinned_moliya and n != moliya_const_note]
            supplementary_notes = ([moliya_const_note] + pinned_moliya + other_notes)[:4]

        fact_hits.sort(key=lambda x: x[0], reverse=True)
        supplementary_notes = [n for n in supplementary_notes if "[Aniq Norma]" not in n][:4]

        # Apply Pool C (10k+ Q&A Bank) semantic assist unless invalid >155 Constitution number was asked
        asks_external_hint = any(k in low_q for k in ("kodeks", "qonun", "plenum", "mjtk", "jpk", "fpk", "ipk", "jik"))
        if qa_top_hits and not (is_const_invalid_num and not asks_external_hint):
            for sc_qa, ui_qa in qa_top_hits:
                qa_art = self.unit_articles[ui_qa]
                if 1 <= qa_art <= 155:
                    article_scores[qa_art] = article_scores.get(qa_art, 0.0) + 0.22 * sc_qa
            best_qa_sc, best_qa_ui = qa_top_hits[0]
            qa_stems_hit = sum(1 for st in q_content_stems if st in self.unit_stems[best_qa_ui]) if q_content_stems else 0
            has_slot0_rule = any(
                n.startswith(("[QONUNIY CHEKLOV", "[KODEKS QIYOSIY", "[HUQUQIY IYERARXIYA]"))
                for n in supplementary_notes[:1]
            )
            if not has_slot0_rule and (best_qa_sc >= 0.76 or (best_qa_sc >= 0.72 and qa_stems_hit >= 2)):
                qa_note = f"[NAMUNAVIY HUQUQIY JAVOB]: {self.unit_texts[best_qa_ui][:520]}"
                if len(supplementary_notes) >= 4:
                    supplementary_notes = supplementary_notes[:3] + [qa_note]
                else:
                    supplementary_notes.append(qa_note)

        if not has_comparative_note:
            for hits, f_item in fact_hits[:1]:
                if hits >= 2 or (hits == 1 and len(f_item["keywords"]) <= 4):
                    supplementary_notes.append(f"[Aniq Norma] {f_item['fact']}")

        # Bounded 1-hop Law-Graph cross-article expansion right before final ranking
        self._apply_law_graph_expansion(low_q, article_scores)

        ranked_arts = sorted(article_scores.items(), key=lambda x: x[1], reverse=True)[:top_k]

        retrieved: list[RetrievedArticle] = []
        for art_n, sc in ranked_arts:
            art_row = self.articles_cache.get(art_n)
            if not art_row:
                continue
            top_snips = [s[1] for s in sorted(article_snippets.get(art_n, []), key=lambda x: x[0], reverse=True)[:2]]
            retrieved.append(
                RetrievedArticle(
                    article_number=art_n,
                    section_title=art_row["section_title"],
                    chapter_title=art_row["chapter_title"],
                    full_text=art_row["full_text"],
                    amendments=art_row["amendments"],
                    score=round(sc, 4),
                    matched_snippets=top_snips,
                )
            )

        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        return RetrievalResult(
            query_normalized=norm_q,
            question_type=q_type,
            articles=retrieved,
            supplementary_notes=supplementary_notes,
            structural_summary=structural_summary,
            latency_ms=latency_ms,
            clause_count=sub_clause_count,
        )

    def _apply_law_graph_expansion(self, low_q: str, article_scores: dict[int, float]) -> None:
        """Apply bounded 1-hop graph expansion using declarative cluster definitions in law_graph.json."""
        top_existing = {art for art, _ in sorted(article_scores.items(), key=lambda x: x[1], reverse=True)[:3]}
        for cluster in self.law_graph_clusters:
            excludes = cluster.get("exclude_if", [])
            if excludes and any(ex in low_q for ex in excludes):
                continue
            matched = False
            if "trigger_groups" in cluster:
                group_hits = sum(
                    1 for grp in cluster["trigger_groups"] if any(kw in low_q for kw in grp)
                )
                matched = group_hits >= int(cluster.get("min_group_hits", 2))
            else:
                triggers = cluster.get("triggers", [])
                trig_hits = sum(1 for t in triggers if t in low_q)
                anchors_hit = bool(top_existing & set(cluster.get("anchors", [])))
                min_hits = int(cluster.get("min_trigger_hits", 1))
                # Require stronger lexical evidence if none of the anchors scored in top-3 yet
                req_hits = min_hits if anchors_hit else (min_hits + 1 if len(triggers) >= 2 else min_hits)
                matched = trig_hits >= req_hits
            if not matched:
                continue
            a_boost = float(cluster.get("anchor_boost", 0.40))
            c_boost = float(cluster.get("companion_boost", 0.25))
            for anc in cluster.get("anchors", []):
                article_scores[anc] = article_scores.get(anc, 0.0) + a_boost
            for comp in cluster.get("companions", []):
                if comp not in cluster.get("anchors", []):
                    article_scores[comp] = article_scores.get(comp, 0.0) + c_boost
            for art_s, factor in cluster.get("dampen", {}).items():
                art_i = int(art_s)
                if art_i in article_scores:
                    article_scores[art_i] *= float(factor)
