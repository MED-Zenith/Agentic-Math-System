"""
scripts/generate_tpu27b_v5gold_notebook.py — Kaggle TPU v5e-8 SPMD Qwen3.8-27B LoRA Trainer Notebook Generator.

Üretim: ops/kaggle/train_math_omega_27b/train_tpu27b_v5gold.ipynb

MİMARÎ (2026-10-15 SPMD geçişi — kernel v5 log dersi)
  Kernel v5, `accelerate launch` (torchrun, 8 süreç) + FSDP deseniyle ÇÖKTÜ:
  notebook ebeveyni `xm.xla_device()` ile TPU'yu açıp /dev/vfio/N IOMMU
  gruplarını tuttu → 8 worker "Device or resource busy" + SIGABRT (8/8 rank).
  Deponun kanonik ve TPU'ya doğru deseni TEK SÜREÇ SPMD'dir:
    xr.use_spmd() + xs.Mesh((1, N), ('data','model')) + xm.xla_device()
  Bu yüzden:
    - EBEVEYN (notebook) SÜREÇ TPU'YA ASLA DOKUNMAZ (yalnız sürüm basar).
    - Mesh/device/model sharding tamamen train_kaggle.py İÇİNDE kurulur.
    - Eğitim `!python train_kaggle.py` ile TEK süreçte koşar (accelerate YOK).
    - Model ağırlıkları SPMD auto-partitioner ile ~6.8 GB/çip'e dağılır.

  Korunan özellikler: MAX_LEN=8192, Chunked Cross-Entropy (vocab 248320 →
  tam logit patlaması engellenir), vision kulesinin HBM'den atılması,
  LoRA r=16/alpha=32 + lm_head/embed_tokens hariç, /tmp disk politikası,
  adaptör zip çıktısı (ağ/sunum YOK — Kaggle politikası).

  Veri: data/tpu_qwen38_prepared (7.021 train / 180 val, ChatML) → Kaggle
  dataset olarak yüklü; model: dangkhoa2016/qwen-qwen3-8-27b (Kaggle Model).
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "ops" / "kaggle" / "train_math_omega_27b" / "train_tpu27b_v5gold.ipynb"


def cell_code(src: str) -> dict:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": src.splitlines(keepends=True),
    }


def cell_md(src: str) -> dict:
    return {
        "cell_type": "markdown",
        "metadata": {},
        "source": src.splitlines(keepends=True),
    }


MD_HEADER = """# 🚀 REINMANN Qwen3.8-27B — Kaggle TPU v5e-8 (SPMD Tek Süreç + LoRA)

Bu notebook, Kaggle TPU VM v5e-8 (8 çip, 16 GB HBM/çip, 330 GB Host RAM) üzerinde **Qwen3.8-27B** modelini **tek süreç SPMD** ile LoRA eğitir.

### 📌 Neden SPMD (önceki çöküşün dersi)
Kernel v5, `accelerate launch` (torchrun, **8 süreç**) + FSDP ile çöktü: notebook ebeveyni TPU'yu initialize edip `/dev/vfio/N` IOMMU gruplarını tuttu; 8 worker aynı aygıtları açamayıp **8/8 rank SIGABRT** aldı (`Device or resource busy`, `InitializeComputationClient() can only be called once`). Bu notebook **tek süreç SPMD** kullanır (`xr.use_spmd()` + mesh `(1,8)`); ebeveyn süreç TPU'ya hiç dokunmaz.

