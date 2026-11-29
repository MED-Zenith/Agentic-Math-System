"""
scripts/pre_upload_filter.py — Pre-filters math dataset locally before Kaggle upload.
Eliminates runtime contamination checks in Kaggle TPU workers.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"


def filter_and_clean() -> Path:
    input_path = DATA_DIR / "real_math_master_dataset.jsonl"
    output_path = DATA_DIR / "clean_dataset_for_kaggle.jsonl"

    contamination_patterns = [
        "aime 2026",
        "aime_2026",
        "aime2026",
        "2026 aime",
        "aime_26",
        "frontiermath tier 4 test",
        "proofbench test split",
    ]

    clean_count = 0
    contaminated_count = 0

    with open(input_path, "r", encoding="utf-8") as fin, open(output_path, "w", encoding="utf-8") as fout:
        for line in fin:
            if not line.strip():
                continue
            low = line.lower()
            if any(p in low for p in contamination_patterns):
                contaminated_count += 1
                continue
            fout.write(line.strip() + "\n")
            clean_count += 1

    print("=" * 60)
    print("🧹 LOCAL PRE-UPLOAD CONTAMINATION AUDIT")
    print("=" * 60)
    print(f"✅ Temiz örnek sayısı: {clean_count}")
    print(f"❌ Contaminated (filtrelenen): {contaminated_count}")
    print(f"📦 Temizlenmiş çıktı: {output_path}")
    print("=" * 60)
    return output_path


if __name__ == "__main__":
    filter_and_clean()
