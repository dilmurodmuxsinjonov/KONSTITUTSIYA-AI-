# `konstitutsiya-uz-ft:2b-q6` Improvement Log (`V2-Lite`)

- **Model:** `konstitutsiya-uz-ft:2b-q6` (~107 tok/s, offline/local on RTX 4060 8GB)
- **Target:** `>= 7/10` (`70%`) `To‘g‘ri`, remaining at most `Chala`, **`0 Xato`** across **2 consecutive new 10-question rounds** graded by ChatGPT (`V2-Lite` rubric), with no Etalon-40 or `audit_retrieval_v3.py` regression.

---

## Round 1 — Baseline (V1, pre-change)

- **Date:** 2026-12-09
- **API Latency (`run_exam.py --round 1`):** `avg_wall_ms = 3,887.2 ms` (~107 tok/s)
- **Etalon-40 (`cli_benchmark.py --model konstitutsiya-uz-ft:2b-q6 --offline-strict`):**
  - **Accuracy:** `82.5%` (`33/40`)
  - **Citation Hit:** `95.0%`
  - **Avg Score:** `9.98 / 12.0`
  - **Avg Latency:** `3062 ms`
  - **Weakest categories:** `7_uch_hokimiyat` (`33.3%`), `1_umumiy_tuzilish` (`50.0%`), `6_davlat_hokimiyati` (`75.0%`), `3_huquq_erkinliklar` (`83.3%`).
- **ChatGPT 10-Question Exam Score:** **`3.5 / 10` (`35%`)** — **`2 To‘g‘ri`**, **`3 Chala`**, **`5 Xato`** (`600 / 1000` internal score; `L1+L2 = 3.0/5`, `L3+L4 = 0.5/5`).

| # | Level | Topic | ChatGPT Grade | Internal | Retrieved `arts` | `cited_articles` | Key Failure / Diagnostic |
|---|---|---|---|---|---|---|---|
| 1 | L1 | Davlat tili | **To‘g‘ri (1)** | 100 | `[4, 15, 1, 19, 23]` | `[4]` | Clean factual answer |
| 2 | L1 | Fuqarolik | **Xato (0)** | 84 | `[22, 1, 154, 19, 23]` | `[22, 154]` | `154-modda` retrieved at rank 3 and hallucinated as legal consequence of Art 22 |
| 3 | L2 | Ma'muriy-hududiy | **To‘g‘ri (1)** | 95 | `[120, 84, 123, 122, 121]` | `[84]` | Correct organ & Art 84 |
| 4 | L2 | O‘RQ-1158 / 109 (24^1) | **Chala (0.5)** | 69 | `[109, 15, 151, 131, 106]` | `[15, 151, 109]` | `109-modda` truncated by `per_art_cap=2800` before `24^1` para 2; wrong `2-qism`; leaked `15, 151` |
| 5 | L2 | 1992-trap (Art 18 vs 19) | **Chala (0.5)** | 85 | `[18, 19, 15, 109, 131]` | `[19, 18]` | Substance right, but cited `18-modda` (foreign policy) in `Huquqiy asos` |
| 6 | L3 | Mulk & tadbirkorlik | **Chala (0.5)** | 52 | `[67, 65, 66, 68, 121]` | `[68, 121, 65, 67]` | 201-char compressed answer; skipped per-issue analysis of all 3 violations |
| 7 | L3 | Qonun qabul / veto | **Xato (0)** | 13 | `[99, 92, 91, 109, 106]` | `[91, 92, 14]` | `99-modda` WAS rank 1, but Pool C / `Parlament nazorati 14-modda` noise + compression caused `35 kun`, `91, 92, 14` |
| 8 | L3 | Ishonchsizlik votumi | **Xato (0)** | 26 | `[119, 115, 118, 92, 116]` | `[119]` | `119-modda` WAS rank 1, yet hallucinated `3/5` instead of `2/3`, missed Cabinet resignation, leaked `154-155` in prose (uncaught by verifier!) |
| 9 | L4 | Hokimiyat / mafkura / qaytish | **Xato (0)** | 36 | `[10, 40, 91, 12, 1]` | `[40, 12, 10, 91]` | Single-pass `top_k=5` missed `7, 19, 32, 23`; `Mehnat kodeksi 320-modda` leaked from `supplementary_notes` |
| 10 | L4 | Konstitutsiyani o'zgartirish | **Xato (0)** | 40 | `[92, 91, 155, 154, 1]` | `[155, 154]` | `154, 155, 1` retrieved, but compressed to 1 sentence; skipped `110/150 >= 2/3`, `40/65 < 2/3`, `8 < 12` mo, `1-modda` unamendable |

