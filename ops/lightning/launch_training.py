"""
ops/lightning/launch_training.py — ADIM 3+4+5 tek akışta:
Studio başlat (L40S fallback) → dosya yükle → pip install → eğitimi nohup ile başlat → doğrula.

Kullanım: python ops/lightning/launch_training.py
Kredi/ödeme engeli hâlâ varsa başlatma adımında net hata verir.
"""
from __future__ import annotations

import os
import sys
import time
import traceback
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[2]

# --- .env yükle (değerler yazdırılmaz) ---
for line in (ROOT / ".env").read_text(encoding="utf-8", errors="replace").splitlines():
    if "=" in line and not line.strip().startswith("#"):
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if k and v:
            os.environ.setdefault(k, v)
os.environ.setdefault("LIGHTNING_USER_ID", "8d2806ca-6efc-4030-9625-cd6f2ae58f50")

from lightning_sdk import Machine, Studio  # noqa: E402
from lightning_sdk.utils.resolve import _get_authed_user  # noqa: E402

DATA_LOCAL = ROOT / "data" / "real_math_master_dataset_v5_gold.jsonl"
TRAIN_LOCAL = ROOT / "ops" / "lightning" / "train_qlora.py"
REQS_LOCAL = ROOT / "ops" / "lightning" / "requirements.txt"


def sh(cmd: str) -> str:
    res = studio.run(cmd)
    out = (res or "").strip() if isinstance(res, str) else str(res)
    print(f"  $ {cmd}\n    {out.splitlines()[-1] if out else '(bos)'}", flush=True)
    return out


print("=== 1) Kimlik + Studio ===")
u = _get_authed_user()
os.environ["LIGHTNING_USERNAME"] = u.name
print(f"Kullanici: {u.name} | teamspace: general")
studio = Studio(name="reinmann-qlora-27b", teamspace="general",
                user=u.name, create_ok=True)
print(f"Studio: {studio.name} (durum: {studio.status})")

status = str(studio.status).lower()
if "not running" in status or "stopped" in status:
    print("=== 2) Makine baslatma (fallback zinciri) ===")
    baslatildi = False
    for isim, machine in [("L40S", Machine.L40S), ("A100_40GB", Machine.A100_40GB),
                           ("H100", Machine.H100), ("L40", getattr(Machine, "L40", None))]:
        if machine is None:
            continue
        try:
            print(f"  Deneme: {isim} ...")
            studio.start(machine=machine)
            print(f"  BASARILI: {isim} uzerinde CALISIYOR")
            baslatildi = True
            break
        except Exception as exc:
            print(f"  {isim}: {type(exc).__name__}: {str(exc)[:100]}")
    if not baslatildi:
        print("\nBLOK: Hicbir makine baslatilamadi (kredi/odeme veya makine destegi).")
        sys.exit(2)
else:
    print("Studio zaten calisiyor.")

print("=== 3) Klasorler ===")
sh("mkdir -p data checkpoints logs")

print("=== 4) Dosya yukleme (train_qlora.py + requirements + v5-Gold) ===")
t0 = time.time()
studio.upload(str(TRAIN_LOCAL), remote_path="./")
studio.upload(str(REQS_LOCAL), remote_path="./")
studio.upload(str(DATA_LOCAL), remote_path="data/")
print(f"  Yuklendi ({time.time()-t0:.0f} sn): train_qlora.py, requirements.txt, "
      f"v5_gold ({DATA_LOCAL.stat().st_size/1e6:.1f} MB)")

print("=== 5) Bagimliliklar ===")
sh("pip install -q -r requirements.txt 2>&1 | tail -2")
sh("python -c \"import torch, transformers, peft, bitsandbytes; print('deps OK:', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'no-gpu')\"")

print("=== 6) Egitimi ASENKRON baslat (nohup) ===")
sh("nohup python train_qlora.py > logs/train.log 2>&1 & echo LAUNCHED_$!")
time.sleep(20)
print("=== 7) Dogrulama (ilk log satirlari) ===")
sh("tail -12 logs/train.log 2>/dev/null || echo 'log henuz olusmadi'")
sh("ps aux | grep -c '[t]rain_qlora.py' || true")
print(f"\nURL: {studio.url}")
print("LAUNCH TAMAM.")
