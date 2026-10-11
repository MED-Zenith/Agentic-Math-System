"""
ops/lightning/monitor_lightning.py — Lightning.ai QLoRA eğitimi 10 dakikalık monitör.

Kullanım (arka plan): python ops/lightning/monitor_lightning.py --interval 600

Kullanıcı taslağına göre iyileştirilen noktalar:
  - 'time.time() % 1800' hilesi yerine gerçek aralık sayaçları.
  - Terminal durumda Studio DURDURULUR (taslakta durdurulmuyordu → kota yakımı).
  - Checkpoint Kaggle yüklemesi: dataset yoksa önce 'create', sonra 'version'.
  - Anahtarlar .env'den okunur; değerler asla log'a yazılmaz.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "reports" / "lightning_monitor.log"
CKPT_STAGE = ROOT / "temp" / "ckpt_stage"
KAGGLE_DS = "muhafz/reinmann-qlora-checkpoints"

STUDIO_NAME = os.environ.get("REINMANN_STUDIO", "reinmann-qlora-27b")
TEAMSPACE = os.environ.get("REINMANN_TEAMSPACE", "general")


def log(msg: str) -> None:
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {msg}\n")
    print(f"[{stamp}] {msg}", flush=True)


def load_env() -> None:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and v:
                os.environ.setdefault(k, v)
    # Headless auth (ADIM 3 tanisindan): USER_ID + API_KEY Basic token gerekiyor.
    os.environ.setdefault(
        "LIGHTNING_USER_ID", "8d2806ca-6efc-4030-9625-cd6f2ae58f50")


def kaggle(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["kaggle", *args], capture_output=True, text=True,
                          timeout=600, env={**os.environ, "PYTHONUTF8": "1"})


def get_studio():
    from lightning_sdk import Studio
    from lightning_sdk.utils.resolve import _get_authed_user
    u = _get_authed_user()
    os.environ["LIGHTNING_USERNAME"] = u.name
    return Studio(name=STUDIO_NAME, teamspace=TEAMSPACE, user=u.name)


def run_in_studio(cmd: str) -> str:
    st = get_studio()
    res = st.run(cmd)
    return (res or "").strip() if isinstance(res, str) else str(res)


def sync_checkpoint_to_kaggle(studio, seen: set[str]) -> None:
    out = run_in_studio("ls -1 checkpoints/ 2>/dev/null | sort -V | tail -3")
    names = [n.strip() for n in out.splitlines() if n.strip()]
    fresh = [n for n in names if n not in seen]
    if not fresh:
        return
    latest = fresh[-1]
    log(f"Checkpoint bulundu: {latest} — indiriliyor...")
    CKPT_STAGE.mkdir(parents=True, exist_ok=True)
    local = CKPT_STAGE / latest
    try:
        studio.download(f"checkpoints/{latest}", local_path=str(local))
    except Exception as exc:  # noqa: BLE001
        log(f"Indirme hatasi ({latest}): {exc}")
        return
    seen.add(latest)

    meta = {"id": KAGGLE_DS, "title": "reinmann-qlora-checkpoints",
            "licenses": [{"name": "CC0-1.0"}]}
    (CKPT_STAGE / "dataset-metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    res = kaggle(["datasets", "version", "-p", str(CKPT_STAGE), "-m",
                  f"checkpoint {latest}"])
    if res.returncode != 0 and "does not exist" in (res.stdout + res.stderr).lower():
        log("Checkpoint dataset'i yok — olusturuluyor...")
        res = kaggle(["datasets", "create", "-p", str(CKPT_STAGE), "--dir-mode", "zip"])
    if res.returncode == 0:
        log(f"Checkpoint {latest} Kaggle'a yuklendi ({KAGGLE_DS}).")
    else:
        log(f"Kaggle yukleme hatasi: {(res.stderr or res.stdout)[:200]}")
    shutil.rmtree(local, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=int, default=600)
    ap.add_argument("--ckpt-interval", type=int, default=1800)
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()

    load_env()
    log(f"MONITOR BASLADI: studio={STUDIO_NAME} teamspace={TEAMSPACE} "
        f"interval={args.interval}s ckpt={args.ckpt_interval}s")

    studio = get_studio()
    last_ckpt = time.time()
    seen: set[str] = set()

    from lightning_sdk import Status  # noqa: PLC0415

    while True:
        try:
            status = studio.status
            log(f"STUDIO DURUMU: {status}")
        except Exception as exc:  # noqa: BLE001
            log(f"Durum sorgusu hatasi: {exc}")
            status = "unknown"

        if time.time() - last_ckpt >= args.ckpt_interval:
            try:
                sync_checkpoint_to_kaggle(studio, seen)
            except Exception as exc:  # noqa: BLE001
                log(f"Checkpoint senkron hatasi: {exc}")
            last_ckpt = time.time()

        if str(status) in {str(Status.Completed), str(Status.Failed), str(Status.Stopped)}:
            log(f"Egitim terminal durumda: {status}")
            try:
                out = run_in_studio("tail -40 logs/train.log 2>/dev/null || true")
                log(f"SON LOG SATirlari:\n{out}")
            except Exception as exc:  # noqa: BLE001
                log(f"Log cekme hatasi: {exc}")
            # KOTA KORUMASI: Studio'yu durdur (taslakta eksikti).
            try:
                studio.stop()
                log("Studio DURDURULDU (kota korumasi).")
            except Exception as exc:  # noqa: BLE001
                log(f"Studio durdurma hatasi (elle kontrol edin!): {exc}")
            return 0

        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