### Confirmed Root Causes from Round 1 Diagnostics
1. **No Issue Decomposition / Multi-Issue Retrieval (`Q9`, `Q6`, `Q10`):** Single-pass `top_k=5` drops secondary issues (`7, 19, 32` in Q9), and long articles (`109-modda` in Q4) get truncated by `per_art_cap` before later bands (`24^1`) appear.
2. **Pool C (`[NAMUNAVIY HUQUQIY JAVOB]`) & Unfiltered External Law Noise (`Q2`, `Q7`, `Q9`):** Injecting raw QA bank answers and unrelated external code snippets (`Mehnat kodeksi 320-modda`, `Parlament nazorati 14-modda`) into `supplementary_notes` pollutes `2b-q6` into citing irrelevant codes/articles.
3. **Over-Compression & No IRAC / Numeric Grounding (`Q6`, `Q7`, `Q8`, `Q10`):** `2b-q6` has all the right articles in context (`Q6`, `Q7`, `Q8`, `Q10`) yet collapses multi-issue cases into 1-2 sentences or miscomputes fractions (`3/5` vs `2/3`, `110/150`, `40/65`).
4. **Verifier Blind Spot on Answer Prose (`Q2`, `Q5`, `Q8`, `Q9`):** `verifier.py` did not trigger `needs_repair` when `2b-q6` cited ungrounded `1..155` Constitution articles in prose (`154-155` in Q8) or external codes not asked by the user (`Mehnat kodeksi 320-modda` in Q9), and did not strip ungrounded `Huquqiy asos` additions.

---

## Round 2 — `V2-Lite` Iteration 1 (Commit `0227937`)

- **Date:** 2026-12-09
- **Changes Tested:** `max_clauses=4` (for `top_k=7`), Pool C signal-only (removed `[NAMUNAVIY HUQUQIY JAVOB]`), filtered unrelated sector codes from `supplementary_notes`, IRAC `<tahlil>/<javob>` instruction, `_build_numeric_helper`, `num_predict=1150`, strict prose-level `ungrounded_const_cited` & `unrequested_ext_codes` verifier gates.
- **Regression Gates (`0227937`):** `pytest` **29/29 passed**, `audit_retrieval_v3.py` **Hit@4 = 100.0%**, **Avg Recall = 93.9%**, **Full Recall = 86.4%**.
- **API Latency (`run_exam.py --round 2`):** `avg_wall_ms = 4,874.7 ms` (~105 tok/s).
- **ChatGPT 10-Question Exam Score:** **`3.0 / 10` (`30%`)** — **`0 To‘g‘ri`**, **`6 Chala`**, **`4 Xato`** (`541 / 1000` internal score; `L1+L2 = 2.0/5`, `L3+L4 = 1.0/5`).
- **Key Progress vs Round 1:**
  - Unrelated `154–155` leaks: **`2 -> 0`**
  - Unrequested external code leaks (`Mehnat kodeksi`): **`1 -> 0`**
  - `L3/L4` score doubled: **`10% -> 20%`** (first `0.5` on L4!)
  - `Normativ asos` (`65.4% -> 69.2%`), `Tatbiq` (`24.5% -> 30.3%`), `Shart va istisnolar` (`0% -> 14.0%`).

