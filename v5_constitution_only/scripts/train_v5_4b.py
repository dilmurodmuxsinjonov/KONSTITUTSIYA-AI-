"""V5.0 Constitution-Only 4-bit QLoRA training & stress-test script for Qwen/Qwen3-4B-Instruct-2507."""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import time

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import torch
from datasets import load_dataset
from peft import LoraConfig, PeftModel, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer

ROOT = pathlib.Path(r"d:\model10101")
V5_DIR = ROOT / "v5_constitution_only"
BASE_MODEL_ID = "Qwen/Qwen3-4B-Instruct-2507"
TRAIN_FILE = V5_DIR / "training" / "train.jsonl"
VAL_FILE = V5_DIR / "training" / "validation.jsonl"
LORA_OUT_DIR = V5_DIR / "training" / "lora_v5_4b"
STRESS_OUT_DIR = V5_DIR / "training" / "lora_v5_4b_stress"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stress-test", action="store_true", help="Run 4 optimizer steps (32 micro-steps) stress test")
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--max-length", type=int, default=1536)
    args = parser.parse_args()

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU topilmadi!")

    torch.cuda.reset_peak_memory_stats()
    vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3)
    print(f"GPU: {torch.cuda.get_device_name(0)} ({vram_gb:.2f} GB VRAM) | bf16={torch.cuda.is_bf16_supported()}")

    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL_ID, local_files_only=True, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    raw_ds = load_dataset("json", data_files={"train": str(TRAIN_FILE), "validation": str(VAL_FILE)})

    def format_chat(example: dict) -> dict:
        text = tokenizer.apply_chat_template(example["messages"], tokenize=False, add_generation_prompt=False)
        return {"text": text}

    ds = raw_ds.map(format_chat, remove_columns=raw_ds["train"].column_names)

    # Check actual token lengths & truncation rate
    lens = [len(tokenizer(x["text"], add_special_tokens=False)["input_ids"]) for x in ds["train"]]
    truncated = sum(1 for l in lens if l > args.max_length)
    print(f"Token stats (train={len(lens)}): min={min(lens)}, p50={sorted(lens)[len(lens)//2]}, max={max(lens)}, >{args.max_length}={truncated}")

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.bfloat16,
    )

    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL_ID,
        local_files_only=True,
        quantization_config=bnb_config,
        device_map={"": 0},
        dtype=torch.bfloat16,
        use_kernels=False,
        trust_remote_code=True,
    )
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model.config.use_cache = False

    lora_config = LoraConfig(
        r=16,
        lora_alpha=32,
        lora_dropout=0.0,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )

    out_dir = STRESS_OUT_DIR if args.stress_test else LORA_OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    sft_kwargs = dict(
        output_dir=str(out_dir),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=1,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=8,
        learning_rate=1e-4,
        lr_scheduler_type="cosine",
        warmup_steps=1 if args.stress_test else 5,
        weight_decay=0.01,
        max_grad_norm=1.0,
        logging_steps=1 if args.stress_test else 5,
        eval_strategy="no" if args.stress_test else "steps",
        eval_steps=10,
        save_strategy="no" if args.stress_test else "steps",
        save_steps=10,
        save_total_limit=2,
        load_best_model_at_end=False if args.stress_test else True,
        metric_for_best_model="eval_loss",
        bf16=True,
        fp16=False,
        optim="paged_adamw_8bit",
        gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False},
        max_length=args.max_length,
        dataset_text_field="text",
        report_to="none",
        seed=42,
    )
    if args.stress_test:
        sft_kwargs["max_steps"] = 4  # 4 * 8 = 32 micro-steps

    trainer = SFTTrainer(
        model=model,
        args=SFTConfig(**sft_kwargs),
        train_dataset=ds["train"],
        eval_dataset=ds["validation"],
        peft_config=lora_config,
        processing_class=tokenizer,
    )

    t0 = time.perf_counter()
    res = trainer.train()
    elapsed = time.perf_counter() - t0
    peak_vram_gb = torch.cuda.max_memory_allocated() / (1024**3)
    metrics = dict(res.metrics)
    metrics["wall_sec"] = round(elapsed, 2)
    metrics["peak_vram_gb"] = round(peak_vram_gb, 3)

    if not args.stress_test:
        eval_m = trainer.evaluate()
        metrics["final_eval_loss"] = eval_m.get("eval_loss")

    trainer.model.save_pretrained(str(out_dir))
    tokenizer.save_pretrained(str(out_dir))
    (out_dir / "training_metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print("DONE:", json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
