"""Checkpoint <-> sinif ANAHTAR uyumlulugu (agirlik indirilmeden).

Girdi: tools/probe_ckpt_header.py'nin yazdigi F:\\hf_cache\\ckpt_keys.json
Bu dosya model.safetensors'in BASLIGINDAN okundu; 8.4 GB indirilmedi.

NEDEN BU AYRIM ONEMLI
  Iki hata bicimi vardir ve BIRBIRINE ZIT sonuc verir:
    * "unexpected keys"  -> sinif tanimiyor, SESSIZCE yok sayar.
                            Zararsiz (vision kulesi icin zaten isterdik).
    * "missing keys"      -> checkpoint'te YOK, RASTGELE baslatilir.
                            HATA VERMEZ. Model sessizce YANLIS uretir.
                            En tehlikeli durum: testler yesil gecer.
  Bu yuzden siralama onemli. Asagida en tehlikeli olan ayrica
  isaretlenir.

UC SORU
  1) Sinifin bekledigi her anahtar checkpoint'te var mi?  (KRITIK)
  2) Checkpoint'teki her anahtar sinif tarafindan taniniyor mu? (zararsiz)
  3) transformers donustirme haritasi kullaniyor mu?
     (varsa yukaridaki 1 ve 2 ham adlarla gecersiz sayilir)

Ek: parametre sayisi SIFIR YUKLEME ile safetensors sekillerinden
    hesaplanir. Metin/vision ayrimi da buradan cikar.
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

os.environ.setdefault("HF_HOME", r"F:\hf_cache")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO = "ben072292/Qwen3.5-4B-Base-mixed-math-v3"
KEYS_FILE = Path(r"F:\hf_cache\ckpt_keys.json")

R = {"ok": {}, "bad": {}, "info": {}}


def m(name, cond, detail=""):
    R["ok" if cond else "bad"][name] = detail or bool(cond)
    print(f"  [{'OK ' if cond else 'HATA'}] {name}"
          + (f"  -> {detail}" if detail else ""))
    return cond


print("=" * 70)
print("CHECKPOINT <-> SINIF ANAHTAR UYUMLULUGU (agirlik indirilmedi)")
print("=" * 70)

if not KEYS_FILE.exists():
    print(f"HATA: {KEYS_FILE} yok. Once calistir: python tools/probe_ckpt_header.py")
    sys.exit(1)

blob = json.loads(KEYS_FILE.read_text(encoding="utf-8"))
ck_keys = set(blob["keys"])
shapes = blob["shapes"]
print(f"\ncheckpoint tensor sayisi : {len(ck_keys)}")
R["info"]["checkpoint_tensors"] = len(ck_keys)

# --- 1) parametre sayisi (SIFIR yukleme) ---------------------------------
print("\n>> 1) parametre sayisi (safetensors sekillerinden, HESAPLANDI)")


def nparam(sh):
    n = 1
    for d in sh:
        n *= d
    return n


DT = {"BF16": 2, "F16": 2, "F32": 4, "I64": 8, "I32": 4, "U8": 1, "F8_E4M3": 1}


def group(k):
    if "visual" in k:
        return "vision"
    if k.startswith("model.language_model") or k.startswith("model.layers"):
        return "text"
    return "other"


g_n = Counter()
g_t = Counter()
g_bytes = Counter()
for k, sh in shapes.items():
    g = group(k)
    g_n[g] += nparam(sh)
    g_t[g] += 1
    g_bytes[g] += nparam(sh) * DT.get(blob["dtypes"].get(k, "BF16"), 2)

tot = sum(g_n.values())
for g in ("text", "vision", "other"):
    if g_t[g]:
        print(f"  {g:<7} {g_t[g]:>4} tensor  {g_n[g] / 1e9:>7.3f}B param  "
              f"{g_bytes[g] / 2**30:>6.2f} GB (fp16)")
print(f"  {'TOPLAM':<7} {sum(g_t.values()):>4} tensor  {tot / 1e9:>7.3f}B param  "
      f"{sum(g_bytes.values()) / 2**30:>6.2f} GB (fp16)")

R["info"].update({
    "text_params_B": round(g_n["text"] / 1e9, 3),
    "vision_params_B": round(g_n["vision"] / 1e9, 3),
    "total_params_B": round(tot / 1e9, 3),
    "text_gb_fp16": round(g_bytes["text"] / 2**30, 2),
    "vision_gb_fp16": round(g_bytes["vision"] / 2**30, 2),
    "vision_share_pct": round(100 * g_n["vision"] / max(tot, 1), 1),
    "lm_head_present": any("lm_head" in k for k in ck_keys),
})

# --- 2) sinifin bekledigi anahtarlar -------------------------------------
print("\n>> 2) sinifin bekledigi anahtarlar (kucuk config, agirlik YOK)")
import torch
import transformers
from transformers import AutoConfig, AutoModelForCausalLM

print(f"  transformers {transformers.__version__}")
cfg = AutoConfig.from_pretrained(REPO)
st = cfg.text_config
st.hidden_size = 128
st.intermediate_size = 256
st.num_hidden_layers = 2
st.head_dim = 32
if getattr(st, "layer_types", None):
    st.layer_types = ["linear_attention", "full_attention"]
try:
    cfg.vision_config = None
except Exception:  # noqa: BLE001
    pass
model = AutoModelForCausalLM.from_config(cfg, dtype=torch.float32)
cls_keys = set(model.state_dict().keys())
print(f"  sinif        : {type(model).__name__}")
print(f"  anahtar      : {len(cls_keys)}")
print(f"  ornek        : {sorted(cls_keys)[:3]}")
R["info"]["class"] = type(model).__name__
R["info"]["class_keys"] = len(cls_keys)

# --- 3) donustirme haritasi ----------------------------------------------
print("\n>> 3) donustirme haritasi")
mapping = getattr(model, "_checkpoint_conversion_mapping", None)
R["info"]["conversion_mapping"] = mapping
if mapping:
    print(f"  HARITA VAR: {mapping}")
else:
    print("  harita YOK")

# --- 4) karsilastirma ----------------------------------------------------
def pattern(k: str) -> str:
    return re.sub(r"\.\d+\.", ".N.", k)


def apply_map(keys):
    if not mapping:
        return {pattern(k) for k in keys}
    rx = re.compile("|".join(re.escape(k) for k in sorted(mapping, key=len,
                                                          reverse=True)))
    return {pattern(rx.sub(lambda mo: mapping[mo.group(0)], k)) for k in keys}


ck_pat = apply_map(ck_keys)
cls_pat = {pattern(k) for k in cls_keys}
only_ck = sorted(ck_pat - cls_pat)
only_cls = sorted(cls_pat - ck_pat)

print("\n>> 4) karsilastirma (harita UYGULANDI)" if mapping
      else "\n>> 4) karsilastirma (ham adlar)")
print(f"  checkpoint kaliplari : {len(ck_pat)}")
print(f"  sinif kaliplari     : {len(cls_pat)}")
print(f"  yalnizca checkpoint : {len(only_ck)}   (sinif tanimiyor -> YOKSAYILIR)")
print(f"  yalnizca sinif      : {len(only_cls)}   (checkpoint'te YOK -> KIRIK)")

if only_ck:
    print("\n  -- yalnizca checkpoint (zararsiz) --")
    for k in only_ck[:10]:
        print(f"     {k}")
    if len(only_ck) > 10:
        print(f"     ... +{len(only_ck) - 10} daha")
    print(f"     gruplar: {dict(Counter('.'.join(k.split('.')[:3]) for k in only_ck))}")

if only_cls:
    print("\n  -- yalnizca sinif (TEHLIKELI) --")
    for k in only_cls[:10]:
        print(f"     {k}")
    if len(only_cls) > 10:
        print(f"     ... +{len(only_cls) - 10} daha")

# --- 5) karar ------------------------------------------------------------
print("\n>> 5) KARAR")
vis_only = [k for k in only_ck if "vis" in k]
m("vision anahtarlari yok sayilacak (istenen durum)", bool(vis_only),
  f"{len(vis_only)} visual kalip")
m("KRITIK: eksik metin anahtari YOK", not only_cls,
  "0 eksik" if not only_cls else f"{len(only_cls)} eksik -> RASTGELE BASLATILIR")
m("lm_head checkpoint'te yok (tied embeddings)", not R["info"]["lm_head_present"],
  "sinif embed_tokens'i cikti projeksiyonu olarak kullanir")

if only_cls:
    print("\n  SONUÇ: AutoModelForCausalLM BU CHECKPOINT'I SAGLIKLI YUKLEMEZ.")
    print("  Eksik anahtarlar RASTGELE baslatilir; hata vermez, yanlis uretir.")
    print("  Kaggle notebook'unda AutoModelForImageTextToText denenmeli")
    print("  (torchvision + Pillow kurulumuyle).")
else:
    print("\n  SONUÇ: Anahtarlar uyumlu.")
    print("  AutoModelForCausalLM checkpoint'i yukleyecek; vision")
    print("  anahtarlari sessizce yok sayilacak (bu bizim istedigimiz).")
    print(f"  Metin {R['info']['text_gb_fp16']} GB + "
          f"vision {R['info']['vision_gb_fp16']} GB fp16.")

R["only_checkpoint_sample"] = only_ck[:15]
R["only_class_sample"] = only_cls[:15]
print("\n" + "=" * 70)
print(f"SONUC: {len(R['ok'])} gecti, {len(R['bad'])} kaldi")
for k, v in R["bad"].items():
    print(f"  - {k}: {v}")
print("=" * 70)
sys.exit(0 if not R["bad"] else 1)