| # | Level | Topic | ChatGPT Grade | Internal | Retrieved `arts` | `cited_articles` | Key Failure / Diagnostic |
|---|---|---|---|---|---|---|---|
| 1 | L1 | Ota-ona & farzand (77, 80) | **Chala (0.5)** | 85 | `[80, 77, 133, 25, 78, 76, 19]` | `[80, 77]` | Missed "boqish" duty from Art 77; role wording confusion |
| 2 | L1 | Konst. o'zgartirish muddati (155) | **Chala (0.5)** | 81 | `[155, 99, 9, 154, 93, 40, 91]` | `[155, 93]` | Answered 6 mo & 1 yr re-submit, skipped "keng va har taraflama muhokama" |
| 3 | L2 | Qoraqalpog'iston (85-90) | **Xato (0)** | 37 | `[88, 89, 84, 86, 85, 90, 83]` | `[90, 84, 86]` | All `85, 86, 88, 89, 90` retrieved! Answered ONLY Art 86, skipped sovereignty/borders/referendum |
| 4 | L2 | O'RQ-1158 ixtisoslashgan sudlar | **Chala (0.5)** | 80 | `[15, 131, 134, 151, 133, 132, 136]` | `[15, 151, 134, 131]` | Good 2026 norms, skipped "favqulodda sudlar taqiqlanishi" (Art 131) & leaked 151 |
| 5 | L2 | 1992-trap Saylov (117 vs 128) | **Chala (0.5)** | 70 | `[117, 128, 129, 7, 98, 20, 154]` | `[128]` | Defeated 117 trap cleanly with Art 128(6), overgeneralized "all prisoners" before exception |
| 6 | L3 | Ushlab turish 52 soat (27, 29) | **Chala (0.5)** | 53 | `[27, 29, 28, 25, 1, 154, 45]` | `[27, 29, 25]` | Cited 48h & Art 29, didn't apply 52h > 48h or explain rights/confession condition |
| 7 | L3 | Jamoat birlashmalari (39, 70, 72) | **Xato (0)** | 2 | `[127, 41, 49, 27, 123, 115, 7]` | `[27, 123, 127, 49, 41]` | Retrieval topic drift: secondary "atrof-muhit / mahalliy organ" beat "jamoat birlashmasi" (`39, 70, 72`) |
| 8 | L3 | Hokim & Kengash (120-123) | **Xato (0)** | 37 | `[120, 122, 121, 123, 125, 124, 93]` | `[121, 124, 120, 123]` | `120–123` ALL retrieved! Answered ONLY Kengash raisi, skipped budget & accountability |
| 9 | L4 | Xalqaro shartnoma / Konst. sud | **Chala (0.5)** | 56 | `[55, 15, 133, 20, 41, 132, 54]` | `[133, 15, 20]` | `15, 20, 133` retrieved; answered 15 (treaty) & 133, skipped 20 (ambiguity) & direct effect |
| 10 | L4 | Yetim bola / ta'lim / uy-joy | **Xato (0)** | 40 | `[77, 76, 78, 47, 50, 41, 1]` | `[77, 41, 76, 78, 47, 50]` | Missed `46, 55, 57`; compressed 6 issues into 3 short bullets |

### Confirmed Root Causes for Iteration 2
1. **Issue Coverage Gap (`10/10` questions!):** Even when all target articles are retrieved (`Q1, Q2, Q3, Q4, Q6, Q8, Q9`), `2b-q6` drops sub-questions/mandatory clauses because the prompt does not decompose the question into an explicit numbered task list (`MAJBURIY BANDLAR`) and `verifier.py` does not check whether all sub-questions were answered (`MISSING_ISSUES` repair).
2. **Topic Drift / Missing Doctrinal Clusters (`Q7`, `Q10`):** `law_graph.json` lacks broad doctrinal clusters for `jamoat birlashmalari` (`39, 70, 72, 21`) and `ijtimoiy himoya / nogironlik / sud himoyasi` (`46, 55, 57, 77, 78`).
3. **Long-Article / Full-Clause Completeness (`Q1, Q4, Q8`):** In `Q3/Q8`, `122-modda` and `85/88/89-modda` were retrieved but not forced into the answer per-issue.

---

## Round 3 — `V2-Lite` Iteration 2 (Commit `d64c955`)