### ⚙️ Yapılandırma
- **MAX_LEN = 8192** (ölçüm: train p95=8.422 token; 7.021 satırın %94'ü tam sığar)
- **Chunked Cross-Entropy:** vocab=248.320 → tam logit tensörü tek parça üretilmez; hidden `[1,L,5120]` 1024'lük dilimlerle `lm_head + cross_entropy` edilir (zirve ~1 GB).
- **LoRA** r=16, alpha=32; `lm_head`/`embed_tokens`/vision modülleri hedef DIŞI.
- **Disk:** `/kaggle/working` (20 GB) → yalnızca LoRA adaptörü + metrikler; model/önbellek/birleştirme → `/tmp` (~120 GB).
- **Politika uyumu:** Bu notebook **yalnızca eğitim** yapar; model sunmaz, ağ tüneli açmaz. Adaptör `/kaggle/working` altında zip olarak paketlenir ve notebook çıktısından indirilir.
- **Veri:** `muhafz/reinmann-qwen38-prepared` (7.021 + 180 ChatML) · **Model:** `dangkhoa2016/qwen-qwen3-8-27b` (Kaggle Model, BF16)"""

CELL_1_PIP = """# === Hücre 1: Kütüphane + Disk Politikası (TPU'YA DOKUNMAZ!) ===
# HF önbellekleri 20 GB'lik /kaggle/working yerine /tmp (~120 GB) altına.
import os
os.environ["HF_HOME"] = "/tmp/hf_cache"
os.environ["HF_HUB_CACHE"] = "/tmp/hf_cache/hub"
os.makedirs("/tmp/hf_cache", exist_ok=True)

# Oturum başlangıcı (yalnızca teşhis/log amaçlı; bekçi döngüsü kaldırıldı — sunum yok)
import time
SESSION_START_TIME = time.time()

!pip install -q transformers peft datasets

import torch
print(f"PyTorch: {torch.__version__}")

# ÖNEMLİ: EBEVEYN SÜREÇ TPU'YU INITIALIZE ETMEMELİ. Eski hâlde burada
# `xm.xla_device()` çağrılıyordu; o çağrı notebook sürecinde TPU'yu açıp
# /dev/vfio/N IOMMU gruplarını TUTUYORDU ve ardından başlayan eğitim
# süreçleri aygıtları açamıyordu (kernel v5: 8/8 rank SIGABRT).
# Burada YALNIZCA sürüm basılır; TPU sahipliği train_kaggle.py'ye aittir.
import torch_xla
import torch_xla.runtime as xr
print(f"torch_xla: {torch_xla.__version__} — aygıt AÇILMADI (SPMD kurulumu train script'inde)")
if not hasattr(xr, "use_spmd"):
    print("UYARI: bu torch_xla sürümünde use_spmd yok — train script'i SPMD kuramaz.")

# DİKKAT: Burada TPU'yu yoklayan bir alt süreç BİLE çalıştırılmaz
# (`python -c "xr.global_runtime_device_count()"` gibi). Çip sayısını
# train_kaggle.py kendi SPMD kurulumunda basar. Eğitimden önce hiçbir
# sürecin TPU'yu açmaması, kernel v5 çöküşünün tekrarlanmamasının şartıdır.
print("TPU sahipliği tamamen train_kaggle.py sürecine bırakıldı.")
"""

CELL_2_TRAIN = r'''%%writefile train_kaggle.py
"""REINMANN SPMD eğitim — TEK süreç, 8 TPU çipi (accelerate/torchrun YOK)."""
import os

os.environ["HF_HOME"] = "/tmp/hf_cache"
os.environ["HF_HUB_CACHE"] = "/tmp/hf_cache/hub"
os.environ.setdefault("PJRT_DEVICE", "TPU")
os.makedirs("/tmp/hf_cache", exist_ok=True)

import glob
import json
import math
import sys
import time

import numpy as np
import torch
import torch.nn.functional as F
import torch_xla
import torch_xla.core.xla_model as xm
import torch_xla.distributed.spmd as xs
import torch_xla.runtime as xr
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

# --- TORCH.XLA SHIM (kernel v6 dersi) -------------------------------------
# torch.utils.checkpoint (non-reentrant) cihaz modulunu `getattr(torch, "xla")`
# ile arar; torch 2.8 CPU derlemesinde `torch.xla` YOKTUR:
#   AttributeError: module 'torch' has no attribute 'xla'
# Gradient checkpointing'i kaybetmemek icin gereken dar API yuzeyini
# (device baglami + RNG durumu) shim ile saglariz. Shim ise yaramazsa ilk
# egitim adiminda checkpointing otomatik KAPATILIR (asagi bakiniz).
if not hasattr(torch, "xla"):
    import contextlib

    class _TorchXlaShim:
        @staticmethod
        def device(_device_id=None):
            return contextlib.nullcontext()

        @staticmethod
        def get_rng_state():
            try:
                return xm.get_rng_state()
            except Exception:
                return torch.get_rng_state()

        @staticmethod
        def set_rng_state(state):
            try:
                xm.set_rng_state(state)
            except Exception:
                torch.set_rng_state(state)

        @staticmethod
        def is_available():
            return True

    torch.xla = _TorchXlaShim()
    print("[UYUM] torch.xla shim kuruldu (checkpoint RNG yolu icin)", flush=True)

# ---------------------------------------------------------------- SPMD kurulum
# TEK süreç tüm çipleri SPMD sanal aygıtı üzerinden kullanır. Model
# ağırlıkları auto-partitioner ile ~54GB/8 = ~6.8 GB/çip'e dağılır.
xr.use_spmd()
NCHIP = xr.global_runtime_device_count()
DEVICE_IDS = np.arange(NCHIP)
MESH = xs.Mesh(DEVICE_IDS, (1, NCHIP), ("data", "model"))
DEVICE = xm.xla_device()
print(f"[SPMD] çip={NCHIP} mesh=(1,{NCHIP}) axes=(data,model) device={DEVICE}", flush=True)

# --- ORTAM RAPORU (her kosuda ilk saniyelerde: hangi API'ler var?) ---
try:
    import transformers as _tf
    import peft as _pf
    print(f"[ORTAM] torch={torch.__version__} torch_xla={torch_xla.__version__} "
          f"transformers={_tf.__version__} peft={_pf.__version__}", flush=True)
    print(f"[ORTAM] torch.xla={hasattr(torch, 'xla')} use_spmd={hasattr(xr, 'use_spmd')} "
          f"get_rng_state={hasattr(xm, 'get_rng_state')} mark_step={hasattr(xm, 'mark_step')} "
          f"optimizer_step={hasattr(xm, 'optimizer_step')}", flush=True)
except Exception as _oe:
    print(f"[ORTAM] rapor hatasi: {_oe}", flush=True)

MAX_LEN = 8192          # ölçüm: p95=8.422 token, 7.021 satırın %94'ü tam sığar
MICRO_BS = 1
GRAD_ACC = 8
LR = 2e-4
EPOCHS = 1
MAX_HOURS = 7.0         # bekçi: 9-saat Kaggle timeout'undan önce temiz duruş
# CHECKPOINT POLITIKASI (2026-10-18): /tmp oturum sonunda KAYBOLUR; Kaggle
# yalnızca /kaggle/working'i kalıcı tutar. 20 saatlik haftalık TPU kotasında
# yarım kalan koşu tekrar edilemez pahalıdır → LoRA checkpoint'leri
# /kaggle/working'e yazılır (küçük, ~100-300 MB) ve ACILISTA RESUM E edilir.
CKPT_DIR = "/kaggle/working/reinmann_ckpt"
STATE_PATH = os.path.join(CKPT_DIR, "state.json")
ADAPTER_DIR = "/kaggle/working/reinmann_qwen38_27b_lora_adapter"
METRICS_PATH = "/kaggle/working/train_metrics.json"
os.makedirs(CKPT_DIR, exist_ok=True)

T0 = time.time()


def budget_left_s():
    return MAX_HOURS * 3600 - (time.time() - T0)


# ------------------------------------------------------------- dosya yolları
MODEL_PATH = None
for p in ("/kaggle/input/qwen3-8-27b-base/transformers/default/1",
          "/kaggle/input/qwen-2.5-32b/transformers/default/1",
          "/kaggle/input/qwen2.5/transformers/32b/1"):
    if os.path.exists(p) and os.path.exists(os.path.join(p, "config.json")):
        MODEL_PATH = p
        break
if MODEL_PATH is None:
    configs = [c for c in glob.glob("/kaggle/input/**/config.json", recursive=True)
               if "qwen" in c.lower()] or glob.glob("/kaggle/input/**/config.json", recursive=True)
    MODEL_PATH = os.path.dirname(configs[0]) if configs else "/kaggle/input/qwen3-8-27b-base/transformers/default/1"

DATASET_PATH = "/kaggle/input/reinmann-qwen38-prepared/reinmann_qwen38_train.jsonl"
VAL_PATH = "/kaggle/input/reinmann-qwen38-prepared/reinmann_qwen38_val.jsonl"
if not os.path.exists(DATASET_PATH):
    hits = glob.glob("/kaggle/input/**/reinmann_qwen38_train.jsonl", recursive=True)
    if hits:
        DATASET_PATH = hits[0]
        cand = os.path.join(os.path.dirname(hits[0]), "reinmann_qwen38_val.jsonl")
        VAL_PATH = cand if os.path.exists(cand) else None
if not os.path.exists(DATASET_PATH):
    hits = glob.glob("/kaggle/input/**/*v5_gold*.jsonl", recursive=True)
    assert hits, "Ne reinmann_qwen38_train.jsonl ne v5_gold bulundu — dataset eki eksik!"
    DATASET_PATH, VAL_PATH = hits[0], None

print(f"[YOL] model  : {MODEL_PATH}")
print(f"[YOL] train  : {DATASET_PATH}")
print(f"[YOL] val    : {VAL_PATH}", flush=True)

# ------------------------------------------------------------------ tokenizer
tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH, use_fast=True, trust_remote_code=True)
if tokenizer.pad_token is None:
    tokenizer.pad_token = tokenizer.eos_token


def fmt(item):
    msgs = item.get("messages")
    if msgs:
        try:
            return tokenizer.apply_chat_template(msgs, tokenize=False)
        except Exception:
            u = "".join(m["content"] for m in msgs if m.get("role") == "user")
            a = "".join(m["content"] for m in msgs if m.get("role") == "assistant")
            return f"<|im_start|>user\n{u}<|im_end|>\n<|im_start|>assistant\n{a}<|im_end|>"
    if "input" in item:
        return f"<|im_start|>user\n{item['input']}<|im_end|>\n<|im_start|>assistant\n{item.get('output','')}<|im_end|>"
    return ""


def load_items(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


train_items = [it for it in (fmt(r) for r in load_items(DATASET_PATH)) if it.strip()]
val_items = []
if VAL_PATH and os.path.exists(VAL_PATH):
    val_items = [it for it in (fmt(r) for r in load_items(VAL_PATH)) if it.strip()]
print(f"[VERİ] train={len(train_items):,} | val={len(val_items):,}", flush=True)

# MAX_LEN doğrulama istatistiği: kaç satır tam sığıyor, kaçının kapanışı kesiliyor?
TAG_CLOSE = chr(60) + chr(47) + "think" + chr(62)
fit = cut = 0
for t in train_items:
    ids = tokenizer(t, add_special_tokens=False, truncation=False)["input_ids"]
    if len(ids) <= MAX_LEN:
        fit += 1
    elif TAG_CLOSE in t and TAG_CLOSE not in tokenizer.decode(ids[:MAX_LEN]):
        cut += 1
print(f"[MAX_LEN={MAX_LEN}] tam sığan: {fit}/{len(train_items)} ({100*fit/max(len(train_items),1):.1f}%) | "
      f"düşünce kapanışı kesilen: {cut}", flush=True)

# ------------------------------------------------------------------ model+LoRA
t0 = time.time()
try:
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_PATH, torch_dtype=torch.bfloat16, low_cpu_mem_usage=True, trust_remote_code=True)
except Exception as exc:
    print(f"[MODEL] AutoModelForCausalLM başarısız ({exc}) — multimodal yolu deneniyor")
    from transformers import AutoModelForImageTextToText
    model = AutoModelForImageTextToText.from_pretrained(
        MODEL_PATH, torch_dtype=torch.bfloat16, low_cpu_mem_usage=True, trust_remote_code=True)
print(f"[MODEL] CPU yükleme: {time.time()-t0:.0f} sn", flush=True)

model.config.use_cache = False

# Vision kulesini HBM'den AT (dondurmak yetmez)
removed = []
for attr in ("visual", "vision_tower", "multi_modal_projector"):
    mod = getattr(model, attr, None)
    if mod is not None:
        try:
            mod.to("cpu")
            delattr(model, attr)
            removed.append(attr)
        except Exception:
            for p in mod.parameters():
                p.requires_grad = False
if removed:
    print(f"[MODEL] vision kuleleri atıldı: {removed}", flush=True)

lora_config = LoraConfig(
    r=16, lora_alpha=32, lora_dropout=0.05,
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    exclude_modules=r".*(lm_head|embed_tokens|visual|vision_tower|multi_modal_projector).*",
    bias="none", task_type="CAUSAL_LM")
model = get_peft_model(model, lora_config)
model.print_trainable_parameters()

# ---------------------------------------------------- RESUME (onceki oturum)
# Onceki bir TPU oturumu erken bittiyse /kaggle/working'deki LoRA checkpoint'i
# ve kaldigi konumu yukle (CPU'da, .to(DEVICE)'DAN ONCE — en guvenli yol).
start_pos = 0
prior_step = 0
resume_info = None
try:
    if os.path.exists(STATE_PATH):
        _st = json.load(open(STATE_PATH))
        _ck = _st.get("adapter")
        if _ck and os.path.exists(_ck):
            from peft import set_peft_model_state_dict
            _sd = torch.load(_ck, map_location="cpu")
            set_peft_model_state_dict(model, _sd)
            start_pos = int(_st.get("pos", 0))
            prior_step = int(_st.get("step", 0))
            resume_info = f"{_ck} (pos={start_pos}, step={prior_step})"
            print(f"[RESUME] onceki oturumdan devam: {resume_info}", flush=True)
except Exception as _re:
    print(f"[RESUME] atlandi ({type(_re).__name__}: {_re})", flush=True)

print("[SPMD] model sanal aygıta taşınıyor (otomatik shard ~6.8 GB/çip)...", flush=True)
t1 = time.time()
model.to(DEVICE)
print(f"[SPMD] taşıma: {time.time()-t1:.0f} sn", flush=True)

# Embedding'i vocab boyunca shard et — SIRA ONEMLI (kernel v6 dersi):
# .to(device)'DAN ONCE cagirmak CPU tensorde "Check failed: xtensor" verir.
try:
    xs.mark_sharding(model.get_input_embeddings().weight, MESH, ("model", None))
    print("[SPMD] embedding sharding anotasyonu uygulandı.", flush=True)
except Exception as e:
    print(f"[SPMD] embedding anotasyonu atlandı (auto-partitioner devrede): {e}", flush=True)

model.train()
GC_ACTIVE = False
try:
    model.gradient_checkpointing_enable()
    GC_ACTIVE = True
    print("[SPMD] gradient checkpointing açık.", flush=True)
except Exception as e:
    print(f"[SPMD] grad checkpointing açılamadı (SPMD aktivasyon sharding kapsar): {e}", flush=True)

# ------------------------------------------------------- Chunked Cross-Entropy
CHUNK = 1024


def chunked_ce(model, input_ids, attention_mask, labels):
    """vocab=248320 → tam logit [1,8192,248320] FP32 ~16.2 GB patlaması engellenir.
    Backbone hidden [1,L,5120] üretir; lm_head 1024'lük dilimlerle uygulanır."""
    inner = model.get_base_model() if hasattr(model, "get_base_model") else model
    try:
        lm_head = inner.get_output_embeddings()
    except Exception:
        lm_head = None
    backbone = None
    for path in (("model",), ("model", "model"), ("language_model",), ("transformer",)):
        obj = inner
        for a in path:
            obj = getattr(obj, a, None)
            if obj is None:
                break
        if obj is not None and hasattr(obj, "forward"):
            backbone = obj
            break
    if backbone is None or lm_head is None:
        return model(input_ids=input_ids, attention_mask=attention_mask, labels=labels).loss
    try:
        h = backbone(input_ids=input_ids, attention_mask=attention_mask,
                     use_cache=False).last_hidden_state
    except Exception as exc:
        # Beklenmedik model mimarisi: SPMD vocab-sharding'li standart loss'a düş
        print(f"[chunked_ce] backbone yolu başarısız ({exc}) — model loss'una düşülüyor", flush=True)
        return model(input_ids=input_ids, attention_mask=attention_mask, labels=labels).loss
    y = labels[:, 1:].contiguous()
    hs = h[:, :-1, :]
    loss_sum = None
    for i in range(0, hs.shape[1], CHUNK):
        logits = lm_head(hs[:, i:i + CHUNK, :]).float()
        part = F.cross_entropy(logits.reshape(-1, logits.size(-1)),
                               y[:, i:i + CHUNK].reshape(-1),
                               ignore_index=-100, reduction="sum")
        loss_sum = part if loss_sum is None else loss_sum + part
    valid = (y != -100).sum()
    return loss_sum / torch.clamp(valid, min=1)


def collate(texts, max_len=None):
    """SABİT uzunluk pad: XLA her yeni şekli yeniden derler (tek derleme)."""
    ml = max_len or MAX_LEN
    pad = tokenizer.pad_token_id
    inp, lab, msk = [], [], []
    for t in texts:
        ids = tokenizer(t, truncation=True, max_length=ml)["input_ids"]
        n = len(ids)
        inp.append(ids + [pad] * (ml - n))
        lab.append(ids + [-100] * (ml - n))
        msk.append([1] * n + [0] * (ml - n))
    return (torch.tensor(inp), torch.tensor(lab), torch.tensor(msk))


def step_optimizer(optimizer):
    try:
        xm.optimizer_step(optimizer)
    except Exception:
        optimizer.step()
    try:
        xm.mark_step()
    except Exception:
        try:
            torch_xla.sync()
        except Exception:
            pass


# ---------------------------------------------------------------- SMOKE TEST
# GERCEK VERIYLE 1 ADIM, MAX_LEN=256 (hizli derleme). Smoke gecerse egitim
# 8192 ile devam eder; DUSERSE tam hata iziyle kernel'i HEMEN sonlandirir →
# saatler degil dakikalar icinde neyin bozuk oldugunu ogreniriz.
print("[SMOKE] gerçek veriyle 1 adım (MAX_LEN=256)...", flush=True)
_smoke_ok = False
try:
    _sinp, _slab, _smsk = collate([train_items[0]], max_len=256)
    _sinp, _slab, _smsk = _sinp.to(DEVICE), _slab.to(DEVICE), _smsk.to(DEVICE)
    _sloss = chunked_ce(model, _sinp, _smsk, _slab)
    _sloss.backward()
    _smoke_opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-6)
    step_optimizer(_smoke_opt)
    _smoke_opt.zero_grad()
    _sv = float(_sloss.detach())
    _grad_ok = any(p.grad is not None for p in model.parameters() if p.requires_grad)
    _smoke_ok = _sv == _sv and _sv != float("inf")  # NaN/Inf kontrolü
    print(f"[SMOKE] PASS — loss={_sv:.4f} | gradyan_akisi={_grad_ok} | "
          f"gc={GC_ACTIVE} | torch.xla={hasattr(torch, 'xla')}", flush=True)
