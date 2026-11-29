"""
scripts/convert_to_parquet.py — Converts clean JSONL dataset to compressed Parquet format.
Provides ~10x faster I/O and streaming capabilities on Kaggle TPU workers.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
import pandas as pd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"


def extract_normalized_record(raw_item: dict, idx: int) -> dict:
    """Normalizes heterogeneous math problems into standard columns."""
    pid = str(raw_item.get("problem_id") or raw_item.get("id") or f"PROB_{idx+1:05d}")
    src = str(raw_item.get("source") or "reinmann_math_curated")

    # Extract question / input
    if "question" in raw_item:
        q = str(raw_item["question"])
    elif "problem" in raw_item:
        q = str(raw_item["problem"])
    elif "nl_statement" in raw_item:
        q = str(raw_item["nl_statement"])
    elif "messages" in raw_item and raw_item["messages"]:
        user_msgs = [m["content"] for m in raw_item["messages"] if m.get("role") == "user"]
        q = user_msgs[0] if user_msgs else str(raw_item["messages"][0].get("content", ""))
    else:
        q = str(raw_item)

    # Extract answer / solution
    if "answer" in raw_item:
        a = str(raw_item["answer"])
    elif "standard_solution" in raw_item:
        a = str(raw_item["standard_solution"])
    elif "formal_statement" in raw_item:
        a = str(raw_item["formal_statement"])
    elif "messages" in raw_item and len(raw_item["messages"]) > 1:
        asst_msgs = [m["content"] for m in raw_item["messages"] if m.get("role") == "assistant"]
        a = asst_msgs[-1] if asst_msgs else str(raw_item["messages"][-1].get("content", ""))
    else:
        a = ""

    return {
        "problem_id": pid,
        "source": src,
        "question": q,
        "answer": a,
        "raw_json": json.dumps(raw_item, ensure_ascii=False)
    }


def convert_jsonl_to_parquet() -> Path:
    input_path = DATA_DIR / "clean_dataset_for_kaggle.jsonl"
    output_path = DATA_DIR / "clean_dataset.parquet"

    records = []
    with open(input_path, "r", encoding="utf-8") as f:
        for idx, line in enumerate(f):
            if not line.strip():
                continue
            item = json.loads(line)
            records.append(extract_normalized_record(item, idx))

    df = pd.DataFrame(records)
    df.to_parquet(output_path, engine="pyarrow", compression="snappy", index=False)

    size_mb = output_path.stat().st_size / (1024 * 1024)
    raw_size_mb = input_path.stat().st_size / (1024 * 1024)

    print("=" * 60)
    print("📦 PARQUET CONVERSION SUCCESSFUL")
    print("=" * 60)
    print(f"✅ Toplam satır sayısı: {len(df)}")
    print(f"📊 Orijinal JSONL boyutu: {raw_size_mb:.2f} MB")
    print(f"⚡ Parquet boyutu (Snappy): {size_mb:.2f} MB")
    print(f"💾 Kayıt yeri: {output_path}")
    print("=" * 60)
    return output_path


if __name__ == "__main__":
    convert_jsonl_to_parquet()