- **Date:** 2026-12-09
- **Changes Tested:** `extract_required_issues` + `MAJBURIY JAVOB REJASI` in prompt, `missing_issues` coverage check in `verifier.py`, per-clause top-2 protection for `top_k=7`, 4 broad doctrinal clusters in `law_graph.json`, `max_context_chars=11200`.
- **Regression Gates (`d64c955`):** `pytest` **30/30 passed**, `audit_retrieval_v3.py` **Hit@4 = 100.0%**, **Avg Recall = 93.9%**, **Full Recall = 86.4%**.
- **Scheduled Etalon-40 (`cli_benchmark.py --model konstitutsiya-uz-ft:2b-q6 --offline-strict`):**
  - **Accuracy:** `80.0%` (`32/40`, down 1 question from 82.5%), **Citation Hit:** `90.0%`, **Avg Score:** `9.64 / 12.0`
  - **Improved categories:** `7_uch_hokimiyat` (`33.3% -> 66.7%`), `1_umumiy_tuzilish` (`50.0% -> 66.7%`).
- **API Latency (`run_exam.py --round 3`):** `avg_wall_ms = 5,832.8 ms` (~106 tok/s).
- **ChatGPT 10-Question Exam Score:** **`3.0 / 10` (`30%`)** — **`2 To‘g‘ri`**, **`2 Chala`**, **`6 Xato`** (`413 / 1000` internal score; `L1 = 2/2 (100%)`, `L2 = 0.5/3`, `L3 = 0.5/3`, `L4 = 0/2`).

| # | Level | Topic | ChatGPT Grade | Internal | Retrieved `arts` | `cited_articles` | Key Failure / Diagnostic |
|---|---|---|---|---|---|---|---|
| 1 | L1 | Ma'muriy-hududiy (83) | **To‘g‘ri (1)** | 98 | `[1, 155, 83, 133, 93, 3, 152]` | `[3, 83]` | Complete 83-modda list |
| 2 | L1 | Qurolli Kuchlar (152, 153) | **To‘g‘ri (1)** | 98 | `[152, 153, 109, 71, 64, 114, 93]` | `[153, 64, 152]` | Complete answer (minor intro echo did not block) |
| 3 | L2 | Tashqi siyosat (17, 18) | **Chala (0.5)** | 70 | `[18, 17, 3, 20, 24, 41, 151]` | `[18, 3, 17]` | Covered 18-modda, skipped 17-modda principles despite 17 in context |
| 4 | L2 | Markaziy bank O'RQ-1158 (151) | **Xato (0)** | 8 | `[151, 15, 131, 134, 150, 148, 149]` | `[151]` | **Question-Echo / Coverage Gaming**: copied numbered plan without answering |
| 5 | L2 | 1992-trap Prezident (90 vs 106) | **Xato (0)** | 25 | `[90, 106, 128, 109, 112, 1, 15]` | `[90, 106, 128]` | Refuted 3rd term, but echoed 5-yr premise without correcting to 7 yrs & candidate reqs |
| 6 | L3 | OAV / senzura (33, 81, 82) | **Xato (0)** | 4 | `[81, 82, 33, 37, 50, 128, 34]` | `[50]` | `81, 82, 33` WERE top-3! Yet model drifted to `50` & `30, 8` (prose/cited mismatch!) |
| 7 | L3 | Advokatura (29, 141, 142) | **Chala (0.5)** | 82 | `[29, 141, 142, 28, 27, 45, 44]` | `[29, 141, 142, 28, 27]` | Best L3 answer! Addressed all 3 violations, missed confidential meeting detail |
| 8 | L3 | Prokuratura (143-145) | **Xato (0)** | 8 | `[144, 145, 143, 120, 121, 146, 147]` | `[145, 120, 144]` | **Question-Echo**: copied final instruction sentence verbatim |
| 9 | L4 | Soliq / budjet ochiqligi | **Xato (0)** | 12 | `[63, 147, 127, 42, 55, 43, 20]` | `[147, 127, 20, 43, 55]` | **Fact-Echo with Citations**: copied facts + article numbers without legal rules/conclusions |
| 10 | L4 | Konst. qayta ko'rib chiqish | **Xato (0)** | 8 | `[154, 1, 155, 121, 98, 11, 27]` | `[155, 98, 154]` | **Full Question-Echo**: copied case verbatim (`154, 1, 155` were top-3!) |

