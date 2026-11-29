"""
scripts/pre_tokenize_dataset.py — Pre-tokenizes math dataset locally for Kaggle TPU workers.
Eliminates 100% of runtime tokenization latency (0 seconds at training time).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
import numpy as np
from transformers import AutoTokenizer

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"

REINMANN_SPECIAL_TOKENS = [
    "<scratchpad>", "</scratchpad>",
    "<claim>", "</claim>",
    "<tool_request>", "</tool_request>",
    "<self_check>", "</self_check>",
    "<nc_violation>", "</nc_violation>",
    "<verified>", "<rejected>"
]


def pre_tokenize(max_length: int = 4096) -> Path:
    input_path = DATA_DIR / "clean_dataset_for_kaggle.jsonl"
    output_path = DATA_DIR / "tokenized_dataset.npy"

    print("=" * 60)
    print("⚡ PRE-TOKENIZING DATASET (LOCAL OFFLINE ENGINE)")
    print("=" * 60)
    print("1. Tokenizer yükleniyor (Qwen/Qwen2.5-Math-7B)...")
    t0 = time.time()
    tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen2.5-Math-7B", trust_remote_code=True)
    tokenizer.add_special_tokens({"additional_special_tokens": REINMANN_SPECIAL_TOKENS})
    print(f"   Tokenizer hazır ({time.time() - t0:.2f}s). Vocab: {len(tokenizer)}")

    print(f"2. {input_path} okunuyor ve tokenize ediliyor...")
    tokenized_records = []
    
    with open(input_path, "r", encoding="utf-8") as f:
        for idx, line in enumerate(f):
            if not line.strip():
                continue
            item = json.loads(line)
            
            # Format text
            if "messages" in item and item["messages"]:
                # Multiturn format
                text_parts = []
                for m in item["messages"]:
                    text_parts.append(f"<|im_start|>{m.get('role', 'user')}\n{m.get('content', '')}<|im_end|>")
                text = "\n".join(text_parts)
            elif "question" in item and "answer" in item:
                text = f"<|im_start|>user\n{item['question']}<|im_end|>\n<|im_start|>assistant\n{item['answer']}<|im_end|>"
            elif "problem" in item and "standard_solution" in item:
                text = f"<|im_start|>user\n{item['problem']}<|im_end|>\n<|im_start|>assistant\n{item['standard_solution']}<|im_end|>"
            elif "nl_statement" in item and "formal_statement" in item:
                text = f"<|im_start|>user\n{item['nl_statement']}<|im_end|>\n<|im_start|>assistant\n{item['formal_statement']}<|im_end|>"
            else:
                text = str(item)

            tokens = tokenizer(
                text,
                truncation=True,
                max_length=max_length,
                return_attention_mask=True
            )

            ids = tokens["input_ids"]
            mask = tokens["attention_mask"]

            tokenized_records.append({
                "problem_id": item.get("problem_id", f"PROB_{idx:05d}"),
                "input_ids": np.array(ids, dtype=np.int32),
                "attention_mask": np.array(mask, dtype=np.int8),
                "labels": np.array(ids, dtype=np.int32),
                "seq_len": len(ids)
            })

            if (idx + 1) % 500 == 0:
                print(f"   İşlendi: {idx + 1} / 3962 örnek...")

    tokenized_arr = np.array(tokenized_records, dtype=object)
    np.save(output_path, tokenized_arr, allow_pickle=True)

    size_mb = output_path.stat().st_size / (1024 * 1024)
    avg_len = sum(r["seq_len"] for r in tokenized_records) / len(tokenized_records)

    print("=" * 60)
    print("✅ PRE-TOKENIZATION TAMAMLANDI")
    print("=" * 60)
    print(f"✅ Toplam tokenize örnek: {len(tokenized_records)}")
    print(f"📊 Ortalama sequence uzunluğu: {avg_len:.1f} token")
    print(f"⚡ Kaydedilen NumPy dosya boyutu: {size_mb:.2f} MB")
    print(f"💾 Çıktı: {output_path}")
    print("=" * 60)
    return output_path


if __name__ == "__main__":
    pre_tokenize()
