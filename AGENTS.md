# Konstitutsiya AI Challenge — Project Context & Chat History

When opening or cloning this repository in **Antigravity** (or Codex), read these project history & architecture files first to restore full context:

- **Full Project Chat History (Markdown):** [docs/chat_history/PROJECT_CHAT_HISTORY.md](docs/chat_history/PROJECT_CHAT_HISTORY.md)
- **Full Chat Turns (Machine-readable JSONL):** [docs/chat_history/session_turns.jsonl](docs/chat_history/session_turns.jsonl)
- **Iteration Log (R1–R6):** [docs/chat_history/improvement_log.md](docs/chat_history/improvement_log.md)
- **V5.0 Release Manifest & Benchmarks (R7–R9, Etalon-40):** [v5_constitution_only/release_manifest.json](v5_constitution_only/release_manifest.json)

## Active Runtime Configuration (V5.0 Constitution-Only)
- **Primary LLM:** `gemma3:12b` (Ollama with `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `num_ctx=6144`)
- **Knowledge Base:** `data/db/constitution_only_2026.db` (Preamble + Articles 1–155 + 2026 `O‘RQ-1158` amendments in `15, 109 (24¹), 131, 134, 151`; zero external codes/laws)
- **Note on Local Models:** Heavy binary weights (`models/`, `*.gguf`, `v5_constitution_only/training/merged_v5_4b/`) are gitignored due to GitHub's 100 MB limit; pull `gemma3:12b` via `ollama pull gemma3:12b` and place `bge-m3` / `bge-m3-onnx-int8` under `models/` on a fresh clone.