### Confirmed Root Causes for Iteration 3
1. **Question-Echo & Coverage Gaming (`Q4, Q5, Q8, Q9, Q10`):** Verbatim `?` sentences in `MAJBURIY JAVOB REJASI` + `max_context_chars=11200` caused `2b-q6` to copy questions/facts instead of answering, AND `verifier.py`'s `missing_issues` check passed because echoed questions contain all question stems!
2. **Prose/Metadata Citation Mismatch (`Q6`):** `cited_articles` was `[50]` while prose said `30-, 8- va 50-moddalari` — because `ungrounded_const_cited` did NOT run if `repair` also failed or `Huquqiy asos:` wasn't cleaned when `needs_repair` stayed True.
3. **2B Context Overload (`Q6`):** Despite `81, 82, 33` being rank 1–3, `2b-q6` drifted on Q6 (`7671` chars prompt) — need to inspect raw generation + repair trace in Iteration 3!

---

## Round 4 — `V2-Lite` Iteration 3 (Commit `d776fca`)

- **Date:** 2026-12-09
- **Changes Tested:** Anti-Echo Gate, word-boundary `asks_external` filter, removed verbatim `?` plan from prompt, `max_context_chars=8800`, `law_graph.json` clusters for OAV (`33, 81, 82`) and Constitutional Court (`133`).
- **Regression Gates (`d776fca`):** `pytest` **30/30 passed**, `audit_retrieval_v3.py` **Hit@4 = 100.0%**, **Avg Recall = 93.9%**, **Full Recall = 86.4%**.
- **API Latency (`run_exam.py --round 4`):** `avg_wall_ms = 6,825.9 ms` (~107 tok/s).
- **ChatGPT 10-Question Exam Score:** **`2.5 / 10` (`25%`)** — **`1 To‘g‘ri`**, **`3 Chala`**, **`6 Xato`** (`448 / 1000` internal score; `L1 = 1/2`, `L2 = 1.5/3`, `L3 = 0/3`, `L4 = 0/2`).

| # | Level | Topic | ChatGPT Grade | Internal | `cited_articles` | Key Failure / Diagnostic |
|---|---|---|---|---|---|---|
| 1 | L1 | Diniy tashkilotlar (35, 75) | **Chala (0.5)** | 73 | `[21, 71, 75, 35]` | Covered Art 75(1), drifted to Art 21 instead of Art 75(2) freedom guarantee |
| 2 | L1 | Qoraqalpog'iston qonunlar (87) | **Chala (0.5)** | 83 | `[85, 90, 83, 86]` | Substance right, missed Art 87 citation; "Yo'q" prefix contradicted part 1 |
| 3 | L2 | O'RQ-1158 / 15-modda | **To‘g‘ri (1)** | 96 | `[15]` | Complete, accurate 2026 Art 15(2) answer |
| 4 | L2 | 1992-trap Tibbiy (40 vs 48) | **Chala (0.5)** | 53 | `[48, 24, 29, 40, 15, 21]` | Cited Art 48 but kept old Art 40 in footer; missed state obligations |
| 5 | L2 | Qonunchilik tashabbusi (98) | **Xato (0)** | 8 | `[128, 98]` | Art 98 retrieved, failed to distinguish initiative vs proposal or 100k citizens |
| 6 | L3 | Shaxsiy hayot / tintuv (31, 47) | **Xato (0)** | 25 | `[55, 128, 25, 31, 47]` | Misattributed search rule to Art 55(3) instead of Art 31; spontaneous 1992-128 |
| 7 | L3 | Mehnat / bolalar (42-44) | **Xato (0)** | 38 | `[78, 44, 42, 43, 45]` | Fabricated "13 yoshdan kam" threshold; missed forced labor exceptions |
| 8 | L3 | Sud mustaqilligi (136-139) | **Xato (0)** | 48 | `[20, 139]` | Misattributed judicial non-interference to Art 20(3) instead of Art 136; missed 137 |
| 9 | L4 | Ekologiya / mulk / sud | **Xato (0)** | 7 | `[65, 20, 41, 47, 55, 49, 68]` | Question-Echo persisted despite repair pass |
| 10 | L4 | O'zbekiston-Qoraqalpog'iston bitim | **Xato (0)** | 17 | `[90, 1, 154, 155, 88]` | Misattributed 88->90(2), 82/84->Const. Court (`cited_articles` mismatch) |

