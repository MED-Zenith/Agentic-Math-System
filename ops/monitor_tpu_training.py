"""
ops/monitor_tpu_training.py — Kaggle TPU eğitimi 10 dakikalık durum monitörü.

Kullanım (arkka planda):
    python ops/monitor_tpu_training.py --interval 600

Her döngüde:
  - `kaggle kernels status muhafz/reinmann-math-omega-27b-ultra-tpu-trainer`
    çıktısını zaman damgasıyla reports/tpu_training_monitor.log'a yazar.
  - Durum terminal'e ulaştığında (COMPLETE / ERROR / CANCELLED) kernel çıktısını
    ve loglarını reports/tpu_training_output/ altına bir kez indirir.

Token .env dosyasından okunur (değer asla log'a yazılmaz).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KERNEL = "muhafz/reinmann-math-omega-27b-ultra-tpu-trainer"
DATASET = "muhafz/reinmann-math-omega-real-dataset"
LOG = ROOT / "reports" / "tpu_training_monitor.log"
OUT_DIR = ROOT / "reports" / "tpu_training_output"

TERMINAL = ("complete", "error", "cancel")


def load_token() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("KAGGLE_API_TOKEN="):
            token = line.split("=", 1)[1].strip()
            if token:
                os.environ["KAGGLE_API_TOKEN"] = token
            return


def run_kaggle(args: list[str]) -> str:
    res = subprocess.run(
        ["kaggle", *args],
        capture_output=True, text=True, timeout=180,
    )
    out = (res.stdout or "").strip()
    err = (res.stderr or "").strip()
    return out if out else err


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {msg}\n")
    print(f"[{stamp}] {msg}", flush=True)


def fetch_output_once() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = run_kaggle(["kernels", "output", KERNEL, "-p", str(OUT_DIR)])
    log(f"CIKTI INDIRILDI -> {OUT_DIR.name}: {out.splitlines()[-1] if out else '(bos)'}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=int, default=600, help="saniye (varsayilan 600 = 10 dk)")
    ap.add_argument("--once", action="store_true", help="tek kontrol ve cik")
    args = ap.parse_args()

    load_token()
    log(f"MONITOR BASLADI: kernel={KERNEL} interval={args.interval}s")

    output_fetched = False
    while True:
        status = run_kaggle(["kernels", "status", KERNEL])
        log(f"KERNEL DURUMU: {status.replace(chr(10), ' | ')}")

        if any(t in status.lower() for t in TERMINAL) and not output_fetched:
            log("Terminal durum algilandi - kernel cikti/loglari indiriliyor...")
            fetch_output_once()
            output_fetched = True
            log("Monitor durdu (egitim sonuclandi). Daha fazlasi icin --interval ile yeniden baslatin.")
            return 0

        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
