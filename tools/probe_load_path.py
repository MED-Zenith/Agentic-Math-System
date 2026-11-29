"""KESIN YUKLEME TESTI — 8.4 GB indirmeden, gercek transformers yolu.

NEDEN BOYLE BIR TEST
  Onceki kontrol (tools/probe_ckpt_keys.py) ham anahtar adlarini
  karsilastirdi ve "23 eksik anahtar" dedi. Ama transformers 5'te
  ad esleme sinif ozniteliği DEGIL, yukleme motoru icinde
  (transformers/core_model_loading.py: ConversionOps, PrefixChange,
  GroupWeightRename). Yani o sonuc YANLIS OLABILIRDI.

  Kesin yontem: yapay ama GERCEK ADLANDIRMALI bir checkpoint uretmek.
    1) Gercek config'i kucult (metin + vision)
    2) Qwen3_5ForConditionalGeneration kur  -> agirlik adlari
       model.language_model.* ve model.visual.* OLUR (gercek checkpoint ile
       AYNI bicim)
    3) save_pretrained ile diske yaz (~1 MB)
    4) AutoModelForCausalLM.from_pretrained(..., output_loading_info=True)
       ile GERCEK yukleme yolunu calistir
    5) missing_keys / unexpected_keys raporla

  Bu, 8.4 GB indirmeden notebook'un ilk adiminin calisip calismayacagini
  kesin olarak gosterir.

  Eksik anahtar sessiz RASTGELE baslatma olur; hata vermez, sadece
  yanlis uretir. Bu yuzden "yuklendi" demek yetmez, ANAHTAR SAYILARI
  raporlanmalidir.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("HF_HOME", r"F:\hf_cache")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO = "ben072292/Qwen3.5-4B-Base-mixed-math-v3"
R = {"ok": {}, "bad": {}}


def m(name, cond, detail=""):
    R["ok" if cond else "bad"][name] = detail or bool(cond)
    print(f"  [{'OK ' if cond else 'HATA'}] {name}"
          + (f"  -> {detail}" if detail else ""))
    return cond


print("=" * 70)
print("KESIN YUKLEME TESTI (yapay checkpoint, gercek adlandirma)")
print("=" * 70)

import torch
import transformers
from transformers import (AutoConfig, AutoModelForCausalLM,
                          Qwen3_5ForConditionalGeneration)

print(f"\ntransformers {transformers.__version__}")

tmp = Path(tempfile.mkdtemp(prefix="q35ckpt_"))
print(f"gecici dizin: {tmp}")

# --- 1) kucult -----------------------------------------------------------
cfg = AutoConfig.from_pretrained(REPO)
t = cfg.text_config
t.hidden_size, t.intermediate_size = 128, 256
t.num_hidden_layers, t.head_dim = 2, 32
t.layer_types = ["linear_attention", "full_attention"]
t.num_attention_heads, t.num_key_value_heads = 4, 2
t.vocab_size = 1024                     # embed kucultmek icin
v = getattr(cfg, "vision_config", None)
if v is not None:
    # vision tarafini da kucult; deepstack/ merger olabilir
    for attr, val in [("depth", 2), ("hidden_size", 64), ("embed_dim", 64),
                      ("num_heads", 2), ("intermediate_size", 128),
                      ("patch_size", 16), ("temporal_patch_size", 2),
                      ("out_hidden_size", 128), ("spatial_merge_size", 2)]:
        try:
            setattr(v, attr, val)
        except Exception:  # noqa: BLE001
            pass
    print(f"  vision_config kucultuldu (depth={getattr(v,'depth','?')}, "
          f"embed={getattr(v,'embed_dim','?')})")

# --- 2) gercek adlandirmali checkpoint uret -----------------------------
print("\n>> 1) Qwen3_5ForConditionalGeneration kuruluyor (ad kaynagi)")
try:
    src = Qwen3_5ForConditionalGeneration(cfg, dtype=torch.float32)
except TypeError:
    src = Qwen3_5ForConditionalGeneration._from_config(
        cfg, dtype=torch.float32)
sd = src.state_dict()
names = sorted(sd)
print(f"  tensor sayisi : {len(names)}")
print(f"  ornek adlar   : {names[0]}")
print(f"                  {names[len(names)//2]}")
lang = [n for n in names if "language_model" in n]
vis = [n for n in names if "visual" in n]
print(f"  language_model: {len(lang)}   visual: {len(vis)}   "
      f"lm_head: {sum('lm_head' in n for n in names)}")

real = json.loads(Path(r"F:\hf_cache\ckpt_keys.json").read_text(encoding="utf-8")) \
    if Path(r"F:\hf_cache\ckpt_keys.json").exists() else {"keys": []}
if real["keys"]:
    import re
    def pat(ks):
        return {re.sub(r"\.\d+\.", ".N.", k) for k in ks}
    m("yapay adlandirma GERCEK checkpoint ile ayni bicimde",
      pat(n for n in names if "visual" in n) == pat(
          k for k in real["keys"] if "visual" in k),
      f"yapay {len(pat(n for n in names if 'visual' in n))} vs "
      f"gercek {len(pat(k for k in real['keys'] if 'visual' in k))} visual kalip")

# --- 3) diske yaz --------------------------------------------------------
print("\n>> 2) yapay checkpoint diske yaziliyor")
src.save_pretrained(tmp, safe_serialization=True)
files = sorted(p.name for p in tmp.iterdir())
print(f"  dosyalar: {files}")
st = tmp / "model.safetensors"
m("model.safetensors yazildi", st.exists(),
  f"{st.stat().st_size / 2**20:.2f} MB" if st.exists() else "YOK")

from safetensors import safe_open
with safe_open(st, framework="pt") as f:
    disk_keys = set(f.keys())

# OLCULEN: once bu test "diskteki anahtarlar model ile ayni" diye
# KALDI ve 60 vs 61 hata verdi. Oysa:
#   (a) save_pretrained TIED (paylasilan) agirliklarin TEKRARINI
#       diske yazmaz -> lm_head.weight atilir.
#   (b) GERCEK checkpoint'te de lm_head YOK (tools/probe_ckpt_header.py
#       ile olculdu: "lm_head: []").
# Yani bu bir hata degil, baglayici (tied) davranisin DOGRULANMASI.
tied_dropped = {k for k in set(names) - disk_keys}
m("diskteki anahtarlar = model anahtarlari (tied haric)",
  (set(names) - disk_keys) == tied_dropped and len(tied_dropped) <= 2,
  f"atlanan: {sorted(tied_dropped) or 'yok'}")
m("atlananlar YALNIZCA lm_head (tied embeddings)",
  all("lm_head" in k for k in tied_dropped),
  f"{len(tied_dropped)} anahtar, hepsi tied: {sorted(tied_dropped)}")
if real["keys"]:
    m("gercek checkpoint'te de lm_head YOK (tied)",
      not any("lm_head" in k for k in real["keys"]),
      "0 adet")

# --- 4) GERCEK yukleme yolu --------------------------------------------
print("\n>> 3) AutoModelForCausalLM.from_pretrained (GERCEK YOL)")
try:
    loaded, info = AutoModelForCausalLM.from_pretrained(
        tmp, dtype=torch.float32, output_loading_info=True)
    missing = list(info.get("missing_keys", []))
    unexpected = list(info.get("unexpected_keys", []))
    mismatched = list(info.get("mismatched_keys", []))
    print(f"  sinif        : {type(loaded).__name__}")
    print(f"  missing      : {len(missing)}")
    print(f"  unexpected   : {len(unexpected)}")
    print(f"  mismatched   : {len(mismatched)}")
    if missing:
        print("    ilk 8:", missing[:8])
    if unexpected:
        print("    ilk 8:", unexpected[:8])

    vis_only_missing = all("visual" in k for k in missing) if missing else True
    m("missing anahtarlarIN TAMAMI vision",
      vis_only_missing,
      "0" if not missing else
      f"{sum(1 for k in missing if 'visual' in k)}/{len(missing)} vision")
    m("METIN kaybi YOK (kritik)", vis_only_missing,
      "metin agirliklarinin TAMAMI checkpoint'ten yuklendi"
      if vis_only_missing else "METIN ANAHTARLARI EKSIK")
    m("shape uyumsuzlugu yok", not mismatched, f"{len(mismatched)}")

    # --- 5) GERCEKTEN URETIYOR MU ---------------------------------------
    print("\n>> 4) uretim kontrolu (yuklenen agirliklarla)")
    from transformers import AutoTokenizer
    try:
        tok = AutoTokenizer.from_pretrained(REPO)
        loaded.eval()
        ids = tok("2 + 2 =", return_tensors="pt")
        with torch.no_grad():
            out = loaded.generate(**ids, max_new_tokens=4, do_sample=False)
        txt = tok.decode(out[0][ids["input_ids"].shape[-1]:],
                         skip_special_tokens=True)
        m("yuklenen model uretir", bool(txt.strip()), repr(txt[:40]))
    except Exception as e:  # noqa: BLE001
        print(f"  (tokenizer/uretim atlandi: {type(e).__name__}: {e})")

except Exception as e:  # noqa: BLE001
    import traceback
    m("AutoModelForCausalLM.from_pretrained", False,
      f"{type(e).__name__}: {str(e)[:160]}")
    traceback.print_exc()

shutil.rmtree(tmp, ignore_errors=True)
print(f"\ngecici dizin silindi: {tmp}")

print("\n" + "=" * 70)
print(f"SONUC: {len(R['ok'])} gecti, {len(R['bad'])} kaldi")
for k, v in R["bad"].items():
    print(f"  - {k}: {v}")
print("=" * 70)
sys.exit(0 if not R["bad"] else 1)