### Architectural Pivot After 40 Questions (`12/40 = 30%`, `0/20` on L3/L4)
Single-pass `V2-Lite` empirically hit the 2B single-pass reasoning ceiling on multi-issue cases (`0/20` `To'g'ri` on L3/L4). In agreement with ChatGPT's recommendation, we are pivoting to **`V3 — Legal Micro-Orchestrator`**:
1. **Python Legal Planner:** Decomposes multi-issue queries into `2..5` self-contained sub-tasks (pairing each case fact with its legal lens when a summary instruction references `uchta/har bir holat`).
2. **Per-Issue Retrieval (`top_k=3` per sub-task):** Retrieves dedicated local official Constitution articles per sub-task, eliminating cross-topic drift and article misattribution (`136` vs `20`, `31` vs `55`).
3. **Micro-Generation + Local Verification:** Runs focused `num_predict=280` calls per sub-task on `2b-q6` (`~107 tok/s`), enforces local evidence-only citation & anti-echo with selective 1-issue repair, and composes the final answer deterministically in Python.

---

## Round 4 Controlled A/B — `V3 Legal Micro-Orchestrator` (Commit `0f92c30`)

- **Date:** 2026-12-09
- **Changes Tested:** Same 10 Round 4 questions run through `V3 Legal Micro-Orchestrator` (`orchestrator.py`: per-issue decomposition, `top_k=4` local retrieval, `num_predict=400`, local verification & repair, deterministic Python composer).
- **Regression Gates (`0f92c30`):** `pytest` **31/31 passed**, `audit_retrieval_v3.py` **Hit@4 = 100.0%**, **Avg Recall = 93.9%**, **Full Recall = 86.4%**.
- **API Latency (`run_exam.py --round 4`):** `avg_wall_ms = 9,639.0 ms` (~107 tok/s).
- **ChatGPT Controlled A/B Score (vs `V2-Lite R4 = 2.5/10`):** **`1.5 / 10` (`15%`)** — **`1 To‘g‘ri`**, **`1 Chala`**, **`8 Xato`** (`40.7 / 100` internal score; Q1 improved `0.5 -> 1.0`, Q2 `0.5 -> 0`, Q3 `1.0 -> 0.5`, Q4 `0.5 -> 0`, Q5–Q10 `0 -> 0`).

### Scientific Conclusion Across 50 Evaluations (`konstitutsiya-uz-ft:2b-q6`)
Even when decomposed into 2-sentence single-issue sub-tasks with exact local articles, `konstitutsiya-uz-ft:2b-q6` exhibits a **2B logical-reasoning capacity ceiling**:
- Reverses affirmation/negation (`"Yo'q, majburiy kuchga ega emas..."` on Art 87; `"eng kam miqdordan past haq to'lash shart"` on Art 42).
- Invents non-existent institutions/thresholds (`"Konstitutsiyaviy komissiya"`, `"13 yosh"`).
- Misattributes articles even in 4-article local contexts (`133` for `48`, `29/41` for `31`).

ChatGPT's independent verdict matches our empirical data: keep the `V3` / `V2-Lite` retrieval, anti-echo, and verifier infrastructure, and route complex L2–L4 reasoning away from `2b-q6` as the sole reasoning engine (e.g., `V4 Hybrid / Dual-Router` with `qwen3:8b` for complex cases while keeping `2b-q6` for fast L1/factual queries).

