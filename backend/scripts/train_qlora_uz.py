"""
4-bit QLoRA fine-tuning script for Qwen/Qwen3-4B-Instruct-2507 on RTX 4060 (8 GB VRAM).
Trains on the full-coverage 2026 Uzbekistan Constitution SFT dataset (data/training/sft_train.jsonl).
"""

from __future__ import annotations

import json
import os
import pathlib
import sys

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import torch
from datasets import load_dataset
from peft import LoraConfig, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import SFTConfig, SFTTrainer

ROOT = pathlib.Path(r"d:\model10101")
BASE_MODEL_ID = "Qwen/Qwen3-4B-Instruct-2507"
BASE_LOCAL_DIR = ROOT / "models" / "base" / "Qwen3-4B-Instruct-2507"
LORA_OUT_DIR = ROOT / "models" / "lora" / "konstitutsiya-qwen3-4b-lora"
TRAIN_FILE = ROOT / "data" / "training" / "sft_train.jsonl"
VAL_FILE = ROOT / "data" / "training" / "sft_val.jsonl"


def main() -> None:
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU topilmadi! Avval PyTorch CUDA versiyasini o'rnating.")

    vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3)
    print(f"GPU: {torch.cuda.get_device_name(0)} ({vram_gb:.2f} GB VRAM)")
    print(f"Train file: {TRAIN_FILE} ({sum(1 for _ in TRAIN_FILE.open(encoding='utf-8'))} examples)")

    model_source = str(BASE_LOCAL_DIR) if BASE_LOCAL_DIR.exists() else BASE_MODEL_ID
    print(f"Loading tokenizer & 4-bit model from: {model_source}")

    tokenizer = AutoTokenizer.from_pretrained(model_source, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.bfloat16,
    )

    model = AutoModelForCausalLM.from_pretrained(
        model_source,
        quantization_config=bnb_config,
        device_map={"": 0},
        dtype=torch.bfloat16,
        use_kernels=False,
        trust_remote_code=True,
    )

    # Save local copy of base config/weights if downloaded from HF for future offline merges
    if not BASE_LOCAL_DIR.exists():
        print(f"Caching tokenizer locally to {BASE_LOCAL_DIR}...")
        BASE_LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        tokenizer.save_pretrained(str(BASE_LOCAL_DIR))

    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model.config.use_cache = False

    lora_config = LoraConfig(
        r=16,
        lora_alpha=32,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=[
            "q_proj", "k_proj", "v_proj", "o_proj",
            "gate_proj", "up_proj", "down_proj",
        ],
    )

    raw_ds = load_dataset(
        "json",
        data_files={"train": str(TRAIN_FILE), "validation": str(VAL_FILE)},
    )

    def format_chat(example: dict) -> dict:
        text = tokenizer.apply_chat_template(
            example["messages"],
            tokenize=False,
            add_generation_prompt=False,
        )
        return {"text": text}

    ds = raw_ds.map(format_chat, remove_columns=raw_ds["train"].column_names)

    LORA_OUT_DIR.mkdir(parents=True, exist_ok=True)

    training_args = SFTConfig(
        output_dir=str(LORA_OUT_DIR),
        num_train_epochs=2,
        per_device_train_batch_size=1,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=8,
        learning_rate=1.8e-4,
        lr_scheduler_type="cosine",
        warmup_steps=18,
        weight_decay=0.01,
        logging_steps=10,
        eval_strategy="steps",
        eval_steps=50,
        save_strategy="steps",
        save_steps=50,
        save_total_limit=2,
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        bf16=True,
        fp16=False,
        optim="paged_adamw_8bit",
        gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False},
        max_length=1024,
        dataset_text_field="text",
        report_to="none",
        seed=42,
    )

    trainer = SFTTrainer(
        model=model,
        args=training_args,
        train_dataset=ds["train"],
        eval_dataset=ds["validation"],
        peft_config=lora_config,
        processing_class=tokenizer,
    )

    print("Starting QLoRA training across all 155 articles, 27 chapters, laws & situational cases...")
    train_result = trainer.train()
    metrics = train_result.metrics
    eval_metrics = trainer.evaluate()
    metrics["final_eval_loss"] = eval_metrics.get("eval_loss")

    trainer.model.save_pretrained(str(LORA_OUT_DIR))
    tokenizer.save_pretrained(str(LORA_OUT_DIR))
    (LORA_OUT_DIR / "training_metrics.json").write_text(
        json.dumps(metrics, indent=2), encoding="utf-8"
    )
    print("TRAINING COMPLETE! Metrics:", json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
