# ChatGPT Arxitektura Muhokamasi va Kelishilgan Rubrika (`V2-Lite`)

**Model:** `konstitutsiya-uz-ft:2b-q6` (8GB RTX 4060, 100% oflayn, ~107 tok/s, `num_ctx=6144`)

## 1. Kelishilgan V2-Lite Arxitekturasi
1. **Format saqlanadi:** `2b-q6` ning QLoRA `<tahlil>...</tahlil><javob>...</javob>` formati saqlanadi (majburiy JSON Schema hozircha kiritilmaydi); `<tahlil>` qisqa IRAC asoslash, `<javob>` esa foydalanuvchiga aniq, takrorsiz bayon bo‘ladi.
2. **Birinchi ustuvorlik — Issue-Aware Context Builder:**
   - `Legal Issue Planner`: murakkab savollarni 1–6 huquqiy masalaga bo‘lish (oddiy `max_clauses=2` o‘rniga adaptiv).
   - `Per-Issue Hybrid Retrieval`: har bir masala bo‘yicha alohida retrieval (2–4 ta modda), global `top_k=5` cheklovini olib tashlab murakkab kazuslarda 6–12 ta noyob moddani yig‘ish, IRAC skeleti (`I01 -> [E01: X-modda] ...`) bilan berish.
   - `Pool C (QA Bank)` izolyatsiyasi: QA javob matni generativ kontekstga kiritilmaydi; faqat deduplikatsiya qilingan modda RRF signali (`qa_weight=0.25`) sifatida ishlatiladi.
   - Adaptiv `num_predict`: oddiy savollarda `384–768`, murakkab kazuslarda `1000–1200` (Mode B — *Enriched Single Pass*, javob vaqti maqsadi `<= 15–20s`).
3. **Ikkinchi ustuvorlik — Strict Verifier + Targeted Repair:**
   - Nafaqat `cited_articles` ro‘yxatini, balki **javob matnining o‘zini** tekshirish (`allowed_refs` — hujjat + modda juftligi bo‘yicha).
   - Kontekstda bo‘lmagan modda raqami matnda uchrasa, bo‘sh ro‘yxat bandi (`**5.`) qolsa yoki format uzilsa `needs_repair=True` berib, maqsadli bitta tuzatish (`Targeted Repair`) o‘tkazish; tuzatishdan keyin ham qolsa, asoslanmagan iqtibosni olib tashlash.

## 2. Kelishilgan Baholash Rubrikasi

### Yakuniy 3 darajali baho (10-savollik raundlar uchun)
- **`To‘g‘ri` (1 ball):** `90–100` ichki ball va barcha majburiy shartlar bajarilgan (asosiy xulosalar to‘g‘ri, barcha asosiy masalalar yoritilgan, amaldagi tahrir moddalari to‘g‘ri ko‘rsatilgan va kazus faktlariga tatbiq qilingan, soxta/eskirgan modda yo‘q).
- **`Chala` (0.5 ball):** `50–89` ichki ball; asosiy huquqiy yo‘nalish to‘g‘ri, lekin ikkinchi darajali modda/masala, tatbiq yoki istisno yetishmaydi, kritik xato yo‘q.
- **`Xato` (0 ball):** `< 50` ball yoki kritik xato (noto‘g‘ri asosiy xulosa, noto‘g‘ri/uydirma moddani huquqiy asos qilish, eskirgan 1992 normani amaldagi deb qo‘llash, teskari talqin).

### Darajalar bo‘yicha kalibrlash
- **L1 / L2 (Oddiy faktik va tushuntirish savollari):** modda raqami, qismi va mazmuni to‘liq va aniq bo‘lsa, sun’iy ravishda "istisno/kazus yo‘q" deb `Chala` qo‘yilmaydi (`1` ball).
- **L3 / L4 (Murakkab / ekspert kazuslar):** `REQUIRED_PRIMARY` modda yetishmasa ko‘pi bilan `0.5` (xulosa buzilsa `0`); `REQUIRED_SECONDARY` yetishmasa `0.5`; `OPTIONAL` modda yetishmasa ball kamaymaydi.

## 3. 10-Savollik Standart Raund Strukturasi
- **Qiyinlik:** `2 ta L1` (oddiy) + `3 ta L2` (o‘rta) + `3 ta L3` (murakkab kazus) + `2 ta L4` (ekspert ko‘p-mavzuli/istisnoli).
- **Bo‘limlar qamrovi:** Har bir raundda barcha 6 ta bo‘lim qatnashadi (`I: 1–2`, `II: 2–3`, `III: 1–2`, `IV: 1`, `V: 3`, `VI: 1`), barcha 27 bob 4 raundlik siklda qoplanadi. Kamida `1` ta `1992-yil / false premise` tuzog‘i va `1` ta `O‘RQ-1158` savoli bo‘ladi.
- **Maqsad:** Ketma-ket **2 ta yangi raundda** `>= 7/10 To‘g‘ri`, qolganlari ko‘pi bilan `Chala`, **`0 ta Xato`**.
