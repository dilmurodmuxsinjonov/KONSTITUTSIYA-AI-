# KONSTITUTSIYA AI CHALLENGE — Yuklangan Rasmiy Manbalar, Kitoblar va Modellar Katalogi

## 1. Asosiy Konstitutsiya Korpusi (2026-yil 25-iyul holati)
- [konstitutsiya_2026.json](file:///d:/model10101/data/processed/konstitutsiya_2026.json) — `lex.uz/docs/-6445145` dan olingan to‘liq Lotin tahriri: Muqaddima, 6 bo‘lim, 27 bob, 155 modda, qismlar va `Parent-Header Injection` bandlari, 141 ta rasmiy `LexUZ sharhi`, hamda **2026-yil 13-iyuldagi O‘RQ-1158-sonli Konstitutsiyaviy Qonun** kiritgan barcha o‘zgartishlar (`15, 109 [24 va 24¹-bandlar], 131, 134, 151`-moddalar).
- [konstitutsiya_2026_kirill.json](file:///d:/model10101/data/processed/konstitutsiya_2026_kirill.json) — `lex.uz/docs/6445145` rasmiy Kirill parallel tahriri (155 modda).
- [ozbekiston_konstitutsiyasi_2026_rasmiy_sharhli.md](file:///d:/model10101/data/books/ozbekiston_konstitutsiyasi_2026_rasmiy_sharhli.md) — Barcha moddalar, 2026-yil o‘zgartish eslatmalari va `LexUZ sharhlari` jamlangan to‘liq elektron kitob.

## 2. Rasmiy Kitoblar, PDF Qo‘llanmalar va Sud Sharhlari (`data/books/` & `data/legal_library/`)
- `data/books/constitution_oz_official.txt` va `constitution_book_edition.txt` — `constitution.uz` rasmiy PDF kitoblaridan ajratib olingan matnlar.
- `data/books/constitution_uz_commentary_and_guides.json` — `constitution.uz` tematik sahifalari (Inson huquqlari, Davlat ramzlari, Qiziqarli faktlar va sharhlar).
- `data/legal_library/oliy_sud_plenum_16_konstitutsiya_sharh_2023.json` — **O‘zbekiston Respublikasi Oliy sudi Plenumining 2023-yil 23-iyundagi 16-sonli qarori** (*Konstitutsiya normalarini to‘g‘ridan-to‘g‘ri qo‘llash bo‘yicha oliy sud sharhi*).
- `data/legal_library/manifest.json` — 25 ta Konstitutsiyaviy va asosiy qonunlar kutubxonasi (`O‘RQ-837`, `O‘RQ-1158`, `O‘RQ-982`, `O‘RQ-687`, `O‘RQ-737`, Qonunchilik palatasi, Senat, Referendum, Saylov kodeksi, Sudlar, Sudyalar oliy kengashi, Prokuratura, Advokatura, Ombudsman, Fuqarolik, Vijdon erkinligi, Parlament nazorati, Jamoatchilik nazorati, Markaziy bank, Mahalla va 1992-yil qiyosiy arxivi).

## 3. Boyitilgan Intellektual Matritsalar (`data/enriched/`)
- `constitutional_facts_matrix.json` — Barcha yosh, muddat, son, kvorum (`2/3`, `48 soat`, `7 yil`, `65 senator`, `100 ming saylovchi`) va 2026 `O‘RQ-1158` qoidalari jadvali.
- `situational_concepts_uz.json` — 9 ta rasmiy yo‘nalish bo‘yicha hayotiy kazus va sinonimlar xaritasi.
- `legacy_traps_1992.json` — 1992-yilgi eski Konstitutsiya gallyutsinatsiyalariga qarshi qalqon.
- `few_shot_exemplars.json` — Avtoregressiv `<tahlil> -> <javob>` formatidagi namunaviy javoblar.

## 4. Lokal Oflayn AI Modellari (`Ollama` + `models/`)
- `konstitutsiya-uz:8b` (`qwen3:8b` + `Modelfile.8b`, `temp=0.05`) — GPU (RTX 4060 8GB VRAM) uchun asosiy chempion model.
- `konstitutsiya-uz:4b` (`qwen3:4b` + `Modelfile.4b`, `temp=0.05`) — Kichik GPU va CPU-only kompyuterlar uchun tezkor zaxira model.
- `models/bge-m3/` (`BAAI/bge-m3`, 1024-dim) — O‘zbek tili (Lotin/Kirill) uchun oflayn ko‘p tilli semantik embedding modeli.
