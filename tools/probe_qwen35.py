"""Qwen3.5 mimari dogrulamasi — Kaggle notebook'unun calisacagini ONCEDEN
olcmek icin.

NEDEN BU VAR
  Kaggle'a notebook gonderemiyorum (token yazma yetkisi yok, 401).
  Notebook'u kullanici tarayicida calistiracak. Ilk "Run All"in
  calismasi icin transformers tarafindaki sinif adlarini ve yukleme
  yolunu YERINDE dogrulamam gerekiyor; tahmin etmek yanlis olur
  (bu oturumda iki kez yanlis cikarim yapildi).

  Yerinde test 8.4 GB indirmeden yapilir: config.json'dan kucuk bir
  model kurulur (2 katman, 128 dim). Mimari KODU calistigi ve
  tokenizer/processor/template dogru calistigi olculur. Agirliklari
  gercekten yukleyip yuklemedigi Asama B'de (opsiyonel) olculur.

ASAMALAR
  A  mimari kayitli mi, sinif adlari ne, kucuk model kurulur mu,
     tokenizer + chat template + processor duzgun mu
  B  (opsiyonel --weights) gercek 8.4 GB agirliklar yuklenir ve
     8 token uretilir

Kullanim:
  python tools/probe_qwen35.py
  python tools/probe_qwen35.py --weights
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("HF_HOME", r"F:\hf_cache")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

REPO = "ben072292/Qwen3.5-4B-Base-mixed-math-v3"
R = {"stage": "A", "ok": {}, "fail": {}}


def mark(name, cond, detail=""):
    R["ok" if cond else "fail"][name] = detail or bool(cond)
    print(f"  [{'OK ' if cond else 'HATA'}] {name}"
          + (f"  -> {detail}" if detail else ""))
    return cond


print("=" * 70)
print(f"QWEN3.5 MIMARI DOGRULAMASI — {REPO}")
print("=" * 70)

import transformers  # noqa: E402
print(f"transformers : {transformers.__version__}")
import torch  # noqa: E402
print(f"torch        : {torch.__version__}")
print()

# --- 1) mimari kayitli mi -------------------------------------------------
print(">> 1) Auto siniflari")
AUTO_NAMES = ["AutoConfig", "AutoTokenizer", "AutoProcessor",
              "AutoModelForCausalLM", "AutoModelForImageTextToText",
              "AutoModelForMultimodalLM", "AutoModelForTextEncoding"]
auto = {}
for n in AUTO_NAMES:
    auto[n] = hasattr(transformers, n)
    print(f"   {n:<32} {'var' if auto[n] else 'YOK'}")
print()

q35 = [n for n in dir(transformers) if "Qwen3_5" in n or "Qwen35" in n]
mark("qwen3_5 siniflari var", bool(q35), f"{len(q35)} sinif: {q35[:6]}")
print()

# --- 2) config ------------------------------------------------------------
print(">> 2) config.json")
try:
    from transformers import AutoConfig
    cfg = AutoConfig.from_pretrained(REPO)
    mark("AutoConfig yuklendi", True, f"model_type={cfg.model_type}")
    tc = getattr(cfg, "text_config", None)
    mark("text_config var", tc is not None,
         f"hidden={getattr(tc, 'hidden_size', '?')} "
         f"katman={len(getattr(tc, 'layer_types', []) or [])}")
    lt = list(getattr(tc, "layer_types", []) or [])
    if lt:
        from collections import Counter
        c = Counter(lt)
        mark("layer_types karma", len(c) > 1, f"{dict(c)}")
    mark("vocab_size", bool(getattr(tc, "vocab_size", 0)),
         str(getattr(tc, "vocab_size", "?")))
    mark("eos_token_id", bool(getattr(cfg, "eos_token_id", None) is not None),
         str(getattr(cfg, "eos_token_id", "?")))
except Exception as e:  # noqa: BLE001
    mark("AutoConfig yuklendi", False, f"{type(e).__name__}: {e}")
    print(json.dumps(R, indent=2)); raise SystemExit(1)

# --- 3) tokenizer + template ---------------------------------------------
print("\n>> 3) tokenizer / chat template")
TOK = None
try:
    from transformers import AutoTokenizer
    TOK = AutoTokenizer.from_pretrained(REPO)
    n = len(TOK)
    mark("tokenizer yuklendi", n > 1000, f"vocab={n}")
    ids = TOK("Prove that n^2 + 3n + 2 = (n+1)(n+2).", add_special_tokens=False)
    mark("tokenize calisiyor", bool(ids["input_ids"]),
         f"{len(ids['input_ids'])} token")
except Exception as e:  # noqa: BLE001
    mark("tokenizer yuklendi", False, f"{type(e).__name__}: {e}")

has_tmpl = bool(getattr(TOK, "chat_template", None)) if TOK else False
mark("chat_template var", has_tmpl)
if has_tmpl:
    try:
        msg = [{"role": "user",
                "content": [{"type": "text", "text": "Prove 1+1=2."}]}]
        s = TOK.apply_chat_template(msg, add_generation_prompt=True,
                                    tokenize=False)
        mark("apply_chat_template calisiyor", bool(s),
             f"{len(s)} kar, saris: {s[:60]!r}")
    except Exception as e:  # noqa: BLE001
        mark("apply_chat_template calisiyor", False, f"{type(e).__name__}: {e}")

# --- 4) processor ---------------------------------------------------------
print("\n>> 4) AutoProcessor (goruntu kulesi icin gerekli olabilir)")
try:
    from transformers import AutoProcessor
    proc = AutoProcessor.from_pretrained(REPO)
    mark("AutoProcessor yuklendi", proc is not None, type(proc).__name__)
except Exception as e:  # noqa: BLE001
    mark("AutoProcessor yuklendi", False, f"{type(e).__name__}: {e}")

# --- 5) kucuk model kur + calistir ---------------------------------------
print("\n>> 5) KUCUK MODEL KURULUMU (agirlik indirilmez)")
MODEL_CLS = None
for cand in ("AutoModelForImageTextToText", "AutoModelForCausalLM",
             "AutoModelForMultimodalLM"):
    if not auto.get(cand):
        continue
    try:
        import transformers as T
        # config'i kucult: 2 katman, 128 dim -> aninda kurulur
        small = AutoConfig.from_pretrained(REPO)
        st = small.text_config
        st.hidden_size = 128
        st.intermediate_size = 256
        st.num_hidden_layers = 2
        st.head_dim = 32
        if getattr(st, "layer_types", None):
            st.layer_types = ["linear_attention", "full_attention"]
        try:
            small.vision_config = None
        except Exception:  # noqa: BLE001
            pass
        MODEL_CLS = getattr(T, cand)
        m = MODEL_CLS.from_config(small, dtype=torch.float32)
        nparam = sum(p.numel() for p in m.parameters())
        mark(f"{cand} ile kuruldu", nparam > 0,
             f"{nparam/1e6:.1f}M parametre (kucultulmus)")
        R["model_class"] = cand
        break
    except Exception as e:  # noqa: BLE001
        print(f"   {cand} -> {type(e).__name__}: {str(e)[:120]}")
        R["fail"][f"{cand}"] = f"{type(e).__name__}: {str(e)[:200]}"

if not R["ok"].get([k for k in R["ok"] if "ile kuruldu" in k][0] if any(
        "ile kuruldu" in k for k in R["ok"]) else "", False):
    pass

# --- 6) ileri bir kucuk generate ------------------------------------------
print("\n>> 6) KUCUK GENERATE (donanimdan bagimsiz dogrulama)")
if MODEL_CLS is not None and TOK is not None:
    try:
        m = MODEL_CLS.from_config(small, dtype=torch.float32).eval()
        prompt = "Prove that 2 + 2 = 4."
        ids = TOK(prompt, return_tensors="pt")
        t0 = time.perf_counter()
        with torch.no_grad():
            out = m.generate(**ids, max_new_tokens=8, do_sample=False)
        el = time.perf_counter() - t0
        txt = TOK.decode(out[0][ids["input_ids"].shape[-1]:],
                         skip_special_tokens=True)
        mark("generate calisiyor", out.shape[-1] > ids["input_ids"].shape[-1],
             f"{out.shape[-1] - ids['input_ids'].shape[-1]} token / {el:.1f} sn "
             f"(kucuk model, hiz olcumu degildir)")
        print(f"   uretilen: {txt[:100]!r}")
        R["generated"] = txt
    except Exception as e:  # noqa: BLE001
        mark("generate calisiyor", False, f"{type(e).__name__}: {str(e)[:200]}")

# --- 7) Opsiyonel: gercek agirliklar --------------------------------------
if "--weights" in sys.argv:
    print("\n>> 7) GERCEK AGIRLIKLAR (8.4 GB indiriliyor)")
    try:
        t0 = time.perf_counter()
        m = MODEL_CLS.from_pretrained(
            REPO, dtype=torch.bfloat16, device_map="cpu",
            low_cpu_mem_usage=True)
        print(f"   yukleme {time.perf_counter() - t0:.0f} sn")
        n = sum(p.numel() for p in m.parameters())
        mark("gercek agirliklar yuklendi", True,
             f"{n/1e9:.2f}B parametre, {time.perf_counter() - t0:.0f} sn")
        ids = TOK("Prove that 3 + 4 = 7. One sentence.", return_tensors="pt")
        t0 = time.perf_counter()
        with torch.no_grad():
            out = m.generate(**ids, max_new_tokens=16, do_sample=False)
        txt = TOK.decode(out[0][ids["input_ids"].shape[-1]:],
                         skip_special_tokens=True)
        mark("gercek model uretir", bool(txt.strip()),
             f"{time.perf_counter()-t0:.0f} sn")
        print(f"   CEVAP: {txt[:300]!r}")
        R["real_generated"] = txt
    except Exception as e:  # noqa: BLE001
        mark("gercek agirliklar yuklendi", False,
             f"{type(e).__name__}: {str(e)[:300]}")

print("\n" + "=" * 70)
print(f"SONUC: {len(R['ok'])} basarili, {len(R['fail'])} hata")
if R["fail"]:
    print("HATALAR:")
    for k, v in R["fail"].items():
        print(f"  - {k}: {v}")
print("=" * 70)
sys.exit(0 if not R["fail"] else 1)
