"""
QLoRA Fine-Tuning for Qwen/Qwen3.5-2B on SFT v2 (Multi-Code & Logical Reasoning)
with strict anti-overfitting telemetry (train vs val vs unseen OOD),
completion-only loss masking, and hybrid GatedDeltaNet + Attention LoRA targeting.
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
from typing import Any

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import torch
from datasets import load_dataset
from peft import LoraConfig, TaskType, prepare_model_for_kbit_training
from transformers import (
    AutoTokenizer,
    BitsAndBytesConfig,
    EarlyStoppingCallback,
    Qwen3_5ForConditionalGeneration,
    TrainerCallback,
)
from trl import SFTConfig, SFTTrainer

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE_MODEL_DIR = ROOT / "models" / "base" / "Qwen3.5-2B"
DATA_DIR = ROOT / "data" / "training"
LORA_OUT_DIR = ROOT / "models" / "qwen35_2b_lora_uz"

TARGET_LEAFS = frozenset({
    # Full attention (every 4th layer)
    "q_proj", "k_proj", "v_proj", "o_proj",
    # GatedDeltaNet linear attention (3 out of 4 layers)
    "in_proj_qkv", "in_proj_z", "in_proj_b", "in_proj_a", "out_proj",
    # SwiGLU MLP (all 24 layers)
    "gate_proj", "up_proj", "down_proj",
})


class AntiOverfitMonitorCallback(TrainerCallback):
    """Logs train_loss vs eval_val_loss vs eval_ood_loss and detects overfitting gaps."""

    def __init__(self, out_dir: pathlib.Path) -> None:
        self.out_dir = out_dir
        self.history: list[dict[str, Any]] = []
        self.last_train_loss: float | None = None

    def on_log(self, args, state, control, logs=None, **kwargs):
        if not logs:
            return
        if "loss" in logs and "eval_val_loss" not in logs:
            self.last_train_loss = float(logs["loss"])
            print(
                f"[STEP {state.global_step:4d}] train_loss={self.last_train_loss:.4f} | "
                f"lr={logs.get('learning_rate', 0.0):.2e}",
                flush=True,
            )

    def on_evaluate(self, args, state, control, metrics=None, **kwargs):
        if not metrics:
            return
        # HF Trainer calls on_evaluate once per eval split or combined; accumulate per step
        rec = next((r for r in self.history if r["step"] == state.global_step), None)
        if rec is None:
            rec = {"step": state.global_step, "epoch": round(float(state.epoch or 0.0), 3), "train_loss": self.last_train_loss}
            self.history.append(rec)

        for k in ("eval_val_loss", "eval_ood_loss", "eval_loss"):
            if k in metrics:
                rec[k] = round(float(metrics[k]), 4)

        if "eval_val_loss" in rec and "eval_ood_loss" in rec:
            tr = rec.get("train_loss")
            gap_val = round(rec["eval_val_loss"] - tr, 4) if tr is not None else None
            gap_ood = round(rec["eval_ood_loss"] - tr, 4) if tr is not None else None
            rec["gap_val_minus_train"] = gap_val
            rec["gap_ood_minus_train"] = gap_ood
            flag = "OK"
            if gap_ood is not None and gap_ood > 0.35:
                flag = "WARN_GENERALIZATION_GAP"
            print(
                f"[EVAL step={state.global_step:4d} ep={rec['epoch']}] "
                f"train={tr} | val={rec['eval_val_loss']} | ood={rec['eval_ood_loss']} | "
                f"gap_val={gap_val} | gap_ood={gap_ood} | status={flag}",
                flush=True,
            )
            (self.out_dir / "overfit_history.json").write_text(
                json.dumps(self.history, indent=2), encoding="utf-8"
            )


def discover_hybrid_lora_targets(model: torch.nn.Module) -> list[str]:
    """Select ONLY language_model.layers.* linear projections (excluding visual & mtp)."""
    targets: list[str] = []
    for name, mod in model.named_modules():
        if "language_model.layers." not in name:
            continue
        leaf = name.split(".")[-1]
        if leaf in TARGET_LEAFS and (
            isinstance(mod, torch.nn.Linear) or "4bit" in type(mod).__name__.lower()
        ):
            targets.append(name)
    targets = sorted(set(targets))
    if len(targets) == 0:
        raise RuntimeError("No hybrid language_model linear modules found for LoRA!")
    return targets


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--data-prefix", default="sft_v2")
    parser.add_argument("--base-model", default=str(BASE_MODEL_DIR))
    parser.add_argument("--out-dir", default=str(LORA_OUT_DIR))
    parser.add_argument("--max-steps", type=int, default=150)
    parser.add_argument("--eval-steps", type=int, default=35)
    parser.add_argument("--grad-accum", type=int, default=8)
    parser.add_argument("--lr", type=float, default=1.6e-4)
    args = parser.parse_args()

    out_dir = pathlib.Path(args.out_dir)
    assert torch.cuda.is_available(), "CUDA GPU is required for QLoRA training."
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"GPU: {torch.cuda.get_device_name(0)} | Free VRAM: {torch.cuda.mem_get_info()[0] / 1e9:.2f} GB")

    tokenizer = AutoTokenizer.from_pretrained(str(args.base_model), local_files_only=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    ds = load_dataset(
        "json",
        data_files={
            "train": str(DATA_DIR / f"{args.data_prefix}_train.jsonl"),
            "val": str(DATA_DIR / f"{args.data_prefix}_val.jsonl"),
            "ood": str(DATA_DIR / f"{args.data_prefix}_ood_test.jsonl"),
        },
    )
    print(f"Loaded {args.data_prefix} splits -> train={len(ds['train'])}, val={len(ds['val'])}, ood={len(ds['ood'])}")

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )
    model = Qwen3_5ForConditionalGeneration.from_pretrained(
        str(args.base_model),
        quantization_config=bnb_config,
        device_map={"": 0},
        use_kernels=False,
        local_files_only=True,
    )
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)

    # Explicitly verify non-language components remain frozen
    for pname, param in model.named_parameters():
        if "language_model.layers." not in pname:
            param.requires_grad = False

    target_modules = discover_hybrid_lora_targets(model)
    print(f"Discovered {len(target_modules)} hybrid LoRA target modules across 24 GatedDeltaNet + FullAttn + MLP layers.")

    lora_config = LoraConfig(
        r=16,
        lora_alpha=32,
        lora_dropout=0.08,
        bias="none",
        task_type=TaskType.CAUSAL_LM,
        target_modules=target_modules,
    )

    # Stratified eval subset during training for fast continuous anti-overfit checks; full val/ood run at end
    val_eval = ds["val"].select(range(min(60, len(ds["val"]))))
    ood_eval = ds["ood"].select(range(min(60, len(ds["ood"]))))

    training_args = SFTConfig(
        output_dir=str(out_dir),
        num_train_epochs=2,
        max_steps=args.max_steps,
        per_device_train_batch_size=1,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=args.grad_accum,
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        warmup_steps=max(10, args.max_steps // 10),
        weight_decay=0.03,
        max_grad_norm=0.8,
        logging_steps=10,
        eval_strategy="steps",
        eval_steps=args.eval_steps,
        save_strategy="steps",
        save_steps=args.eval_steps,
        save_total_limit=3,
        load_best_model_at_end=True,
        metric_for_best_model="eval_val_loss",
        greater_is_better=False,
        bf16=True,
        fp16=False,
        optim="paged_adamw_8bit",
        gradient_checkpointing=True,
        gradient_checkpointing_kwargs={"use_reentrant": False},
        max_length=1536,
        completion_only_loss=True,
        assistant_only_loss=False,
        dataset_num_proc=1,
        report_to="none",
        seed=42,
    )

    monitor_cb = AntiOverfitMonitorCallback(out_dir)
    early_stop_cb = EarlyStoppingCallback(early_stopping_patience=3, early_stopping_threshold=0.002)

    trainer = SFTTrainer(
        model=model,
        args=training_args,
        train_dataset=ds["train"],
        eval_dataset={"val": val_eval, "ood": ood_eval},
        peft_config=lora_config,
        processing_class=tokenizer,
        callbacks=[monitor_cb, early_stop_cb],
    )

    # Verify completion-only loss masking BEFORE running training
    sample0 = trainer.train_dataset[0]
    cmask = sample0.get("completion_mask")
    if cmask is not None:
        prompt_toks = sum(1 for m in cmask if m == 0)
        comp_toks = sum(1 for m in cmask if m == 1)
        print(f"Mask check sample[0]: total={len(cmask)} | prompt_masked={prompt_toks} | completion_trained={comp_toks}")
        assert comp_toks > 15 and prompt_toks > 50, "Invalid completion mask detected!"

    trainer.model.print_trainable_parameters()

    print("Starting Qwen3.5-2B Hybrid QLoRA training with anti-overfitting watch...", flush=True)
    train_result = trainer.train()
    metrics = dict(train_result.metrics)

    val_metrics = trainer.evaluate(eval_dataset=ds["val"], metric_key_prefix="final_val")
    ood_metrics = trainer.evaluate(eval_dataset=ds["ood"], metric_key_prefix="final_ood")
    metrics.update(val_metrics)
    metrics.update(ood_metrics)
    metrics["best_model_checkpoint"] = getattr(trainer.state, "best_model_checkpoint", None)
    metrics["best_val_loss"] = getattr(trainer.state, "best_metric", None)
    metrics["overfit_history"] = monitor_cb.history

    trainer.model.save_pretrained(str(out_dir))
    tokenizer.save_pretrained(str(out_dir))
    (out_dir / "training_metrics.json").write_text(
        json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print("TRAINING COMPLETE! Final Summary:", json.dumps({
        "best_val_loss": metrics["best_val_loss"],
        "final_val_loss": metrics.get("final_val_loss"),
        "final_ood_loss": metrics.get("final_ood_loss"),
        "best_checkpoint": metrics["best_model_checkpoint"],
    }, indent=2), flush=True)


if __name__ == "__main__":
    main()
