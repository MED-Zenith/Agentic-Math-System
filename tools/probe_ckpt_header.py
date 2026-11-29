"""Checkpoint anahtarlarini 8.4 GB INDIRMEDEN okur.

NEDEN
  `model.safetensors.index.json` YOK (olculdu: depo tek parca
  model.safetensors, 8.455 GB). Index indirilemiyor.
  Xet tasiyicisi bu makinede ~66 KB/s ile surunuyor (xet logu:
  "connection struggling") -> tam indirme saatlerce surerdi.

  AMA safetensors bicimi soyle durur:
      [8 bayt: u64 little-endian header uzunlugu]
      [header uzunlugu bayt: JSON — TUM agirlik adlari ve sekilleri]
      [geri kalan: tensor verisi]
  Yani TUM anahtar listesi dosyanin BASINDA. HTTP Range istegiyle
  ilk birkac MB yeterlidir. 8.4 GB indirilmez.

  Bu, "tahmin etme" yerine "olc" ilkesinin ag uzerindeki karsiligi:
  ayni bilgi, indirmeden alinir.

Kullanim:  python tools/probe_ckpt_header.py
"""
from __future__ import annotations

import json
import os
import struct
import sys

os.environ.setdefault("HF_HOME", r"F:\hf_cache")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO = "ben072292/Qwen3.5-4B-Base-mixed-math-v3"
FILE = "model.safetensors"
NHEAD = 8 * 1024 * 1024          # 8 MB — baslik icin fazlasiyla yeterli
OUT = os.path.join(r"F:\hf_cache", "ckpt_keys.json")


def fetch_head(nbytes: int) -> bytes:
    import requests
    url = f"https://huggingface.co/{REPO}/resolve/main/{FILE}"
    r = requests.get(url, headers={"Range": f"bytes=0-{nbytes - 1}"},
                     stream=True, timeout=120, allow_redirects=True)
    r.raise_for_status()
    buf = bytearray()
    for chunk in r.iter_content(1 << 20):
        buf.extend(chunk)
        if len(buf) >= nbytes:
            break
    return bytes(buf[:nbytes])


print("=" * 70)
print("SAFETENSORS BASLIGI OKUMASI — agirlik indirilmez")
print("=" * 70)

data = fetch_head(NHEAD)
print(f"\n[indirilen ilk {len(data) / 2**20:.2f} MB]")

hlen = struct.unpack("<Q", data[:8])[0]
print(f"header uzunlugu : {hlen} bayt ({hlen / 2**20:.2f} MB)")

if hlen + 8 > len(data):
    print(f"HATA: baslik {hlen + 8} bayt istiyor, sadece {len(data)} alindi")
    print("      NHEAD buyutulmeli.")
    sys.exit(1)

header = json.loads(data[8:8 + hlen].decode("utf-8"))
keys = [k for k in header if k != "__metadata__"]
print(f"tensor sayisi   : {len(keys)}")
print(f"__metadata__    : {header.get('__metadata__')}")

with open(OUT, "w", encoding="utf-8") as f:
    json.dump({"keys": keys,
               "shapes": {k: header[k]["shape"] for k in keys},
               "dtypes": {k: header[k]["dtype"] for k in keys}},
              f, indent=1, ensure_ascii=False)
print(f"\nanahtar listesi yazildi: {OUT}")

# --- ozet -----------------------------------------------------------------
from collections import Counter

print("\n-- kok gruplari (ilk 3 bilesen) --")
for g, n in Counter(".".join(k.split(".")[:3]) for k in keys).most_common(12):
    print(f"  {n:5d}  {g}")

print("\n-- ilk 12 tam anahtar --")
for k in keys[:12]:
    print(f"  {k:<70} {header[k]['dtype']} {header[k]['shape']}")

vis = [k for k in keys if "vis" in k.lower()]
lang = [k for k in keys if "language_model" in k or k.startswith("model.layers")]
print(f"\nvision anahtari   : {len(vis)}")
print(f"language_model/.. : {len(lang)}")
if lang:
    print(f"  ornek: {lang[0]}")
    print(f"  ornek: {lang[len(lang) // 2]}")
print(f"lm_head           : {[k for k in keys if 'lm_head' in k]}")
print("=" * 70)
