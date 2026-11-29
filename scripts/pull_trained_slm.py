"""
scripts/pull_trained_slm.py — Downloads Trained REINMANN Qwen 3.5 SLM LoRA Weights from Kaggle

Usage:
  uv run python scripts/pull_trained_slm.py
"""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "models" / "reinmann-qwen35-slm"
KERNEL_ID = "muhafz/reinmann-slm-qwen35-trainer"


def main():
    print(f"Checking Kaggle kernel status for {KERNEL_ID}...")
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"

    res = subprocess.run(
        ["kaggle", "kernels", "status", KERNEL_ID],
        capture_output=True,
        text=True,
        env=env,
    )
    status_output = res.stdout.strip()
    print(f"Status: {status_output}")

    if "COMPLETE" in status_output:
        print(f"Kernel completed! Downloading weights to {OUTPUT_DIR}...")
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        download_res = subprocess.run(
            ["kaggle", "kernels", "output", KERNEL_ID, "-p", str(OUTPUT_DIR)],
            capture_output=True,
            text=True,
            env=env,
        )
        print(download_res.stdout)
        print(f"Download complete. Files in {OUTPUT_DIR}:")
        for f in OUTPUT_DIR.rglob("*"):
            if f.is_file():
                print(f"  - {f.relative_to(OUTPUT_DIR)} ({f.stat().st_size / 1024:.1f} KB)")
    elif "RUNNING" in status_output:
        print("Kernel is still running on Kaggle. Please wait a few minutes and re-run.")
    else:
        print(f"Kernel state: {status_output}")


if __name__ == "__main__":
    main()