except Exception as _se:
    print(f"[SMOKE] FAIL — {type(_se).__name__}: {_se}", flush=True)
    import traceback
    traceback.print_exc()
    sys.exit(1)

if not _smoke_ok:
    print("[SMOKE] FAIL — loss NaN/Inf; eğitim başlatılmıyor.", flush=True)
    sys.exit(1)


# ------------------------------------------------------------------- eğitim
params = [p for p in model.parameters() if p.requires_grad]
optimizer = torch.optim.AdamW(params, lr=LR, weight_decay=0.01)
order = np.arange(len(train_items))
rng = np.random.default_rng(41)
rng.shuffle(order)

opt_steps = len(order) // (MICRO_BS * GRAD_ACC)
print(f"[EĞİTİM] toplam optimizasyon adımı: {opt_steps} | micro batch {MICRO_BS} × accum {GRAD_ACC}", flush=True)

log_history = []
micro = 0
opt_step = prior_step
last_loss = None
t_start = time.time()
first_step = True
resumed = start_pos > 0

for pos, idx in enumerate(order):
    if pos < start_pos:
        continue
    if budget_left_s() <= 900:
        print("[BEKÇİ] eğitim bütçesi doldu — temiz duruş ve kayıt", flush=True)
        break
    inp, lab, msk = collate([train_items[idx]])
    inp, lab, msk = inp.to(DEVICE), lab.to(DEVICE), msk.to(DEVICE)
    try:
        loss = chunked_ce(model, inp, msk, lab)
    except AttributeError as exc:
        # Kernel v6 dersi: checkpointing torch.xla arayuzune takilirsa ilk
        # adimda GC'yi kapat ve ayni adimi yeniden dene (SPMD aktivasyon
        # sharding'i bu durumda bellegi tasir).
        if first_step and "has no attribute 'xla'" in str(exc):
            print("[UYUM] gradient checkpointing torch.xla ile uyumsuz — KAPATILIYOR, "
                  "ilk adim yeniden deneniyor", flush=True)
            try:
                model.gradient_checkpointing_disable()
            except Exception:
                pass
            loss = chunked_ce(model, inp, msk, lab)
        else:
            raise
    first_step = False
    (loss / GRAD_ACC).backward()
    last_loss = float(loss.detach())
    micro += 1
    if micro % GRAD_ACC == 0:
        step_optimizer(optimizer)
        optimizer.zero_grad()
        opt_step += 1
        if opt_step % 5 == 0:
            el = (time.time() - t_start) / 60
            print(f"  adım {opt_step}/{opt_steps} — loss {last_loss:.4f} — {el:.1f} dk "
                  f"— kalan {budget_left_s()/3600:.1f} sa", flush=True)
            log_history.append({"step": opt_step, "loss": last_loss,
                                "elapsed_min": round(el, 2)})
        if opt_step % 50 == 0:
            # KALICI checkpoint: /kaggle/working (oturum kapansa da kalir) + konum
            ck = os.path.join(CKPT_DIR, f"step_{opt_step:06d}")
            os.makedirs(ck, exist_ok=True)
            xm.save({k: v for k, v in model.state_dict().items() if "lora_" in k},
                    os.path.join(ck, "adapter.pt"))
            try:
                json.dump({"pos": pos + 1, "step": opt_step,
                           "adapter": os.path.join(ck, "adapter.pt")},
                          open(STATE_PATH, "w"))
            except Exception as _se:
                print(f"  [CKPT] state yazilamadi: {_se}", flush=True)
            # eski checkpoint'leri temizle (son 2 kalsin)
            try:
                import shutil as _sh
                _dirs = sorted(glob.glob(os.path.join(CKPT_DIR, "step_*")))
                for _old in _dirs[:-2]:
                    _sh.rmtree(_old, ignore_errors=True)
            except Exception:
                pass
            print(f"  [CKPT] {ck} (pos={pos + 1}, step={opt_step})", flush=True)

