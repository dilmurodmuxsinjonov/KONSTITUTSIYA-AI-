"""Downloads and parses expanded official Uzbekistan Codes, Citizen Laws, and Supreme Court Plenums
from https://lex.uz/uz/docs/ into data/legal_library/, re-parses Plenums cleanly, and updates manifest.json.
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
from typing import Any

import httpx

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "scripts"))

from prepare_all_sources import LIBRARY_DIR, RAW_DIR, fetch_cached, parse_generic_lex_law  # noqa: E402

V3_DOCUMENTS: list[tuple[str, str, str]] = [
    # Major Missing Uzbekistan Codes (10 Codes)
    ("-4674902", "soliq_kodeksi", "O'zbekiston Respublikasining Soliq kodeksi"),
    ("-3517337", "fuqarolik_protsessual_kodeksi", "O'zbekiston Respublikasining Fuqarolik protsessual kodeksi (FPK)"),
    ("-3523891", "iqtisodiy_protsessual_kodeksi", "O'zbekiston Respublikasining Iqtisodiy protsessual kodeksi (IPK)"),
    ("-3527353", "mamuriy_sud_ishlari_kodeksi", "O'zbekiston Respublikasining Ma'muriy sud ishlarini yuritish to'g'risidagi kodeksi (MSIYuTK)"),
    ("-163629", "jinoyat_ijroiya_kodeksi", "O'zbekiston Respublikasining Jinoyat-ijroiya kodeksi (JIK)"),
    ("-106136", "uy_joy_kodeksi", "O'zbekiston Respublikasining Uy-joy kodeksi"),
    ("-152653", "yer_kodeksi", "O'zbekiston Respublikasining Yer kodeksi"),
    ("-5307951", "shaharsozlik_kodeksi", "O'zbekiston Respublikasining Shaharsozlik kodeksi"),
    ("-2304138", "budjet_kodeksi", "O'zbekiston Respublikasining Budjet kodeksi"),
    ("-2876354", "bojxona_kodeksi", "O'zbekiston Respublikasining Bojxona kodeksi"),
    # Citizen, Constitutional Rights & Public Safety Laws (16 Laws)
    ("-3841957", "ekstremizmga_qarshi_qonun", "Ekstremizmga qarshi kurashish to'g'risida Qonun"),
    ("-1297315", "bola_huquqlari_qonun", "Bola huquqlarining kafolatlari to'g'risida Qonun"),
    ("-4494709", "xotin_qizlar_himoyasi_qonun", "Xotin-qizlarni tazyiq va zo'ravonlikdan himoya qilish to'g'risida Qonun"),
    ("-112314", "pensiya_taminoti_qonun", "Fuqarolarning davlat pensiya ta'minoti to'g'risida Qonun"),
    ("-5013007", "talim_togrisida_qonun", "Ta'lim to'g'risida Qonun"),
    ("-5049511", "nogironligi_bolgan_shaxslar_qonun", "Nogironligi bo'lgan shaxslarning huquqlari to'g'risida Qonun"),
    ("-3088008", "korrupsiyaga_qarshi_qonun", "Korrupsiyaga qarshi kurashish to'g'risida Qonun"),
    ("-5055690", "aholi_bandligi_qonun", "Aholi bandligi to'g'risida Qonun"),
    ("-2387357", "huquqbuzarliklar_profilaktikasi_qonun", "Huquqbuzarliklar profilaktikasi to'g'risida Qonun"),
    ("-52268", "axborot_erkinligi_qonun", "Axborot erkinligi prinsiplari va kafolatlari to'g'risida Qonun"),
    ("-6087433", "yer_kompensatsiya_qonun", "Yer uchastkalarini kompensatsiya evaziga jamoat ehtiyojlari uchun olib qo'yish tartib-taomillari to'g'risida Qonun"),
    ("-26477", "sud_hujjatlari_ijrosi_qonun", "Sud hujjatlari va boshqa organlar hujjatlarini ijro etish to'g'risida Qonun"),
    ("-2006789", "tadbirkorlik_kafolatlari_qonun", "Tadbirkorlik faoliyati erkinligining kafolatlari to'g'risida Qonun"),
    ("-2307826", "vasiylik_homiylik_qonun", "Vasiylik va homiylik to'g'risida Qonun"),
    ("-3026246", "yoshlarga_oid_qonun", "Yoshlarga oid davlat siyosati to'g'risida Qonun"),
    ("-4680944", "davlat_boji_qonun", "Davlat boji to'g'risida Qonun"),
    # Supreme Court Plenums (4 new + re-parse #16 cleanly)
    ("-6523654", "oliy_sud_plenum_16_konstitutsiya_sharh_2023", "Oliy sud Plenumining 16-sonli qarori: Konstitutsiya normalarini to'g'ridan-to'g'ri qo'llash"),
    ("-1452371", "oliy_sud_plenum_uy_joy_nizolari", "Oliy sud Plenumining qarori: Uy-joy nizolari bo'yicha sud amaliyoti haqida"),
    ("-6684613", "oliy_sud_plenum_mehnat_shartnomasi_2023", "Oliy sud Plenumining 26-sonli qarori: Mehnat shartnomasini bekor qilish amaliyoti"),
    ("-1449509", "oliy_sud_plenum_manaviy_zarar", "Oliy sud Plenumining 7-sonli qarori: Ma'naviy zararni qoplash haqida"),
    ("-1453755", "oliy_sud_plenum_himoya_huquqi", "Oliy sud Plenumining 17-sonli qarori: Gumon qilinuvchi va ayblanuvchini himoya huquqi"),
]


def main() -> None:
    manifest_path = LIBRARY_DIR / "manifest.json"
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    by_slug: dict[str, dict[str, Any]] = {item["slug"]: item for item in manifest.get("laws", [])}

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) KonstitutsiyaAIChallenge/2026",
        "Accept-Language": "uz,ru;q=0.9,en;q=0.8",
    }

    with httpx.Client(headers=headers, timeout=45.0, follow_redirects=True) as client:
        for doc_id, slug, desc in V3_DOCUMENTS:
            clean_id = doc_id.lstrip("-")
            raw_path = RAW_DIR / f"lex_{clean_id}.html"
            # Fetch Uzbek Latin path so Cyrillic texts never sneak in un-normalized
            url = f"https://lex.uz/uz/docs/{doc_id}"
            print(f"Fetching {slug} ({url}) ...", flush=True)
            html = fetch_cached(client, url, raw_path)
            parsed = parse_generic_lex_law(html, doc_id, slug, desc)
            out_path = LIBRARY_DIR / f"{slug}.json"
            out_path.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")

            by_slug[slug] = {
                "doc_id": doc_id,
                "slug": slug,
                "title": parsed["title"],
                "clause_count": parsed["clause_count"],
                "file": f"data/legal_library/{slug}.json",
            }
            print(f"  -> {parsed['clause_count']} clauses ({out_path.stat().st_size // 1024} KB)", flush=True)
            time.sleep(0.15)

    ordered_laws = list(by_slug.values())
    manifest["total_laws"] = len(ordered_laws)
    manifest["laws"] = ordered_laws
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    total_clauses = sum(int(x.get("clause_count", 0)) for x in ordered_laws)
    print(f"Updated manifest: {manifest['total_laws']} total docs, {total_clauses} total clauses.")


if __name__ == "__main__":
    main()
