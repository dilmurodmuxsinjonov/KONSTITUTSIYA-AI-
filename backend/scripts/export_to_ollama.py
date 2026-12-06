"""
Merges the trained LoRA adapter into Qwen/Qwen3-4B-Instruct-2507 (in 32 GB CPU RAM),
converts to GGUF via llama.cpp's pure-Python convert_hf_to_gguf.py,
and registers quantized `konstitutsiya-uz-ft:4b` (Q4_K_M) in local Ollama.
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys

import httpx
import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = pathlib.Path(r"d:\model10101")
BASE_MODEL_ID = "Qwen/Qwen3-4B-Instruct-2507"
LORA_DIR = ROOT / "models" / "lora" / "konstitutsiya-qwen3-4b-lora"
MERGED_DIR = ROOT / "models" / "merged" / "konstitutsiya-qwen3-4b-ft"
GGUF_DIR = ROOT / "models" / "gguf"
GGUF_F16 = GGUF_DIR / "konstitutsiya-qwen3-4b-ft-f16.gguf"
CONVERTER_SCRIPT = ROOT / "backend" / "scripts" / "convert_hf_to_gguf.py"
MODELFILE_FT = ROOT / "Modelfile.4b.ft"

CONVERTER_URL = "https://raw.githubusercontent.com/ggml-org/llama.cpp/master/convert_hf_to_gguf.py"


def find_ollama() -> str:
    local = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    if local.exists():
        return str(local)
    return "ollama"


def main() -> None:
    if not LORA_DIR.exists():
        raise FileNotFoundError(f"LoRA adapter not found at {LORA_DIR}")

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

    # 2. Download pure-Python convert_hf_to_gguf.py from llama.cpp
    if not CONVERTER_SCRIPT.exists():
        print("2) Downloading llama.cpp convert_hf_to_gguf.py...")
        r = httpx.get(CONVERTER_URL, timeout=30.0, follow_redirects=True)
        r.raise_for_status()
        CONVERTER_SCRIPT.write_text(r.text, encoding="utf-8")

    # 3. Convert HF -> GGUF F16 (or BF16)
    if not GGUF_F16.exists():
        print("3) Converting merged HF model to GGUF (f16)...")
        subprocess.run(
            [
                sys.executable,
                str(CONVERTER_SCRIPT),
                str(MERGED_DIR),
                "--outfile",
                str(GGUF_F16),
                "--outtype",
                "f16",
            ],
            check=True,
        )
    else:
        print(f"3) GGUF F16 already exists at {GGUF_F16}")

    # 4. Write Modelfile & register/quantize in Ollama
    modelfile_content = (
        f"FROM {GGUF_F16.as_posix()}\n\n"
        "PARAMETER temperature 0.05\n"
        "PARAMETER top_p 0.85\n"
        "PARAMETER top_k 20\n"
        "PARAMETER repeat_penalty 1.07\n"
        "PARAMETER num_ctx 4096\n"
        "PARAMETER num_predict 420\n\n"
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
    print("4) Importing & quantizing konstitutsiya-uz-ft:4b (Q4_K_M) in Ollama...")
    subprocess.run(
        [ollama_exe, "create", "konstitutsiya-uz-ft:4b", "-q", "Q4_K_M", "-f", str(MODELFILE_FT)],
        check=True,
    )
    print("SUCCESS! Registered `konstitutsiya-uz-ft:4b` in Ollama.")


if __name__ == "__main__":
    main()