print(f"[EĞİTİM] bitti: {opt_step} optimizasyon adımı, son loss {last_loss}", flush=True)

# ------------------------------------------------------------------- kayıt
os.makedirs(ADAPTER_DIR, exist_ok=True)
saved_hf = False
try:
    model.save_pretrained(ADAPTER_DIR)      # PEFT: adapter_model.safetensors + adapter_config.json
    tokenizer.save_pretrained(ADAPTER_DIR)
    saved_hf = os.path.exists(os.path.join(ADAPTER_DIR, "adapter_model.safetensors"))
except Exception as e:
    print(f"[KAYIT] save_pretrained başarısız ({e}) — xm.save yedeği", flush=True)
# adapter_config.json'u HER DURUMDA yaz (birleştirme hücresi fallback'i için)
try:
    model.peft_config["default"].save_pretrained(ADAPTER_DIR)
except Exception as e:
    print(f"[KAYIT] adapter_config.json yazılamadı: {e}", flush=True)
# Ham LoRA durumunu da her durumda yaz (kanıt + fallback)
try:
    lora_sd = {k: v for k, v in model.state_dict().items() if "lora_" in k}
    xm.save(lora_sd, os.path.join(ADAPTER_DIR, "adapter_model.pt"))
except Exception as e:
    print(f"[KAYIT] xm.save başarısız: {e}", flush=True)