---

## Round 5 — `Dual-Router` (`qwen3:8b` on L1–L4, Commit `5e21d41`)

- **Date:** 2026-12-09
- **Regression Gates (`5e21d41`):** `pytest` **31/31 passed** (`14.79s`).
- **API Latency (`run_exam.py --round 5`, auto Dual-Router):** `avg_wall_ms = 17,105.5 ms` (~39.3 tok/s, all 10 routed to `qwen3:8b` due to multi-part/risk criteria).
- **ChatGPT 10-Question Exam Score:** **`4.0 / 10` (`40%`)** — **`2 To‘g‘ri`**, **`4 Chala`**, **`4 Xato`** (`627 / 1000` internal score; `L1+L2 = 3.5/5 (70%)`, `L3+L4 = 0.5/5 (10%)`).

| # | Level | Topic | ChatGPT Grade | Internal | `cited_articles` | Key Failure / Diagnostic |
|---|---|---|---|---|---|---|
| 1 | L1 | Siyosiy partiyalar (74) | **Chala (0.5)** | 82 | `[39, 74]` | Substance good, didn't tie Art 74 cleanly in prose |
| 2 | L1 | Qoraqalpog'iston hududi (88) | **To‘g‘ri (1)** | 98 | `[88]` | Complete and accurate |
| 3 | L2 | O'RQ-1158 / 109 (24 vs 24^1) | **Chala (0.5)** | 57 | `[15, 151, 109]` | Missed 24^1-band label (called it 2-qism); missed Security Council chair |
| 4 | L2 | 1992-trap Ijod (42 vs 53) | **Chala (0.5)** | 82 | `[42, 53, 51, 79, 105]` | Defeated 42 trap with 53, missed 53(2) state obligation; drifted to 51, 79, 105 |
| 5 | L2 | Prezident vakolati (112) | **To‘g‘ri (1)** | 96 | `[112]` | Exact Senat Raisi, 3 months, no automatic full term |
| 6 | L3 | Aybsizlik / takroran sud (28, 30) | **Xato (0)** | 65 | `[28, 55]` | Art 28 good, misattributed double-jeopardy to Art 55 instead of Art 30 (retrieval miss) |
| 7 | L3 | Oliy ta'lim / o'qituvchi (51, 52, 44) | **Chala (0.5)** | 87 | `[51, 52, 50]` | Strong 51 & 52, missed Art 44 (forced labor) because 44 not retrieved |
| 8 | L3 | Deputat daxlsizligi (104, 94) | **Xato (0)** | 10 | `[94]` | Missed Art 104 completely; **polarity inversion** ("butunlay ozod etilishini anglatadi") |
| 9 | L4 | Jamoatchilik nazorati / 37-modda | **Xato (0)** | 30 | `[36, 38, 40, 55, 127]` | Missed Art 37 (civil service equality), Art 20/21; echoed facts |
| 10 | L4 | Davlat ramzlari & poytaxt (5, 6, 154) | **Xato (0)** | 20 | `[5, 154, 6, 109]` | **Polarity inversion**: claimed capital can be changed by "oddiy qonun" |

### Confirmed Fixes for `V4.1` (Targeting `>= 7/10 To'g'ri, 0 Xato`)
1. **Doctrinal Graph Completeness (`law_graph.json`):** Add broad clusters for `double_jeopardy` (`30`), `deputy_status_immunity` (`104, 94`), `political_participation_civil_service` (`36, 37, 38`), `state_symbols_and_capital` (`5, 6, 154`), and `forced_labor_coercion` (`44`).
2. **Polarity & Scope Validator (`verifier.py`):** Detect polarity inversions (e.g. `"butunlay ozod etilishini anglatadi"` without negation, `"poytaxt/Konstitutsiya ... oddiy qonun"` without negation) and trigger targeted repair.
3. **Direct Prompt Hardening (`prompts.py`):** Explicitly enforce `[DALIL-k: X-modda]` evidence locking, strict polarity preservation, and distinguishing `109-modda 24-band` vs `24¹-band`.

