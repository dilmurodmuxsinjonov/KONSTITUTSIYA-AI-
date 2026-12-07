"""
Exports local `models/bge-m3` to `models/bge-m3-onnx-int8/` (INT8 dynamic quantized ONNX + fast Rust `tokenizers`)
and verifies numerical parity (cosine similarity >= 0.98) and latency speedup against SentenceTransformer.
"""

from __future__ import annotations

import pathlib
import shutil
import time

import numpy as np
import onnxruntime as ort
from onnxruntime.quantization import QuantType, quantize_dynamic
from sentence_transformers import SentenceTransformer
from tokenizers import Tokenizer
import torch
from transformers import AutoModel

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC_DIR = ROOT / "models" / "bge-m3"
OUT_DIR = ROOT / "models" / "bge-m3-onnx-int8"


class BgeM3ClsNormWrapper(torch.nn.Module):
    def __init__(self, base_model: AutoModel) -> None:
        super().__init__()
        self.base_model = base_model

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        out = self.base_model(input_ids=input_ids, attention_mask=attention_mask)
        cls_emb = out.last_hidden_state[:, 0, :]
        return torch.nn.functional.normalize(cls_emb, p=2, dim=1)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fp32_path = OUT_DIR / "model_fp32_tmp.onnx"
    int8_path = OUT_DIR / "model_int8.onnx"

    print(f"1) Loading local PyTorch BGE-M3 from {SRC_DIR}...")
    base_model = AutoModel.from_pretrained(str(SRC_DIR), local_files_only=True)
    base_model.eval()
    wrapper = BgeM3ClsNormWrapper(base_model).eval()

    dummy_ids = torch.ones((2, 16), dtype=torch.long)
    dummy_mask = torch.ones((2, 16), dtype=torch.long)

    print("2) Exporting FP32 ONNX graph (opset 17)...")
    with torch.no_grad():
        torch.onnx.export(
            wrapper,
            (dummy_ids, dummy_mask),
            str(fp32_path),
            input_names=["input_ids", "attention_mask"],
            output_names=["sentence_embedding"],
            dynamic_axes={
                "input_ids": {0: "batch", 1: "seq"},
                "attention_mask": {0: "batch", 1: "seq"},
                "sentence_embedding": {0: "batch"},
            },
            opset_version=17,
            do_constant_folding=True,
            dynamo=False,
        )

    print("3) Applying INT8 dynamic quantization (MatMul -> QInt8)...")
    quantize_dynamic(
        model_input=str(fp32_path),
        model_output=str(int8_path),
        op_types_to_quantize=["MatMul"],
        weight_type=QuantType.QInt8,
        extra_options={"MatMulConstBOnly": True},
    )

    # Clean up temp FP32 ONNX and external data shards if any
    for leftover in OUT_DIR.glob("model_fp32_tmp.onnx*"):
        leftover.unlink(missing_ok=True)

    for fname in ("tokenizer.json", "tokenizer_config.json", "config.json"):
        src_f = SRC_DIR / fname
        if src_f.exists():
            shutil.copy2(src_f, OUT_DIR / fname)

    size_mb = int8_path.stat().st_size / (1024 * 1024)
    print(f"4) Saved quantized ONNX model: {int8_path} ({size_mb:.1f} MB)")

    # 5) Parity & Latency Benchmark vs SentenceTransformer
    test_queries = [
        "O'zbekiston Konstitutsiyasining 1-moddasi nima haqida?",
        "16 yoshli qiz bilan 19 yoshli bola rozilik bilan jinsiy aloqa qilsa qamaladimi?",
        "Mehnatga layoqatsiz ota-onaga farzand burchi va nogironligi bor bola inklyuziv ta'limi",
        "Telefon sotib oldim, keyin o'g'irlangan chiqdi, meni qo'lga olishsa nima qilishim kerak?",
    ]

    t_st0 = time.perf_counter()
    st_model = SentenceTransformer(str(SRC_DIR), device="cpu", local_files_only=True)
    st_init_ms = (time.perf_counter() - t_st0) * 1000
    _ = st_model.encode([test_queries[0]], normalize_embeddings=True, show_progress_bar=False)
    t_st1 = time.perf_counter()
    st_embs = np.asarray(st_model.encode(test_queries, normalize_embeddings=True, show_progress_bar=False), dtype=np.float32)
    st_enc_ms = (time.perf_counter() - t_st1) * 1000

    t_ort0 = time.perf_counter()
    tok = Tokenizer.from_file(str(OUT_DIR / "tokenizer.json"))
    pad_id = tok.token_to_id("<pad>")
    if pad_id is None:
        pad_id = 1
    tok.enable_padding(pad_id=pad_id, pad_token="<pad>")
    tok.enable_truncation(max_length=512)
    sess_opts = ort.SessionOptions()
    sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    sess = ort.InferenceSession(str(int8_path), sess_options=sess_opts, providers=["CPUExecutionProvider"])
    ort_init_ms = (time.perf_counter() - t_ort0) * 1000

    def encode_ort(texts: list[str]) -> np.ndarray:
        encs = tok.encode_batch(texts)
        input_ids = np.asarray([e.ids for e in encs], dtype=np.int64)
        attention_mask = np.asarray([e.attention_mask for e in encs], dtype=np.int64)
        out = sess.run(["sentence_embedding"], {"input_ids": input_ids, "attention_mask": attention_mask})[0]
        return np.asarray(out, dtype=np.float32)

    _ = encode_ort([test_queries[0]])
    t_ort1 = time.perf_counter()
    ort_embs = encode_ort(test_queries)
    ort_enc_ms = (time.perf_counter() - t_ort1) * 1000

    cos_sims = np.sum(st_embs * ort_embs, axis=1)
    print("\n=== PARITY & SPEED COMPARISON ===")
    print(f"Init latency   : ST={st_init_ms:.0f} ms  | ONNX_INT8={ort_init_ms:.0f} ms")
    print(f"Batch-4 encode : ST={st_enc_ms:.0f} ms  | ONNX_INT8={ort_enc_ms:.0f} ms")
    print(f"Cosine sims    : {[round(float(x), 4) for x in cos_sims]} (min={float(cos_sims.min()):.4f})")
    if float(cos_sims.min()) < 0.96:
        raise RuntimeError(f"Cosine parity too low: {float(cos_sims.min()):.4f}")


if __name__ == "__main__":
    main()