print(f"[KAYIT] HF formatı: {saved_hf} | dizin: {ADAPTER_DIR}", flush=True)
with open(METRICS_PATH, "w") as f:
    json.dump({"run": "spmd_tpu_v5e8", "max_len": MAX_LEN, "steps": opt_step,
               "final_loss": last_loss, "history": log_history,
               "resumed_from": resume_info, "start_pos": start_pos,
               "gc_active": GC_ACTIVE, "chips": int(NCHIP),
               "minutes": round((time.time() - T0) / 60, 1)}, f, indent=1)
print(f"[KAYIT] adaptör: {ADAPTER_DIR} | metrikler: {METRICS_PATH}", flush=True)
'''

CELL_3_LAUNCH = """# === Hücre 3: SPMD Eğitimi Başlat (TEK süreç, 8 çip) ===
# accelerate/torchrun YOK: tek süreç SPMD sanal aygıtı 8 çipi kapsar.
!python train_kaggle.py
"""

CELL_4_VERIFY = """# === Hücre 4: Çıktı ve Adaptör Doğrulama (Hücre 5'e geçmeden) ===
import os, json

print("=" * 60)
print("📊 DİSK KULLANIMI:")
os.system("df -h /kaggle/working /tmp")
print("=" * 60)

save_path = "/kaggle/working/reinmann_qwen38_27b_lora_adapter"
hf_files = ["adapter_model.safetensors", "adapter_config.json"]
pt_file = os.path.join(save_path, "adapter_model.pt")
sizes_mb, missing = {}, []
for fname in hf_files:
    fp = os.path.join(save_path, fname)
    if os.path.exists(fp):
        sizes_mb[fname] = os.path.getsize(fp) / (1024 * 1024)
    else:
        missing.append(fname)
if os.path.exists(pt_file):
    sizes_mb["adapter_model.pt"] = os.path.getsize(pt_file) / (1024 * 1024)
total_mb = sum(sizes_mb.values())
print(f"[ADAPTÖR DOĞRULAMA] bulunan: {sizes_mb} | toplam {total_mb:.2f} MB")
if os.path.exists("/kaggle/working/train_metrics.json"):
    m = json.load(open("/kaggle/working/train_metrics.json"))
    print(f"[METRİK] adım={m.get('steps')} son_loss={m.get('final_loss')} süre={m.get('minutes')} dk")
has_hf = not missing
has_pt = os.path.exists(pt_file) and not os.path.exists(os.path.join(save_path, "adapter_model.safetensors"))
if missing and not has_pt:
    raise RuntimeError(f"[ADAPTÖR DOĞRULAMA] EKSİK dosyalar: {missing} — Hücre 5 atlanıyor.")
if total_mb <= 1.0:
    raise RuntimeError(f"[ADAPTÖR DOĞRULAMA] adaptör yalnızca {total_mb:.2f} MB (<=1 MB) — Hücre 5 atlanıyor.")
print(f"[ADAPTÖR DOĞRULAMA] ✅ geçti — biçim: {'HF safetensors' if has_hf else 'adapter_model.pt (fallback)'} — Hücre 5'e geçilebilir.")
"""

CELL_5_OUTPUT = '''# === Hücre 5: Eğitim Çıktısı Özeti + İndirilebilir Adaptör ===
# BU HÜCRE AĞA ÇIKMAZ ve MODEL SUNMAZ (Kaggle politikaları: platform
# compute'unu barındırma/servis için kullanmak yasaktır). Yalnızca eğitim
# çıktısını paketler: /kaggle/working/reinmann_qwen38_27b_lora_adapter.
import json, os, zipfile

