"""
Downloads, sanitizes, validates, and structures:
1. O'zbekiston Respublikasi Konstitutsiyasi (2026-yil 25-iyul holati, lex.uz/-6445145 Lotin + 6445145 Kirill)
   including all embedded LexUZ official commentaries, OKOZ classifications, and O'RQ-1158 (13.07.2026) amendments.
2. Core Constitutional Laws & Organic Laws from lex.uz (O'RQ-837, O'RQ-1158, O'RQ-982, O'RQ-687, O'RQ-737,
   Qonunchilik palatasi, Senat, Referendum, Saylov kodeksi, Sudlar, Sudyalar oliy kengashi, Prokuratura,
   Ombudsman, Fuqarolik, Vijdon erkinligi, Normativ-huquqiy hujjatlar, Parlament nazorati, Jamoatchilik nazorati,
   Ma'muriy-hududiy tuzilish, Davlat tili, Markaziy bank).
3. Official books, PDF guides, and scholarly commentary articles from constitution.uz.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
import time
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag
from pypdf import PdfReader

ROOT = pathlib.Path(r"d:\model10101")
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
LIBRARY_DIR = ROOT / "data" / "legal_library"
BOOKS_DIR = ROOT / "data" / "books"

for d in (RAW_DIR, PROCESSED_DIR, LIBRARY_DIR, BOOKS_DIR):
    d.mkdir(parents=True, exist_ok=True)

SUPERSCRIPT_MAP = {
    "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
    "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
    "-": "⁻",
}

CORE_LAWS: list[tuple[str, str, str]] = [
    ("-6449033", "orq_837_konstitutsiya_togrisida_2023", "O'zbekiston Respublikasi Konstitutsiyasi to'g'risida Konstitutsiyaviy Qonun (O'RQ-837, o'tish qoidalari)"),
    ("-8323797", "orq_1158_maxsus_huquqiy_rejim_2026", "Toshkent xalqaro moliya markazi to'g'risida Konstitutsiyaviy Qonun (O'RQ-1158, 13.07.2026)"),
    ("-7172667", "orq_982_vazirlar_mahkamasi_2024", "O'zbekiston Respublikasi Vazirlar Mahkamasi to'g'risida Konstitutsiyaviy Qonun (O'RQ-982)"),
    ("-5391934", "orq_687_konstitutsiyaviy_sud", "O'zbekiston Respublikasining Konstitutsiyaviy sudi to'g'risida Konstitutsiyaviy Qonun (O'RQ-687)"),
    ("-51799", "qonunchilik_palatasi_konst_qonun", "O'zbekiston Respublikasi Oliy Majlisining Qonunchilik palatasi to'g'risida Konstitutsiyaviy Qonun"),
    ("-436914", "senat_konst_qonun", "O'zbekiston Respublikasi Oliy Majlisining Senati to'g'risida Konstitutsiyaviy Qonun"),
    ("-5774840", "orq_737_favqulodda_holat", "Favqulodda holat to'g'risida Konstitutsiyaviy Qonun (O'RQ-737)"),
    ("-81253", "referendum_togrisida_qonun", "O'zbekiston Respublikasining referendumi to'g'risida Qonun"),
    ("-4386848", "saylov_kodeksi", "O'zbekiston Respublikasining Saylov kodeksi"),
    ("-5534923", "sudlar_togrisida_qonun", "Sudlar to'g'risida Qonun"),
    ("-3153668", "sudyalar_oliy_kengashi_qonun", "O'zbekiston Respublikasi Sudyalar oliy kengashi to'g'risida Qonun"),
    ("-106197", "prokuratura_togrisida_qonun", "Prokuratura to'g'risida Qonun"),
    ("-7223219", "ombudsman_togrisida_qonun", "Oliy Majlisning Inson huquqlari bo'yicha vakili (ombudsman) to'g'risida Qonun"),
    ("-4761984", "fuqarolik_togrisida_qonun", "O'zbekiston Respublikasining fuqaroligi to'g'risida Qonun"),
    ("-5491534", "vijdon_erkinligi_qonun", "Vijdon erkinligi va diniy tashkilotlar to'g'risida Qonun"),
    ("-5378966", "normativ_huquqiy_hujjatlar_qonun", "Normativ-huquqiy hujjatlar to'g'risida Qonun"),
    ("-2929477", "parlament_nazorati_qonun", "Parlament nazorati to'g'risida Qonun"),
    ("-3679092", "jamoatchilik_nazorati_qonun", "Jamoatchilik nazorati to'g'risida Qonun"),
    ("-4973063", "mamuriy_hududiy_tuzilish_qonun", "O'zbekiston Respublikasining ma'muriy-hududiy tuzilishi to'g'risida Qonun"),
    ("-121051", "davlat_tili_haqida_qonun", "Davlat tili haqida Qonun"),
    ("-4590452", "markaziy_bank_togrisida_qonun", "O'zbekiston Respublikasining Markaziy banki to'g'risida Qonun"),
    ("-2156899", "mahalla_ozini_ozi_boshqarish_qonun", "Fuqarolarning o'zini o'zi boshqarish organlari to'g'risida Qonun"),
    ("-6523654", "oliy_sud_plenum_16_konstitutsiya_sharh_2023", "Oliy sud Plenumining 16-sonli qarori: Konstitutsiya normalarini to'g'ridan-to'g'ri qo'llash (rasmiy sud sharhi)"),
    ("-54503", "advokatura_togrisida_qonun", "Advokatura to'g'risida Qonun"),
    ("-20596", "konstitutsiya_1992_eski_tahrir_arxiv", "1992-yilgi Eski Tahrirdagi Konstitutsiya (faqat 1992-vs-2026 qiyosiy nazorat va gallyutsinatsiya filtri uchun)"),
]


def convert_superscripts(tag: Tag) -> None:
    for sup in tag.find_all("sup"):
        raw = sup.get_text(strip=True)
        converted = "".join(SUPERSCRIPT_MAP.get(ch, f"^{ch}") for ch in raw)
        sup.replace_with(converted)


def clean_elem_text(elem: Tag) -> str:
    # Work on a shallow copy concept by removing toolbar children first
    for toolbar in elem.select(".lx_elem2, .lx_elem3"):
        toolbar.decompose()
    convert_superscripts(elem)
    txt = elem.get_text(" ", strip=True)
    txt = re.sub(r"\s+", " ", txt).strip()
    # Collapse space between base number/word and superscript (e.g. "24 ¹)" -> "24¹)")
    txt = re.sub(r"(\w)\s+([⁰¹²³⁴⁵⁶⁷⁸⁹]+)", r"\1\2", txt)
    txt = re.sub(r"([⁰¹²³⁴⁵⁶⁷⁸⁹]+)\s+\)", r"\1)", txt)
    # Fix spacing before punctuation introduced by <a> tags
    txt = re.sub(r"\s+([,.;:!?])", r"\1", txt)
    return txt


def fetch_cached(client: httpx.Client, url: str, cache_file: pathlib.Path) -> str:
    if cache_file.exists() and cache_file.stat().st_size > 5000:
        return cache_file.read_text(encoding="utf-8", errors="ignore")
    resp = client.get(url)
    resp.raise_for_status()
    cache_file.write_text(resp.text, encoding="utf-8")
    return resp.text


def parse_constitution_html(html: str, doc_id: str = "-6445145") -> dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")

    sections: list[dict[str, Any]] = []
    chapters: list[dict[str, Any]] = []
    articles: list[dict[str, Any]] = []
    preamble_paragraphs: list[str] = []
    publication_origin = ""

    cur_section: dict[str, Any] | None = None
    cur_chapter: dict[str, Any] | None = None
    cur_article: dict[str, Any] | None = None
    cur_list_header: str | None = None
    cur_part_idx: int = 0

    body_elems = soup.select(
        "div.TEXT_HEADER_DEFAULT.lx_elem, "
        "div.CLAUSE_DEFAULT.lx_elem, "
        "div.ACT_TEXT.lx_elem, "
        "div.CHANGES_ORIGINS, "
        "div.COMMENT, "
        "div.INDEXES_ON_REF, "
        "div.PUBLICATION_ORIGIN"
    )

    section_order = 0
    chapter_order = 0

    for el in body_elems:
        classes = set(el.get("class") or [])

        if "PUBLICATION_ORIGIN" in classes:
            publication_origin = clean_elem_text(el)
            continue

        if "CHANGES_ORIGINS" in classes:
            note = clean_elem_text(el)
            if cur_article is not None and note:
                cur_article["amendments"].append(note)
                if cur_article["raw_blocks"]:
                    cur_article["raw_blocks"][-1]["amendment_note"] = note
            continue

        if "COMMENT" in classes:
            # Extract linked lex.uz docs before cleaning
            linked_docs = sorted(
                {
                    m
                    for m in re.findall(r'/docs/(-?[0-9]+)', str(el))
                    if m not in ("-6445145", "6445145")
                }
            )
            comment_txt = clean_elem_text(el)
            comment_txt = re.sub(r"^LexUZ sharhi\s*", "", comment_txt).strip()
            if cur_article is not None and comment_txt:
                cur_article["lexuz_commentaries"].append(
                    {"text": comment_txt, "linked_doc_ids": linked_docs}
                )
            continue

        if "INDEXES_ON_REF" in classes:
            okoz_txt = clean_elem_text(el)
            if cur_article is not None and okoz_txt:
                cur_article["okoz_topics"].append(okoz_txt)
            continue

        if "TEXT_HEADER_DEFAULT" in classes:
            hdr = clean_elem_text(el)
            # Match Section (BO'LIM / БЎЛИМ)
            if re.search(r"\b(BOʻLIM|BO'LIM|BO‘LIM|БЎЛИМ)\b", hdr, flags=re.I):
                section_order += 1
                parts = re.split(r"\.\s*", hdr, maxsplit=1)
                roman_t = parts[0].strip()
                sec_title = parts[1].strip() if len(parts) > 1 else hdr
                cur_section = {
                    "section_number": section_order,
                    "roman_title": roman_t,
                    "title": sec_title,
                    "full_header": hdr,
                }
                cur_chapter = None
                sections.append(cur_section)
            elif re.search(r"\b(bob|боб)\b", hdr, flags=re.I):
                chapter_order += 1
                m_ch = re.match(r"^([IVXLCDM]+)\s*(?:bob|боб)\.?\s*(.*)$", hdr, flags=re.I)
                roman_ch = f"{m_ch.group(1)} bob" if m_ch else f"{chapter_order}-bob"
                ch_title = m_ch.group(2).strip() if m_ch else hdr
                cur_chapter = {
                    "chapter_number": chapter_order,
                    "section_number": cur_section["section_number"] if cur_section else 1,
                    "roman_title": roman_ch,
                    "title": ch_title,
                    "full_header": hdr,
                }
                chapters.append(cur_chapter)
            continue

        if "CLAUSE_DEFAULT" in classes:
            cl_txt = clean_elem_text(el)
            m_art = re.match(r"^(\d+)\s*-\s*(?:modda|модда)\.?\s*(.*)$", cl_txt, flags=re.I)
            if m_art:
                art_num = int(m_art.group(1))
                extra_inline = m_art.group(2).strip()
                # Extract internal cross-references
                cur_article = {
                    "article_number": art_num,
                    "section_number": cur_section["section_number"] if cur_section else 1,
                    "section_title": cur_section["full_header"] if cur_section else "",
                    "chapter_number": cur_chapter["chapter_number"] if cur_chapter else None,
                    "chapter_title": cur_chapter["full_header"] if cur_chapter else (f"{cur_section['full_header']} (bobga bo'linmagan)" if cur_section else ""),
                    "raw_blocks": [],
                    "parts": [],
                    "full_text": "",
                    "amendments": [],
                    "lexuz_commentaries": [],
                    "okoz_topics": [],
                    "cross_ref_articles": [],
                }
                articles.append(cur_article)
                cur_list_header = None
                cur_part_idx = 0
                if extra_inline:
                    cur_part_idx = 1
                    cur_article["raw_blocks"].append(
                        {
                            "part_number": 1,
                            "band": "",
                            "text": extra_inline,
                            "parent_header": "",
                            "amendment_note": "",
                        }
                    )
            continue

        if "ACT_TEXT" in classes:
            # Capture internal cross-reference links to other clauses in -6445145
            raw_html_str = str(el)
            txt = clean_elem_text(el)
            if not txt:
                continue

            if cur_article is None:
                if cur_section is None:
                    preamble_paragraphs.append(txt)
                continue

            # Find internal article cross-references mentioned in text (e.g. "1-moddasining", "58-moddasi")
            for ref_m in re.findall(r"\b(\d{1,3})\s*-\s*(?:modda|модда)", txt, flags=re.I):
                rn = int(ref_m)
                if 1 <= rn <= 155 and rn != cur_article["article_number"]:
                    if rn not in cur_article["cross_ref_articles"]:
                        cur_article["cross_ref_articles"].append(rn)

            # Check if this ACT_TEXT is a numbered band under a colon-header: e.g. "1) ...", "24¹) ..."
            m_band = re.match(r"^(\d+[⁰¹²³⁴⁵⁶⁷⁸⁹]*)\)\s*(.+)$", txt)
            if m_band and cur_list_header is not None:
                band_num = m_band.group(1)
                cur_article["raw_blocks"].append(
                    {
                        "part_number": cur_part_idx,
                        "band": band_num,
                        "text": txt,
                        "parent_header": cur_list_header,
                        "amendment_note": "",
                    }
                )
            else:
                cur_part_idx += 1
                if txt.endswith(":"):
                    cur_list_header = txt
                else:
                    cur_list_header = None
                cur_article["raw_blocks"].append(
                    {
                        "part_number": cur_part_idx,
                        "band": "",
                        "text": txt,
                        "parent_header": "",
                        "amendment_note": "",
                    }
                )

    # Assemble structured parts and contextual_text for each article
    for art in articles:
        grouped_parts: dict[int, dict[str, Any]] = {}
        full_lines: list[str] = []
        for blk in art["raw_blocks"]:
            pnum = blk["part_number"]
            full_lines.append(blk["text"])
            if pnum not in grouped_parts:
                grouped_parts[pnum] = {
                    "part_number": pnum,
                    "header_or_text": blk["text"] if not blk["band"] else blk["parent_header"],
                    "bands": [],
                    "combined_text": blk["text"],
                }
            else:
                grouped_parts[pnum]["combined_text"] += "\n" + blk["text"]

            if blk["band"]:
                contextual = (
                    f"[{art['section_title']} | {art['chapter_title']} | "
                    f"{art['article_number']}-modda, {pnum}-qism, {blk['band']}-band | "
                    f"{blk['parent_header']}] {blk['text']}"
                )
                grouped_parts[pnum]["bands"].append(
                    {
                        "band": blk["band"],
                        "text": blk["text"],
                        "contextual_text": contextual,
                        "amendment_note": blk["amendment_note"],
                    }
                )
            else:
                grouped_parts[pnum]["contextual_text"] = (
                    f"[{art['section_title']} | {art['chapter_title']} | "
                    f"{art['article_number']}-modda, {pnum}-qism] {blk['text']}"
                )
                if blk["amendment_note"]:
                    grouped_parts[pnum]["amendment_note"] = blk["amendment_note"]

        art["parts"] = list(grouped_parts.values())
        art["part_count"] = len(art["parts"])
        art["full_text"] = "\n".join(full_lines)
        del art["raw_blocks"]

    # Enrich sections & chapters with article ranges
    for ch in chapters:
        ch_arts = [a["article_number"] for a in articles if a["chapter_number"] == ch["chapter_number"]]
        ch["start_article"] = min(ch_arts) if ch_arts else 0
        ch["end_article"] = max(ch_arts) if ch_arts else 0
        ch["article_count"] = len(ch_arts)

    for sec in sections:
        sec_chs = [c for c in chapters if c["section_number"] == sec["section_number"]]
        sec_arts = [a["article_number"] for a in articles if a["section_number"] == sec["section_number"]]
        sec["chapter_count"] = len(sec_chs)
        sec["start_article"] = min(sec_arts) if sec_arts else 0
        sec["end_article"] = max(sec_arts) if sec_arts else 0
        sec["article_count"] = len(sec_arts)

    raw_bytes = json.dumps(articles, ensure_ascii=False, sort_keys=True).encode("utf-8")
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()

    return {
        "doc_id": doc_id,
        "source_url": f"https://lex.uz/docs/{doc_id}",
        "publication_origin": publication_origin,
        "edition_effective_date": "2026-07-25",
        "latest_amendment_law": "O'RQ-1158 (2026-yil 13-iyul)",
        "sha256": sha256_hex,
        "stats": {
            "sections": len(sections),
            "chapters": len(chapters),
            "articles": len(articles),
            "amended_articles_2026": [a["article_number"] for a in articles if a["amendments"]],
            "commentaries_count": sum(len(a["lexuz_commentaries"]) for a in articles),
        },
        "preamble": "\n".join(preamble_paragraphs),
        "sections": sections,
        "chapters": chapters,
        "articles": articles,
    }


def parse_generic_lex_law(html: str, doc_id: str, slug: str, description: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")
    import sys as _sys

    if str(ROOT / "backend") not in _sys.path:
        _sys.path.insert(0, str(ROOT / "backend"))
    from app.core.text_uz import contains_cyrillic, cyrillic_to_latin

    def _to_lat(s: str) -> str:
        return cyrillic_to_latin(s) if contains_cyrillic(s) else s

    title_el = soup.select_one("div.ACT_TITLE.lx_elem")
    title = _to_lat(clean_elem_text(title_el)) if title_el else description

    clauses: list[dict[str, Any]] = []
    cur_clause: dict[str, Any] = {"header": "Muqaddima / Umumiy", "paragraphs": []}

    for el in soup.select("div.CLAUSE_DEFAULT.lx_elem, div.ACT_TEXT.lx_elem"):
        classes = set(el.get("class") or [])
        txt = _to_lat(clean_elem_text(el))
        if not txt:
            continue
        if "CLAUSE_DEFAULT" in classes:
            if cur_clause["paragraphs"]:
                clauses.append(cur_clause)
            cur_clause = {"header": txt, "paragraphs": []}
        elif "ACT_TEXT" in classes:
            cur_clause["paragraphs"].append(txt)

    if cur_clause["paragraphs"]:
        clauses.append(cur_clause)

    # Supreme Court Plenums & resolutions omit CLAUSE_DEFAULT and use numbered points ("1. ...", "2. ...")
    if len(clauses) <= 2 and sum(len(c["paragraphs"]) for c in clauses) >= 6:
        all_paras = [p for c in clauses for p in c["paragraphs"]]
        numbered_clauses: list[dict[str, Any]] = []
        cur_num: dict[str, Any] = {"header": "Kirish va umumiy qoida", "paragraphs": []}
        for p in all_paras:
            m_pt = re.match(r"^(\d{1,2}(?:\.\d{1,2})?)\.\s+(.+)$", p)
            if m_pt and int(m_pt.group(1).split(".")[0]) <= 60:
                if cur_num["paragraphs"]:
                    numbered_clauses.append(cur_num)
                cur_num = {"header": f"{m_pt.group(1)}-band", "paragraphs": [p]}
            else:
                cur_num["paragraphs"].append(p)
        if cur_num["paragraphs"]:
            numbered_clauses.append(cur_num)
        if len(numbered_clauses) >= 4:
            clauses = numbered_clauses

    return {
        "doc_id": doc_id,
        "slug": slug,
        "title": title,
        "description": description,
        "source_url": f"https://lex.uz/uz/docs/{doc_id}",
        "clause_count": len(clauses),
        "clauses": clauses,
    }


def harvest_constitution_uz(client: httpx.Client) -> dict[str, Any]:
    results: dict[str, Any] = {"pdfs": [], "pages": [], "articles": []}

    # 1. Official PDFs
    pdf_urls = [
        ("constitution_oz_official.pdf", "https://constitution.uz/uploads/constitution_oz.pdf"),
        ("constitution_book_edition.pdf", "https://constitution.uz/uploads/2b062e83-6610-f584-3be7-de12d5b23c32.pdf"),
    ]
    for fname, url in pdf_urls:
        try:
            pdf_path = RAW_DIR / fname
            if not pdf_path.exists() or pdf_path.stat().st_size < 10000:
                r = client.get(url)
                if r.status_code == 200 and len(r.content) > 10000:
                    pdf_path.write_bytes(r.content)
            if pdf_path.exists():
                reader = PdfReader(str(pdf_path))
                pages_txt = [p.extract_text() or "" for p in reader.pages]
                results["pdfs"].append(
                    {
                        "filename": fname,
                        "url": url,
                        "page_count": len(reader.pages),
                        "char_count": sum(len(x) for x in pages_txt),
                    }
                )
                (BOOKS_DIR / f"{pdf_path.stem}.txt").write_text(
                    "\n\n--- PAGE ---\n\n".join(pages_txt), encoding="utf-8"
                )
        except Exception as exc:
            print(f"  [warn] PDF {fname}: {exc}")

    # 2. Thematic & Facts pages
    page_paths = [
        "/oz/pages/about",
        "/oz/pages/humanRights",
        "/oz/pages/symbols",
        "/oz/pages/bolalar_uchun_konstitutsiya",
        "/oz/list/interestingFacts",
        "/oz/list/articles",
    ]
    article_links: set[str] = set()
    for p in page_paths:
        try:
            r = client.get(f"https://constitution.uz{p}")
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.text, "lxml")
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if "/oz/view/" in href or "/oz/articles/" in href or "/oz/news/" in href:
                    article_links.add(href if href.startswith("http") else f"https://constitution.uz{href}")
            for tag in soup.select("script, style, nav, header, footer"):
                tag.decompose()
            body_txt = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
            results["pages"].append({"path": p, "text": body_txt[:25000]})
        except Exception as exc:
            print(f"  [warn] Page {p}: {exc}")

    for link in sorted(article_links)[:25]:
        try:
            r = client.get(link)
            if r.status_code == 200:
                soup = BeautifulSoup(r.text, "lxml")
                h1 = soup.find(["h1", "h2"])
                title = h1.get_text(" ", strip=True) if h1 else link
                for tag in soup.select("script, style, nav, header, footer"):
                    tag.decompose()
                txt = re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()
                results["articles"].append({"url": link, "title": title, "text": txt[:20000]})
        except Exception:
            pass

    return results


def export_markdown_book(const_data: dict[str, Any], out_path: pathlib.Path) -> None:
    lines: list[str] = [
        "# O‘ZBEKISTON RESPUBLIKASI KONSTITUTSIYASI (2026-yil amaldagi rasmiy sharhli to‘plam)",
        "",
        f"- **Rasmiy manba:** {const_data['source_url']}",
        f"- **Nashr asosi:** {const_data['publication_origin']}",
        f"- **SHA-256 nazorat muhri:** `{const_data['sha256']}`",
        "",
        "## MUQADDIMA",
        "",
        const_data["preamble"],
        "",
    ]
    art_by_ch: dict[int, list[dict[str, Any]]] = {}
    for a in const_data["articles"]:
        art_by_ch.setdefault(a["chapter_number"], []).append(a)

    ch_by_sec: dict[int, list[dict[str, Any]]] = {}
    for c in const_data["chapters"]:
        ch_by_sec.setdefault(c["section_number"], []).append(c)

    for sec in const_data["sections"]:
        lines.append(f"## {sec['full_header']} ({sec['start_article']}–{sec['end_article']}-moddalar)")
        lines.append("")
        for ch in ch_by_sec.get(sec["section_number"], []):
            lines.append(f"### {ch['full_header']} ({ch['start_article']}–{ch['end_article']}-moddalar)")
            lines.append("")
            for art in art_by_ch.get(ch["chapter_number"], []):
                lines.append(f"#### {art['article_number']}-modda")
                lines.append(art["full_text"])
                for am in art["amendments"]:
                    lines.append(f"> **Qonunchilik o‘zgarishi:** {am}")
                for cm in art["lexuz_commentaries"]:
                    lines.append(f"> *LexUZ sharhi:* {cm['text']}")
                lines.append("")
        # Articles directly under a section without a chapter (e.g., Oltinchi bo'lim: 154-155-moddalar)
        for art in [a for a in const_data["articles"] if a["section_number"] == sec["section_number"] and a["chapter_number"] is None]:
            lines.append(f"#### {art['article_number']}-modda")
            lines.append(art["full_text"])
            for am in art["amendments"]:
                lines.append(f"> **Qonunchilik o‘zgarishi:** {am}")
            for cm in art["lexuz_commentaries"]:
                lines.append(f"> *LexUZ sharhi:* {cm['text']}")
            lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) KonstitutsiyaAI/1.0"}
    with httpx.Client(timeout=35.0, follow_redirects=True, headers=headers) as client:
        print("1) Parsing 2026 Official Constitution (Latin -6445145)...")
        latin_html = fetch_cached(client, "https://lex.uz/docs/-6445145", RAW_DIR / "lex_6445145_2026.html")
        const_latin = parse_constitution_html(latin_html, "-6445145")

        # Strict assertions
        assert const_latin["stats"]["sections"] == 6, f"Expected 6 sections, got {const_latin['stats']['sections']}"
        assert const_latin["stats"]["chapters"] == 27, f"Expected 27 chapters, got {const_latin['stats']['chapters']}"
        assert const_latin["stats"]["articles"] == 155, f"Expected 155 articles, got {const_latin['stats']['articles']}"
        art_map = {a["article_number"]: a for a in const_latin["articles"]}
        assert "maxsus huquqiy rejim" in art_map[15]["full_text"].lower(), "Missing 2026 O'RQ-1158 Art.15 update!"
        assert "24¹)" in art_map[109]["full_text"], "Missing 2026 O'RQ-1158 Art.109 band 24¹!"
        assert art_map[131]["part_count"] >= 2, "Missing 2026 O'RQ-1158 Art.131 part 2!"

        (PROCESSED_DIR / "konstitutsiya_2026.json").write_text(
            json.dumps(const_latin, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        export_markdown_book(const_latin, BOOKS_DIR / "ozbekiston_konstitutsiyasi_2026_rasmiy_sharhli.md")
        print("   Stats:", json.dumps(const_latin["stats"], ensure_ascii=False))

        print("2) Downloading & parsing 2026 Official Constitution (Cyrillic 6445145)...")
        cyr_html = fetch_cached(client, "https://lex.uz/docs/6445145", RAW_DIR / "lex_6445145_2026_kirill.html")
        const_cyr = parse_constitution_html(cyr_html, "6445145")
        (PROCESSED_DIR / "konstitutsiya_2026_kirill.json").write_text(
            json.dumps(const_cyr, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"   Cyrillic articles parsed: {const_cyr['stats']['articles']}")

        print(f"3) Downloading {len(CORE_LAWS)} Core Constitutional & Organic Laws from lex.uz...")
        manifest: list[dict[str, Any]] = []
        for doc_id, slug, desc in CORE_LAWS:
            try:
                raw_file = RAW_DIR / f"lex_{doc_id.lstrip('-')}.html"
                law_html = fetch_cached(client, f"https://lex.uz/docs/{doc_id}", raw_file)
                parsed_law = parse_generic_lex_law(law_html, doc_id, slug, desc)
                out_json = LIBRARY_DIR / f"{slug}.json"
                out_json.write_text(json.dumps(parsed_law, ensure_ascii=False, indent=2), encoding="utf-8")
                manifest.append(
                    {
                        "doc_id": doc_id,
                        "slug": slug,
                        "title": parsed_law["title"],
                        "clause_count": parsed_law["clause_count"],
                        "file": f"data/legal_library/{slug}.json",
                    }
                )
                print(f"   [OK] {doc_id} -> {slug} ({parsed_law['clause_count']} modda/bo'lim)")
                time.sleep(0.15)
            except Exception as exc:
                print(f"   [WARN] Failed {doc_id} ({slug}): {exc}")

        (LIBRARY_DIR / "manifest.json").write_text(
            json.dumps({"total_laws": len(manifest), "laws": manifest}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        print("4) Harvesting official constitution.uz books, PDFs, and commentary guides...")
        guides = harvest_constitution_uz(client)
        (BOOKS_DIR / "constitution_uz_commentary_and_guides.json").write_text(
            json.dumps(guides, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            f"   PDFs: {len(guides['pdfs'])}, Thematic Pages: {len(guides['pages'])}, "
            f"Commentary Articles: {len(guides['articles'])}"
        )


if __name__ == "__main__":
    main()