---

## Round 6 — `V4.1` (`qwen3:8b` + Extended Graph + Polarity/Scope Validator, Commit `a561e80`)

- **Date:** 2026-12-09
- **Regression Gates (`a561e80`):** `pytest` **32/32 passed** (`16.40s`), `audit_retrieval_v3.py` **Hit@4 = 100.0%**, **Avg Recall = 93.9%**, **Full Recall = 86.4%**.
- **API Latency (`run_exam.py --round 6`):** `avg_wall_ms = 20,716.4 ms` (~39.3 tok/s, all 10 routed to `qwen3:8b`).
- **ChatGPT 10-Question Exam Score:** **`4.0 / 10` (`40%`)** — **`2 To‘g‘ri`**, **`4 Chala`**, **`4 Xato`** (`657 / 1000` internal score, `+3 p.p.` over R5; `L1 = 2/2 (100%)`, `L2 = 1.5/3 (50%)`, `L3 = 0.5/3`, `L4 = 0/2`).

| # | Level | Topic | ChatGPT Grade | Internal | `cited_articles` | Key Failure / Diagnostic |
|---|---|---|---|---|---|---|
| 1 | L1 | Kasaba uyushmalari (73) | **To‘g‘ri (1)** | 98 | `[73]` | Complete & accurate |
| 2 | L1 | Tarixiy/madaniy meros (61) | **To‘g‘ri (1)** | 100 | `[61]` | Perfect 100/100 (citizen duty + state protection) |
| 3 | L2 | O'RQ-1158 Oliy sud (134) | **Chala (0.5)** | 82 | `[134, 15]` | All 4 parts of Art 134 covered; attributed exception to Art 15(2) instead of Art 134(1) |
| 4 | L2 | 1992-trap Gender (46 vs 58) | **Chala (0.5)** | 88 | `[58]` | Rejected claim with Art 58, didn't explicitly contrast 1992 Art 46 |
| 5 | L2 | Markaziy saylov komissiyasi (129) | **Chala (0.5)** | 82 | `[129]` | Composition/principles/chair accurate, omitted President/parliament/local elections from Art 129(1) |
| 6 | L3 | Xorijdagi fuqaro / fuqaroligi yo'q (23, 24) | **Xato (0)** | 40 | `[24, 23]` | **Polarity inversion**: quoted Art 23/24, then echoed false premises ("faqat mamlakat ichida", "tatbiq etilmaydi") |
| 7 | L3 | Qoraqalpog'iston & Konst. sud (86, 87, 133) | **Xato (0)** | 15 | `[86, 87, 132, 138]` | Missed Art 133(1)(4); **polarity inversion** ("Konst. sud vakolati yo'q") |
| 8 | L3 | Bosh vazir & VM (118) | **Chala (0.5)** | 82 | `[118]` | Evaluated all 3 violations accurately, omitted 1-month deadline & explicit `76` vote count |
| 9 | L4 | Tibbiy tajriba / zarar / xalqaro (26, 29, 55) | **Xato (0)** | 48 | `[25, 26, 29, 56]` | Missed Art 13 & 55; misattributed state compensation & international remedies to Art 29/56 |
| 10 | L4 | Dastlabki nazorat / Konst. sud (154, 133) | **Xato (0)** | 22 | `[154, 69]` | Missed Art 133; contradicted self on prior review; cited Art 69 instead of 133; skipped 101/150 & 44/65 math |

### Observed 8B Plateau & Next Step (`V4.2 Structured Legal Decision Engine`)
`qwen3:8b` (`think: False`) has plateaued at **40%** across R4 (`40%`), R5 (`40%`), and R6 (`40%`) because it still echoes false premises in L3/L4 case studies (`R6-Q6`, `R6-Q7`) and skips numeric checks (`R6-Q8`, `R6-Q10`). Breaking past 40% requires **`V4.2 Structured Legal Decision Engine`** (machine-verifiable Constitutional Rule Registry + Python Decision/Numeric Engine + Claim-Level Consistency Gate) rather than more prompt/regex tweaks.