ADAPTER = "/kaggle/working/reinmann_qwen38_27b_lora_adapter"
METRICS = "/kaggle/working/train_metrics.json"
ZIP = "/kaggle/working/reinmann_qwen38_adapter.zip"

print("=" * 64)
print("EĞİTİM ÇIKTISI")
print("=" * 64)
if os.path.exists(ADAPTER):
    total = 0
    for root, _dirs, files in os.walk(ADAPTER):
        for f in sorted(files):
            fp = os.path.join(root, f)
            sz = os.path.getsize(fp)
            total += sz
            print(f"  {os.path.relpath(fp, ADAPTER):45} {sz/1024/1024:8.2f} MB")
    print(f"  TOPLAM: {total/1024/1024:.2f} MB")
else:
    print("  ⚠️ adaptör dizini yok")

if os.path.exists(METRICS):
    m = json.load(open(METRICS))
    print(f"  metrik: adım={m.get('steps')} son_loss={m.get('final_loss')} "
          f"süre={m.get('minutes')} dk resumed={m.get('resumed_from')}")
else:
    print("  ⚠️ metrik dosyası yok")

# Adaptörü tek zip'te topla (Kaggle çıktısından tek dosya indirmek için)
if os.path.exists(ADAPTER):
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _dirs, files in os.walk(ADAPTER):
            for f in sorted(files):
                fp = os.path.join(root, f)
                z.write(fp, os.path.relpath(fp, "/kaggle/working"))
    print(f"[ÇIKTI] zip: {ZIP} ({os.path.getsize(ZIP)/1024/1024:.2f} MB)")
