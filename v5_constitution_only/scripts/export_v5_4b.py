"""Bosqich E: Merges lora_v5_4b into Qwen3-4B-Instruct-2507 (CPU RAM), converts to GGUF, creates konstitutsiya-uz-v5:4b."""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = pathlib.Path(r"d:\model10101")
V5_DIR = ROOT / "v5_constitution_only"
BASE_MODEL_ID = "Qwen/Qwen3-4B-Instruct-2507"
LORA_DIR = V5_DIR / "training" / "lora_v5_4b"
MERGED_DIR = V5_DIR / "training" / "merged_v5_4b"
GGUF_DIR = V5_DIR / "training" / "gguf"
GGUF_F16 = GGUF_DIR / "konstitutsiya-uz-v5-4b-f16.gguf"
GGUF_Q4 = GGUF_DIR / "konstitutsiya-uz-v5-4b-q4_k_m.gguf"
CONVERTER = pathlib.Path(
    r"C:\Users\dilmu\.gemini\antigravity\brain\ede507de-2485-49a7-883e-60f983307c70\scratch\llama_conv\convert_hf_to_gguf.py"
)
MODELFILE_PATH = V5_DIR / "Modelfile.v5.4b"


def find_ollama() -> str:
    local = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(local) if local.exists() else "ollama"


def find_quantize() -> str | None:
    for cand in [
        pathlib.Path(r"C:\Users\dilmu\.gemini\antigravity\brain\ede507de-2485-49a7-883e-60f983307c70\scratch\llama_conv\llama-quantize.exe"),
        ROOT / "tools" / "llama-quantize.exe",
    ]:
        if cand.exists():
            return str(cand)
    return shutil.which("llama-quantize") or shutil.which("llama-quantize.exe")


def main() -> None:
    assert LORA_DIR.exists(), f"Missing LoRA dir: {LORA_DIR}"
    MERGED_DIR.mkdir(parents=True, exist_ok=True)
    GGUF_DIR.mkdir(parents=True, exist_ok=True)

    if not list(MERGED_DIR.glob("*.safetensors")):
        print("E1) Merging LoRA into Qwen3-4B-Instruct-2507 on CPU RAM...")
        tok = AutoTokenizer.from_pretrained(str(LORA_DIR), trust_remote_code=True)
        base = AutoModelForCausalLM.from_pretrained(
            BASE_MODEL_ID,
            local_files_only=True,
            dtype=torch.float16,
            device_map={"": "cpu"},
            trust_remote_code=True,
        )
        merged = PeftModel.from_pretrained(base, str(LORA_DIR)).merge_and_unload()
        merged.save_pretrained(str(MERGED_DIR), safe_serialization=True)
        tok.save_pretrained(str(MERGED_DIR))
        print("E1 merged ->", MERGED_DIR)

    # Convert to GGUF (try q8_0 directly if quantize missing, or f16 -> q4_k_m)
    quant_bin = find_quantize()
    target_gguf = GGUF_Q4 if quant_bin else (GGUF_DIR / "konstitutsiya-uz-v5-4b-q8_0.gguf")
    if not target_gguf.exists():
        if quant_bin:
            if not GGUF_F16.exists():
                subprocess.run([sys.executable, str(CONVERTER), str(MERGED_DIR), "--outfile", str(GGUF_F16), "--outtype", "f16"], check=True)
            subprocess.run([quant_bin, str(GGUF_F16), str(GGUF_Q4), "Q4_K_M"], check=True)
            GGUF_F16.unlink(missing_ok=True)
        else:
            subprocess.run([sys.executable, str(CONVERTER), str(MERGED_DIR), "--outfile", str(target_gguf), "--outtype", "q8_0"], check=True)

    modelfile_txt = (
        f"FROM {target_gguf}\n\n"
        "PARAMETER temperature 0.0\n"
        "PARAMETER top_p 0.85\n"
        "PARAMETER top_k 20\n"
        "PARAMETER repeat_penalty 1.10\n"
        "PARAMETER num_ctx 6144\n"
        "PARAMETER num_predict 750\n"
    )
    MODELFILE_PATH.write_text(modelfile_txt, encoding="utf-8")
    subprocess.run([find_ollama(), "create", "konstitutsiya-uz-v5:4b", "-f", str(MODELFILE_PATH)], check=True)
    print("E2 OK: created Ollama alias konstitutsiya-uz-v5:4b from", target_gguf)


if __name__ == "__main__":
    main()
