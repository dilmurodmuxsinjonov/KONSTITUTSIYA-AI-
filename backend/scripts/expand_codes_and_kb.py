"""Downloads and parses 11 core Uzbekistan Codes & Citizen Protection Laws from lex.uz
into data/legal_library/ and updates data/legal_library/manifest.json.
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
from typing import Any

import httpx

ROOT = pathlib.Path(r"d:\model10101")
sys.path.insert(0, str(ROOT / "backend" / "scripts"))

from prepare_all_sources import RAW_DIR, LIBRARY_DIR, fetch_cached, parse_generic_lex_law  # noqa: E402

ADDITIONAL_CODES_AND_LAWS: list[tuple[str, str, str]] = [
    ("-111460", "jinoyat_protsessual_kodeksi", "O'zbekiston Respublikasining Jinoyat-protsessual kodeksi (JPK)"),
    ("-111189", "fuqarolik_kodeksi_1_qism", "O'zbekiston Respublikasining Fuqarolik kodeksi (1-qism)"),
    ("-180552", "fuqarolik_kodeksi_2_qism", "O'zbekiston Respublikasining Fuqarolik kodeksi (2-qism)"),
    ("-111453", "jinoyat_kodeksi", "O'zbekiston Respublikasining Jinoyat kodeksi (JK)"),
    ("-97664", "mamuriy_javobgarlik_kodeksi", "O'zbekiston Respublikasining Ma'muriy javobgarlik to'g'risidagi kodeksi (MJTK)"),
    ("-6257288", "mehnat_kodeksi_2022", "O'zbekiston Respublikasining Mehnat kodeksi (Yangi tahrir)"),
    ("-104720", "oila_kodeksi", "O'zbekiston Respublikasining Oila kodeksi"),
    ("-4704", "istemolchilar_huquqlari_qonun", "Iste'molchilarning huquqlarini himoya qilish to'g'risida Qonun"),
    ("-3027843", "ichki_ishlar_organlari_qonun", "Ichki ishlar organlari to'g'risida Qonun (O'RQ-407)"),
    ("-2509996", "murojaatlar_togrisida_qonun", "Jismoniy va yuridik shaxslarning murojaatlari to'g'risida Qonun (O'RQ-378)"),
    ("-4396419", "shaxsga_doir_malumotlar_qonun", "Shaxsga doir ma'lumotlar to'g'risida Qonun (O'RQ-547)"),
]


def main() -> None:
    manifest_path = LIBRARY_DIR / "manifest.json"
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    by_slug = {item["slug"]: item for item in manifest.get("laws", [])}

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) KonstitutsiyaAIChallenge/2026",
        "Accept-Language": "uz,ru;q=0.9,en;q=0.8",
    }

    with httpx.Client(headers=headers, timeout=45.0, follow_redirects=True) as client:
        for doc_id, slug, desc in ADDITIONAL_CODES_AND_LAWS:
            clean_id = doc_id.lstrip("-")
            raw_path = RAW_DIR / f"lex_{clean_id}.html"
            url = f"https://lex.uz/docs/{doc_id}"
            print(f"Fetching {slug} ({url}) ...", flush=True)
            html = fetch_cached(client, url, raw_path)
            parsed = parse_generic_lex_law(html, doc_id, slug, desc)
            out_path = LIBRARY_DIR / f"{slug}.json"
            out_path.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")

            entry = {
                "doc_id": doc_id,
                "slug": slug,
                "title": parsed["title"],
                "clause_count": parsed["clause_count"],
                "file": f"data/legal_library/{slug}.json",
            }
            by_slug[slug] = entry
            print(f"  -> {parsed['clause_count']} clauses ({out_path.stat().st_size // 1024} KB)", flush=True)
            time.sleep(0.25)

    ordered_laws = list(by_slug.values())
    manifest["total_laws"] = len(ordered_laws)
    manifest["laws"] = ordered_laws
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Updated manifest: {manifest['total_laws']} total laws/codes.")


if __name__ == "__main__":
    main()