print("[ÇIKTI] Adaptör, Kaggle notebook çıktılarından indirilebilir.")
print("[ÇIKTI] Bu notebook model SUNMAZ: barındırma yok, tünel yok, API yok.")
'''

nb = {
    "cells": [
        cell_md(MD_HEADER),
        cell_code(CELL_1_PIP),
        cell_md("### 🧠 SPMD Eğitim Script'i (`train_kaggle.py`) — tek süreç, 8 çip, Chunked CE"),
        cell_code(CELL_2_TRAIN),
        cell_md("### 🚀 Eğitimi Başlat (`!python train_kaggle.py` — accelerate YOK)"),
        cell_code(CELL_3_LAUNCH),
        cell_md("### 📊 Adaptör + Metrik Doğrulama"),
        cell_code(CELL_4_VERIFY),
        cell_md("### 📦 Eğitim Çıktısı ve İndirilebilir Adaptör (ağ yok, sunum yok)"),
        cell_code(CELL_5_OUTPUT),
    ],
    "metadata": {
        "accelerator": "TPU",
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
    },
    "nbformat": 4,
    "nbformat_minor": 4,
}

OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(nb, f, ensure_ascii=False, indent=1)
print(f"Notebook üretildi: {OUT} ({OUT.stat().st_size / 1024:.1f} KB)")
