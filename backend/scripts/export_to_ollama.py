"""
Merges the trained LoRA adapter into Qwen/Qwen3-4B-Instruct-2507 (in 32 GB CPU RAM),
converts to GGUF via llama.cpp's pure-Python convert_hf_to_gguf.py,
and registers quantized `konstitutsiya-uz-ft:4b` (Q4_K_M) in local Ollama.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE_MODEL_ID = "Qwen/Qwen3-4B-Instruct-2507"
LORA_DIR = ROOT / "models" / "lora" / "konstitutsiya-qwen3-4b-lora"
MERGED_DIR = ROOT / "models" / "merged" / "konstitutsiya-qwen3-4b-ft"
GGUF_DIR = ROOT / "models" / "gguf"
GGUF_Q5 = GGUF_DIR / "konstitutsiya-qwen3-4b-ft-q5_k_m.gguf"
GGUF_Q4 = GGUF_DIR / "konstitutsiya-qwen3-4b-ft-q4_k_m.gguf"
GGUF_Q8 = GGUF_DIR / "konstitutsiya-qwen3-4b-ft-q8_0.gguf"
SCRATCH_CONVERTER = pathlib.Path(
    r"C:\Users\dilmu\.gemini\antigravity\brain\ede507de-2485-49a7-883e-60f983307c70\scratch\llama_conv\convert_hf_to_gguf.py"
)
MODELFILE_FT = ROOT / "Modelfile.4b.ft"


def find_ollama() -> str:
    local = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    if local.exists():
        return str(local)
    return "ollama"


def main() -> None:
    force = "--force" in sys.argv
    if not LORA_DIR.exists():
        raise FileNotFoundError(f"LoRA adapter not found at {LORA_DIR}")

    if force and MERGED_DIR.exists():
        shutil.rmtree(MERGED_DIR)
    if force and GGUF_Q8.exists():
        GGUF_Q8.unlink()

    MERGED_DIR.mkdir(parents=True, exist_ok=True)
    GGUF_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Merge LoRA into FP16 base on CPU RAM (safe for 8GB VRAM limit, fits easily in 32GB RAM)
    if not (MERGED_DIR / "model.safetensors").exists() and not list(MERGED_DIR.glob("*.safetensors")):
        print("1) Loading base model on CPU RAM and merging LoRA weights...")
        tokenizer = AutoTokenizer.from_pretrained(str(LORA_DIR), trust_remote_code=True)
        base_model = AutoModelForCausalLM.from_pretrained(
            BASE_MODEL_ID,
            dtype=torch.float16,
            device_map={"": "cpu"},
            use_kernels=False,
            local_files_only=True,
            trust_remote_code=True,
        )
        peft_model = PeftModel.from_pretrained(base_model, str(LORA_DIR), device_map={"": "cpu"})
        merged = peft_model.merge_and_unload()
        merged.save_pretrained(str(MERGED_DIR), safe_serialization=True)
        tokenizer.save_pretrained(str(MERGED_DIR))
        print(f"   Merged model saved to {MERGED_DIR}")
    else:
        print(f"1) Merged model already exists at {MERGED_DIR}")

    # 2. Locate llama.cpp convert_hf_to_gguf.py
    if not SCRATCH_CONVERTER.exists():
        raise FileNotFoundError(f"convert_hf_to_gguf.py topilmadi: {SCRATCH_CONVERTER}")

    # 3. Convert HF -> GGUF Q8_0 (high accuracy, fits 100% in 8 GB GPU at ~4.96 GB total VRAM)
    if not GGUF_Q8.exists():
        print("3) Converting merged HF model to GGUF (q8_0)...")
        subprocess.run(
            [
                sys.executable,
                str(SCRATCH_CONVERTER),
                str(MERGED_DIR),
                "--outfile",
                str(GGUF_Q8),
                "--outtype",
                "q8_0",
            ],
            check=True,
        )
    else:
        print(f"3) GGUF Q8_0 already exists at {GGUF_Q8}")

    gguf_target = GGUF_Q5 if GGUF_Q5.exists() else (GGUF_Q4 if GGUF_Q4.exists() else GGUF_Q8)
    # 4. Write Modelfile & register in Ollama
    modelfile_content = (
        f"FROM {gguf_target.as_posix()}\n"
        "PARAMETER temperature 0.05\n"
        "PARAMETER top_p 0.85\n"
        "PARAMETER top_k 20\n"
        "PARAMETER repeat_penalty 1.07\n"
        "PARAMETER num_ctx 3584\n"
        "PARAMETER num_predict 460\n\n"
        'SYSTEM """Sen O‘zbekiston Respublikasi Konstitutsiyasi (2026-yil amaldagi rasmiy tahriri, '
        'lex.uz/-6445145, O‘RQ-1158 o‘zgartishlari bilan) bo‘yicha rasmiy huquqiy ekspert lokal AI agentsan.\n'
        'QAT’IY QOIDALAR:\n'
        '1. Faqat O‘zbek tilida (Lotin alifbosida), qisqa, tushunarli va aniq javob ber.\n'
        '2. FAQAT rasmiy Konstitutsiya matni va berilgan KONTEKSTga tayan; eski 1992-yilgi normalarni '
        '(128 modda, Prezident 5 yil, Senat 100 nafar, Hokim — Kengash raisi) yoki yo‘q ma’lumotni ASLO to‘qib chiqarma.\n'
        '3. Har bir javobda aniq modda raqamini (va iloji bo‘lsa qism/bandini) ko‘rsatish SHART.\n'
        '4. Javobni doimo <tahlil>...</tahlil> va <javob>...</javob> tuzilishida taqdim et."""\n'
    )
    MODELFILE_FT.write_text(modelfile_content, encoding="utf-8")

    ollama_exe = find_ollama()
    print("4) Registering konstitutsiya-uz-ft:4b (Q8_0) in Ollama...")
    subprocess.run(
        [ollama_exe, "create", "konstitutsiya-uz-ft:4b", "-f", str(MODELFILE_FT)],
        check=True,
    )
    print("SUCCESS! Registered `konstitutsiya-uz-ft:4b` in Ollama.")


if __name__ == "__main__":
    main()
