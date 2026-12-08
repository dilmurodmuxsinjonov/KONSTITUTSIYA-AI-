"""
Merges trained QLoRA adapter (models/qwen35_2b_lora_uz) into Qwen/Qwen3.5-2B in CPU RAM,
exports to FP16 GGUF via llama_conv/convert_hf_to_gguf.py, quantizes via llama-quantize.exe
to Q5_K_M (~1.38 GB), creates Modelfile.2b.ft, and registers `konstitutsiya-uz-ft:2b` in Ollama.
"""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import torch
from peft import PeftModel
from transformers import AutoTokenizer, Qwen3_5ForConditionalGeneration

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.agent.prompts import SYSTEM_PROMPT  # noqa: E402

BASE_MODEL_DIR = ROOT / "models" / "base" / "Qwen3.5-2B"
LORA_DIR = ROOT / "models" / "qwen35_2b_lora_uz"
MERGED_DIR = ROOT / "models" / "merged" / "konstitutsiya-qwen35-2b-ft"
GGUF_DIR = ROOT / "models" / "gguf"
GGUF_F16 = GGUF_DIR / "konstitutsiya-qwen35-2b-ft-f16.gguf"
GGUF_Q5 = GGUF_DIR / "konstitutsiya-qwen35-2b-ft-q5_k_m.gguf"
GGUF_Q6 = GGUF_DIR / "konstitutsiya-qwen35-2b-ft-q6_k.gguf"

SCRATCH_CONVERTER = pathlib.Path(
    r"C:\Users\dilmu\.gemini\antigravity\brain\ede507de-2485-49a7-883e-60f983307c70\scratch\llama_conv\convert_hf_to_gguf.py"
)
LLAMA_QUANTIZE = pathlib.Path(
    r"C:\Users\dilmu\.gemini\antigravity\brain\ede507de-2485-49a7-883e-60f983307c70\scratch\llama_bin\llama-quantize.exe"
)
MODELFILE_2B = ROOT / "Modelfile.2b.ft"
OLLAMA_MODEL_NAME = "konstitutsiya-uz-ft:2b"


def find_ollama() -> str:
    local = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    if local.exists():
        return str(local)
    return "ollama"


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--q6", action="store_true")
    parser.add_argument("--keep-f16", action="store_true")
    parser.add_argument("--base-model", default=str(BASE_MODEL_DIR))
    parser.add_argument("--lora-dir", default=str(LORA_DIR))
    parser.add_argument("--merged-dir", default=str(MERGED_DIR))
    parser.add_argument("--model-tag", default=None)
    parser.add_argument("--modelfile", default=None)
    parser.add_argument("--gguf-stem", default="konstitutsiya-qwen35-2b-ft")
    args = parser.parse_args()

    force = args.force
    quant_type = "Q6_K" if args.q6 else "Q5_K_M"
    suffix = "q6_k" if quant_type == "Q6_K" else "q5_k_m"
    base_model_dir = pathlib.Path(args.base_model)
    lora_dir = pathlib.Path(args.lora_dir)
    merged_dir = pathlib.Path(args.merged_dir)
    gguf_f16 = GGUF_DIR / f"{args.gguf_stem}-f16.gguf"
    gguf_out = GGUF_DIR / f"{args.gguf_stem}-{suffix}.gguf"
    ollama_tag = args.model_tag or ("konstitutsiya-uz-ft:2b-q6" if quant_type == "Q6_K" else OLLAMA_MODEL_NAME)
    modelfile_target = pathlib.Path(args.modelfile) if args.modelfile else ((ROOT / "Modelfile.2b.q6") if quant_type == "Q6_K" else MODELFILE_2B)

    if not lora_dir.exists():
        raise FileNotFoundError(f"LoRA adapter not found at {lora_dir}")
    if not SCRATCH_CONVERTER.exists():
        raise FileNotFoundError(f"convert_hf_to_gguf.py not found at {SCRATCH_CONVERTER}")
    if not LLAMA_QUANTIZE.exists():
        raise FileNotFoundError(f"llama-quantize.exe not found at {LLAMA_QUANTIZE}")

    if force and merged_dir.exists():
        shutil.rmtree(merged_dir)
    if force and gguf_out.exists():
        gguf_out.unlink()
    if force and gguf_f16.exists():
        gguf_f16.unlink()

    merged_dir.mkdir(parents=True, exist_ok=True)
    GGUF_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Merge LoRA into BF16 base on CPU RAM
    if not list(merged_dir.glob("*.safetensors")):
        print(f"1) Loading {base_model_dir.name} on CPU RAM and merging {lora_dir.name}...", flush=True)
        tokenizer = AutoTokenizer.from_pretrained(str(lora_dir), local_files_only=True)
        base_model = Qwen3_5ForConditionalGeneration.from_pretrained(
            str(base_model_dir),
            dtype=torch.bfloat16,
            device_map={"": "cpu"},
            use_kernels=False,
            local_files_only=True,
        )
        peft_model = PeftModel.from_pretrained(base_model, str(lora_dir), device_map={"": "cpu"})
        merged = peft_model.merge_and_unload()
        merged.save_pretrained(str(merged_dir), safe_serialization=True)
        tokenizer.save_pretrained(str(merged_dir))
        print(f"   Merged HF model saved to {merged_dir}", flush=True)
    else:
        print(f"1) Merged HF model already exists at {merged_dir}", flush=True)

    # 2. Convert merged HF -> F16 GGUF -> Quantize cleanly via llama-quantize
    if not gguf_out.exists():
        if not gguf_f16.exists():
            print("2) Converting merged Qwen3.5-2B to FP16 GGUF...", flush=True)
            subprocess.run(
                [
                    sys.executable,
                    str(SCRATCH_CONVERTER),
                    str(merged_dir),
                    "--outfile",
                    str(gguf_f16),
                    "--outtype",
                    "f16",
                ],
                check=True,
            )
        print(f"3) Quantizing FP16 GGUF -> {quant_type} ({gguf_out.name})...", flush=True)
        subprocess.run(
            [str(LLAMA_QUANTIZE), str(gguf_f16), str(gguf_out), quant_type],
            check=True,
        )
        # Clean up large temporary F16 GGUF once quantized
        if gguf_f16.exists() and gguf_out.exists() and not args.keep_f16:
            gguf_f16.unlink()
    else:
        print(f"2-3) Quantized GGUF already exists at {gguf_out}", flush=True)

    # 4. Write Modelfile.2b.ft with qwen3.5 native renderer/parser and tuned legal RAG params
    modelfile_content = (
        f"FROM {gguf_out.as_posix()}\n"
        "TEMPLATE {{ .Prompt }}\n"
        "RENDERER qwen3.5\n"
        "PARSER qwen3.5\n"
        "PARAMETER temperature 0.05\n"
        "PARAMETER top_p 0.85\n"
        "PARAMETER top_k 20\n"
        "PARAMETER repeat_penalty 1.07\n"
        "PARAMETER num_ctx 4096\n"
        "PARAMETER num_predict 580\n\n"
        f'SYSTEM """{SYSTEM_PROMPT}"""\n'
    )
    modelfile_target.write_text(modelfile_content, encoding="utf-8")

    ollama_exe = find_ollama()
    print(f"4) Registering {ollama_tag} ({quant_type}) in Ollama...", flush=True)
    subprocess.run(
        [ollama_exe, "create", ollama_tag, "-f", str(modelfile_target)],
        check=True,
    )
    print(f"SUCCESS! Registered {ollama_tag} ({gguf_out.stat().st_size / 1e9:.2f} GB).", flush=True)


if __name__ == "__main__":
    main()
