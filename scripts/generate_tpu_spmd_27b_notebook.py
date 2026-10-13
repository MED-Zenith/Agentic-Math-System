"""
scripts/generate_tpu_spmd_27b_notebook.py — Kaggle TPU v5e-8 SPMD sharding ile Qwen3.8-27B eğitimi.

Üretim: ops/kaggle/train_math_omega_27b/train_tpu_spmd_27b.ipynb

MİMARİ (kullanıcı haklı — doğru mimari bu):
  - xr.use_spmd() + 8 çip Mesh → XLA otomatik partitioner büyük tensorları
    çiplere shard eder (54GB BF16 / 8 ≈ 7GB/çip → 16GB/çip limitine sığar).
  - XLA_AUTO_SPMD=1: otomatik sharding devrede.
  - bnb 4-bit TPU'da YOK (CUDA-öneli) → BF16 doğrudan.
  - 20GB disk kotası: LoRA-only checkpoint rotasyonu (son 3).
  - Jupyter çekirdeği: guarded reconfigure (v8 dersi).
  - resize/special-token YOK (v9/v10 T4 dersi: 4.7GB fp32 OOM gereksizdi).

Watchdog 8.2 saat TEMİZ duruş · GRPO 30 episode · xm.save XLA-güvenli checkpoint.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "ops" / "kaggle" / "train_math_omega_27b" / "train_tpu_spmd_27b.ipynb"


def code(src: str) -> dict:
    return {"cell_type": "code", "execution_count": None, "metadata": {},
            "outputs": [], "source": src.splitlines(keepends=True)}


def md(src: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": src.splitlines(keepends=True)}


MD = """# 🚀 REINMANN-27B: TPU v5e-8 — SPMD SHARDING (Qwen3.8-27B BF16 + LoRA, v5-Gold 6.282)

**Mimari:** SPMD — 8 çipin 128GB HBM'i tek sanal aygıt olarak havuzlanır;
XLA otomatik partitioner 54GB'lık modeli çiplere böler (~7GB/çip → 16GB limitine sığar).
**Veri:** dekontamine v5-Gold — **6.282 örnek** · **GRPO: 30 episode** · **SFT: 1 epoch**
**Disiplin:** 30-dk LoRA checkpoint (son 3, 20GB kota) · 8.2h watchdog temiz duruş · WandB offline fallback"""


C1 = r"""# === 1. ORTAM + SPMD AKTİFLEŞTİRME ===
import os, sys, time, json, math
from pathlib import Path
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

os.environ['PJRT_DEVICE'] = 'TPU'
os.environ['XLA_USE_BF16'] = '1'
os.environ['XLA_AUTO_SPMD'] = '1'   # otomatik sharding (eski API uyumlulugu)

print('=' * 70)
print('REINMANN 27B — TPU v5e-8 SPMD WORKER')
print('=' * 70)
# === Kullanıcı rehberi Hücre 1: TPU v5e uyumlu sabit sürümler ===
# torch~=2.4.0 + torch_xla~=2.4.0: SPMD API'leri (use_spmd, Mesh) bu seride
# stabil; libtpu-releases find-link TPU wheel eşleşmesini garantiler.
!pip install -q torch~=2.4.0 torch_xla[tpu]~=2.4.0 -f https://storage.googleapis.com/libtpu-releases/index.html
!pip install -q transformers peft datasets accelerate trl
!pip install -q sympy mpmath wandb

import torch
import torch_xla
import torch_xla.runtime as xr
print(f'torch_xla: {torch_xla.__version__} | torch: {torch.__version__}')

xr.use_spmd()   # SPMD modu — sanal aygit 8 cipi kapsar
import torch_xla.distributed.spmd as xs
import numpy as np

N = xr.global_runtime_device_count()
print(f'Chip sayisi: {N}')
mesh_shape = (1, N)          # (data=replicated, model=shard-8)
device_ids = np.arange(N)
mesh = xs.Mesh(device_ids, mesh_shape, ('data', 'model'))
print(f'Mesh: {mesh_shape} — axes (data, model)')

device = xm.xla_device()
print(f'XLA sanal aygiti: {device}')
sys.stdout.flush()"""


C2 = r"""# === 2. FSDP KONFIGURASYON DOSYASI (tek kaynak: fsdp_config.json) ===
import torch_xla.core.xla_model as xm
import torch_xla.distributed.spmd as xs
import numpy as np

FSDP_CONFIG_JSON = r'''    {
        "engine":  "xla_spmd_fsdp",
        "comment":  "8 TPU cipi FULL_SHARD: param/grad/optimizer 8 cipe bolunur (54GB/8=6.75GB/cip); LoRA replike; veri replike",
        "model":  "Qwen/Qwen3.8-27B",
        "mesh":  {
                     "shape":  [
                                   1,
                                   8
                               ],
                     "axes":  [
                                  "data",
                                  "model"
                              ],
                     "topology":  "v5e-8"
                 },
        "sharding":  {
                         "base_weights":  "FULL_SHARD",
                         "embeddings":  "FULL_SHARD",
                         "lora_params":  "REPLICATE",
                         "data":  "REPLICATE",
                         "gradient_checkpointing":  true
                     },
        "training":  {
                         "max_len":  3072,
                         "micro_bs":  2,
                         "grad_acc":  8,
                         "sft_epochs":  1,
                         "lr":  0.0002,
                         "optimizer":  "adamw",
                         "weight_decay":  0.01
                     },
        "grpo":  {
                     "episodes":  30,
                     "group":  4,
                     "max_new_tokens":  256,
                     "temperature":  0.7,
                     "top_p":  0.95
                 },
        "watchdog":  {
                         "max_hours":  8.2,
                         "checkpoint_interval_min":  30,
                         "keep_last_checkpoints":  3
                     }
    }'''
CFG_PATH = Path("/kaggle/working/fsdp_config.json")
CFG_PATH.write_text(FSDP_CONFIG_JSON, encoding="utf-8")
cfg = json.loads(CFG_PATH.read_text(encoding="utf-8"))
print(f"FSDP konfigurasyon dosyasi yazildi+okundu: {CFG_PATH}")

# Mesh (config dosyasindan)
mesh_shape = tuple(cfg["mesh"]["shape"])
device_ids = np.arange(xr.global_runtime_device_count())
mesh = xs.Mesh(device_ids, mesh_shape, tuple(cfg["mesh"]["axes"]))
print(f"Mesh: {mesh_shape} axes={cfg[chr(34)+chr(34)][0:0] or list(cfg[chr(109)+chr(101)+chr(115)+chr(104)][chr(97)+chr(120)+chr(101)+chr(115)])}")
device = xm.xla_device()

# Egitim sabitleri (config dosyasindan)
BASE_MODEL = cfg["model"]
MAX_LEN = cfg["training"]["max_len"]
MICRO_BS = cfg["training"]["micro_bs"]
GRAD_ACC = cfg["training"]["grad_acc"]
SFT_EPOCHS = cfg["training"]["sft_epochs"]
LR = cfg["training"]["lr"]
GRPO_EPISODES = cfg["grpo"]["episodes"]
GROUP = cfg["grpo"]["group"]
MAX_HOURS = cfg["watchdog"]["max_hours"]
CKPT_INTERVAL = cfg["watchdog"]["checkpoint_interval_min"] * 60
KEEP_LAST = cfg["watchdog"]["keep_last_checkpoints"]

T0 = time.time()
def budget_left(): return MAX_HOURS * 3600 - (time.time() - T0)

STATE_FILE = CKPT / "training_state.json"
state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {
    "epoch": 0, "grpo_done": 0}

def save_ckpt(model, tag):
    out = CKPT / tag
    out.mkdir(parents=True, exist_ok=True)
    lora_state = {k: v for k, v in model.state_dict().items() if "lora_" in k}
    xm.save(lora_state, str(out / "adapter.pt"))
    STATE_FILE.write_text(json.dumps(state))
    print(f"  CHECKPOINT: {tag} ({len(lora_state)} tensor)", flush=True)
    dirs = sorted([d for d in CKPT.glob("step_*")], key=lambda p: p.name)
    for old in dirs[:-KEEP_LAST]:
        for f in old.rglob("*"): f.unlink(missing_ok=True)
        old.rmdir()

def latest_ckpt():
    dirs = sorted([d for d in CKPT.glob("step_*")], key=lambda p: p.name)
    return dirs[-1] if dirs else None

def mem_report(tag):
    try:
        info = xm.get_memory_info(device)
        print(f"  [MEM {tag}] {info}", flush=True)
    except Exception as e:
        print(f"  [MEM {tag}] alinamadi: {e}")

print(f"Model: {BASE_MODEL} | max_len={MAX_LEN} | {MICRO_BS}x{GRAD_ACC} | "
      f"epoch={SFT_EPOCHS} | grpo={GRPO_EPISODES} | watchdog={MAX_HOURS}h")
sys.stdout.flush()"""


C3 = r"""# === 3. WANDB (secret yoksa offline) ===
import wandb
try:
    from kaggle_secrets import UserSecretsClient
    wandb.login(key=UserSecretsClient().get_secret('wandb_api_key'))
    wandb.init(project='reinmann-math-omega-27b-ultra',
               name=f'tpu_spmd_{time.strftime("%Y%m%d_%H%M")}',
               config={'model': BASE_MODEL, 'precision': 'bf16-spmd-tpu-v5e8',
                       'lora': 'r64-a128', 'data': 'v5_gold_decontaminated_6282',
                       'grpo_episodes': GRPO_EPISODES})
    print('WandB baglandi.')
except Exception as e:
    print(f'WandB offline mod: {e}')
    wandb.init(project='reinmann-math-omega-27b-ultra', mode='offline')
sys.stdout.flush()"""


C4 = r"""# === 4. DEKONTAMİNE V5-GOLD (6.282 örnek) ===
INPUT = Path('/kaggle/input')
files = sorted(INPUT.rglob('*v5_gold*.jsonl'))
print('Bulunan:', [f.name for f in files])
assert files, 'v5_gold jsonl yok — dataset surumu!'

dataset_items = []
with open(files[-1], encoding='utf-8') as f:
    for line in f:
        line = line.strip()
        if line:
            dataset_items.append(json.loads(line))
print(f'Yuklenen ornek: {len(dataset_items):,} (beklenen 6,282 dekontamine)')
assert len(dataset_items) > 5000, f'Beklenmedik satir: {len(dataset_items)}'

def format_prompts(items):
    texts = []
    for it in items:
        if 'messages' in it:
            p = ''.join(m['content'] for m in it['messages'] if m['role'] == 'user')
            r = ''.join(m['content'] for m in it['messages'] if m['role'] == 'assistant')
            texts.append(f'<user>\n{p}\n<assistant>\n{r}')
        elif 'input' in it:
            texts.append(f'<user>\n{it["input"]}\n<assistant>\n{it.get("output", "")}')
        elif 'question' in it:
            texts.append(f'<user>\n{it["question"]}\n<assistant>\n{it.get("answer", "")}')
    return [t for t in texts if t.strip()]
sys.stdout.flush()"""


C4B = r"""# === 4b. DISK + MODEL INPUT KONTROLÜ ===
# Model, Kaggle Models input olarak mount edilir (/kaggle/input/...) —
# diskten 1 MB bile harcamaz. Kontrol: mount var mi + checkpoint alani yeterli mi?
import shutil as _shutil
print('Disk alanları:')
for _p in ['/', '/tmp', '/kaggle/working']:
    try:
        _t, _u, _f = _shutil.disk_usage(_p)
        print(f'  {_p:<18} toplam {_t/1e9:6.1f} GB | bos {_f/1e9:6.1f} GB')
    except Exception as _e:
        print(f'  {_p}: {_e}')

work_free = _shutil.disk_usage('/kaggle/working').free / 1e9
if work_free < 10:
    raise SystemExit(f'DUR: /kaggle/working bos alan {work_free:.1f} GB — '
                     'checkpoint icin ~10 GB gerekli.')

# Mount edilmis model input'unu bul (config.json iceren dizin)
model_dirs = [p.parent for p in INPUT.rglob('config.json')]
model_dirs = sorted(set(model_dirs), key=lambda p: len(p.parts))
if model_dirs:
    MODEL_SOURCE = model_dirs[0]
    print(f'Mount edilen model bulundu: {MODEL_SOURCE}')
    print('  (Kaggle Models input — disk kullanimi: 0 MB)')
else:
    MODEL_SOURCE = None
    print('UYARI: /kaggle/input altinda model bulunamadi — HF indirme fallback kullanilacak.')
sys.stdout.flush()"""


C5 = r"""# === 5. TOKENIZER (mount'tan veya HF fallback) ===
from transformers import AutoTokenizer
tokenizer = AutoTokenizer.from_pretrained(
    MODEL_SOURCE or BASE_MODEL, trust_remote_code=True)
tokenizer.pad_token = tokenizer.eos_token
print(f'Tokenizer: {len(tokenizer):,} token')
sys.stdout.flush()"""


C6 = r"""# === 6. MODEL BF16 (mount uzerinden) - LoRA - SPMD sharding ===
from transformers import AutoModelForCausalLM
from peft import LoraConfig, PeftModel, get_peft_model

SRC = MODEL_SOURCE or BASE_MODEL
print(f"Model yukleniyor: {SRC} (BF16)")
with open("/proc/meminfo") as f:
    meminfo = {k: int(v.split()[0]) for k, v in
               (ln.split(":", 1) for ln in f if ":" in ln)}
ram_gb = meminfo.get("MemTotal", 0) / 1e6
print(f"Host RAM: {ram_gb:.0f} GB")
assert ram_gb >= 60, f"Host RAM yetersiz ({ram_gb:.0f} GB) - 27B BF16 CPU yuku icin 60GB+ gerekli"

t0 = time.time()
try:
    model = AutoModelForCausalLM.from_pretrained(
        SRC, torch_dtype=torch.bfloat16, trust_remote_code=True,
        low_cpu_mem_usage=True)
except Exception as exc:
    print(f"CausalLM basarisiz ({exc}) - multimodal yolu:")
    from transformers import AutoModelForImageTextToText
    model = AutoModelForImageTextToText.from_pretrained(
        SRC, torch_dtype=torch.bfloat16, trust_remote_code=True,
        low_cpu_mem_usage=True)
print(f"CPU yukleme: {time.time()-t0:.0f} sn")

model.config.use_cache = False
lora_config = LoraConfig(
    r=64, lora_alpha=128, lora_dropout=0.05,
    target_modules=['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj'],
    bias='none', task_type='CAUSAL_LM')
prev = latest_ckpt()
if prev:
    print(f'Resume: {prev}')
    model = get_peft_model(model, lora_config)
    sd = torch.load(prev / 'adapter.pt', map_location='cpu')
    model.load_state_dict(sd, strict=False)
else:
    model = get_peft_model(model, lora_config)
model.print_trainable_parameters()

# FSDP sharding anotasyonlari (fsdp_config.json sharding bolumunden)
if cfg["sharding"]["embeddings"] == "FULL_SHARD":
    try:
        emb = model.get_input_embeddings().weight
        xs.mark_sharding(emb, mesh, ("model", None))  # vocab boyunca shard
        print("Embedding FULL_SHARD anotasyonu uygulandi.")
    except Exception as _e:
        print(f"Embedding anotasyonu atlandi (auto-partitioner devrede): {_e}")


print('Model SPMD sanal aygitina tasinuyor (otomatik shard ~7GB/cip)...')
t1 = time.time()
model.to(device)
print(f'Tasma: {time.time()-t1:.0f} sn')
mem_report('model.to sonrasi')

model.train()
try:
    model.gradient_checkpointing_enable()
    print('Gradient checkpointing acik.')
except Exception as e:
    print(f'Grad checkpointing acilamadi (SPMD aktivasyon sharding kapsar — devam): {e}')
sys.stdout.flush()"""


C7 = r"""# === 7. SFT EĞİTİM DÖNGÜSÜ (torch_xla GERÇEK adımlar) ===
texts = format_prompts(dataset_items)
print(f'SFT metni: {len(texts):,} — tokenizasyon...')

class SftSet(torch.utils.data.Dataset):
    def __len__(self): return len(texts)
    def __getitem__(self, i):
        enc = tokenizer(texts[i], truncation=True, max_length=MAX_LEN)
        ids = enc['input_ids']
        return {'input_ids': ids, 'labels': ids}

def collate(batch):
    mx = max(len(b['input_ids']) for b in batch)
    pad = tokenizer.pad_token_id
    inp, lab, msk = [], [], []
    for b in batch:
        n = len(b['input_ids'])
        inp.append(b['input_ids'] + [pad] * (mx - n))
        lab.append(b['input_ids'] + [-100] * (mx - n))
        msk.append([1] * n + [0] * (mx - n))
    return (torch.tensor(inp), torch.tensor(lab), torch.tensor(msk))

train_ds = SftSet()
loader = torch.utils.data.DataLoader(train_ds, batch_size=MICRO_BS,
                                     shuffle=True, collate_fn=collate,
                                     drop_last=True)
params = [p for p in model.parameters() if p.requires_grad]
optimizer = torch.optim.AdamW(params, lr=LR, weight_decay=0.01)
steps_per_epoch = math.ceil(len(loader) / GRAD_ACC)
total_opt_steps = int(steps_per_epoch * SFT_EPOCHS)
print(f'Epoch {SFT_EPOCHS} | optimizasyon adimi: {total_opt_steps} '
      f'| micro: {len(loader)}')

model.train()
opt_step, micro = 0, 0
last_save = time.time()
t_start = time.time()
done = state['epoch'] >= SFT_EPOCHS

for epoch in range(int(state['epoch']), int(SFT_EPOCHS) + int(SFT_EPOCHS % 1 > 0)):
    if done or budget_left() <= 900:
        break
    for inp, lab, msk in loader:
        if budget_left() <= 900:
            print('WATCHDOG: SFT butcesi tukendi — temiz durus'); done = True; break
        inp, lab, msk = inp.to(device), lab.to(device), msk.to(device)
        out = model(input_ids=inp, attention_mask=msk, labels=lab)
        (out.loss / GRAD_ACC).backward()
        micro += 1
        if micro % GRAD_ACC == 0:
            xm.optimizer_step(optimizer)
            optimizer.zero_grad()
            xm.mark_step()
            opt_step += 1
            if opt_step % 5 == 0:
                el = time.time() - t_start
                print(f'  adim {opt_step}/{total_opt_steps} — loss '
                      f'{float(out.loss.detach()):.4f} — {el/60:.1f} dk', flush=True)
                wandb.log({'sft_step': opt_step,
                           'loss': float(out.loss.detach())})
            if time.time() - last_save >= CKPT_INTERVAL:
                save_ckpt(model, f'step_{opt_step:06d}')
                last_save = time.time()
    state['epoch'] = epoch + 1
    state['completed_sft_batches'] = micro
    save_ckpt(model, f'step_{opt_step:06d}_ep{state["epoch"]}')
    if state['epoch'] >= SFT_EPOCHS:
        done = True

mem_report('SFT sonrasi')
print(f'SFT TAMAM: {opt_step} optimizasyon / {micro} micro adim.')
sys.stdout.flush()"""


C8 = r"""# === 8. GRPO — 30 EPISODE (deterministik ödül, bütçe-korumalı) ===
def reward_fn(prompt, completion, expected=''):
    r = 0.0
    low = completion.lower()
    if 'sorry' in low or 'sorryax' in low: r -= 2.0
    if 'assuming rh' in low or 'assume the riemann hypothesis' in low: r -= 2.0
    if 'nc_violation: true' in low or 'nc-11 violation' in low: r -= 2.0
    if completion.count('PATH ') + completion.count('Path ') >= 5: r += 1.0
    if '<self_check>' in completion and '</self_check>' in completion: r += 0.5
    if expected and expected.strip() in completion: r += 3.0
    return r

model.train()
import random as _rnd
_rnd.seed(41)
done_eps = state.get('grpo_done', 0)
start_ep = done_eps + 1
print(f'GRPO: episode {start_ep} -> {GRPO_EPISODES}')
for ep in range(start_ep, GRPO_EPISODES + 1):
    if budget_left() <= 900:
        print(f'WATCHDOG: GRPO {ep} oncesi butce tukendi.'); break
    sample = _rnd.choice(dataset_items)
    prompts_ = format_prompts([sample])
    if not prompts_: continue
    prompt_text = prompts_[0].split('<assistant>\n')[0] + '<assistant>\n'
    expected = str(sample.get('answer', sample.get('output', '')))
    enc = tokenizer(prompt_text, return_tensors='pt', truncation=True,
                    max_length=MAX_LEN)
    enc = {k: v.to(device) for k, v in enc.items()}
    with torch.no_grad():
        gen = model.generate(**enc, max_new_tokens=256, do_sample=True,
                             temperature=0.7, top_p=0.95,
                             num_return_sequences=GROUP,
                             pad_token_id=tokenizer.eos_token_id)
    comps = tokenizer.batch_decode(gen[:, enc['input_ids'].shape[1]:],
                                   skip_special_tokens=True)
    rewards = [reward_fn(prompt_text, c, expected) for c in comps]
    gmean = sum(rewards) / len(rewards)
    pos = [(c, r - gmean) for c, r in zip(comps, rewards) if r > gmean]
    if pos:
        loss_t = torch.tensor(0.0, device=device)
        for comp_text, adv in pos:
            ids = tokenizer(prompt_text + comp_text, return_tensors='pt',
                            truncation=True, max_length=MAX_LEN)
            ids = {k: v.to(device) for k, v in ids.items()}
            labels = ids['input_ids'].clone()
            labels[:, :enc['input_ids'].shape[1]] = -100
            loss_t = loss_t + adv * model(**ids, labels=labels).loss
        (loss_t / len(pos)).backward()
        xm.optimizer_step(optimizer)
        optimizer.zero_grad()
        xm.mark_step()
    state['grpo_done'] = ep
    wandb.log({'grpo_episode': ep, 'reward_mean': gmean})
    if ep % 5 == 0:
        save_ckpt(model, f'step_grpo_{ep:04d}')
        print(f'GRPO {ep}/{GRPO_EPISODES} — ort. odul {gmean:.2f}', flush=True)
print(f'GRPO bitti: {state["grpo_done"]} episode toplam.')
sys.stdout.flush()"""


C9 = r"""# === 9. FİNAL + ÖZET ===
save_ckpt(model, 'qlora-final')
wandb.finish()
total_h = (time.time() - T0) / 3600
print('=' * 70)
print(f'OTURUM OZETI: {total_h:.2f} saat | SFT epoch: {state["epoch"]} | '
      f'GRPO episode: {state["grpo_done"]}')
for d in sorted(CKPT.glob('step_*')) + sorted(CKPT.glob('qlora-final')):
    sz = sum(f.stat().st_size for f in d.rglob('*') if f.is_file())
    print(f'  {d.name}: {sz/1e6:.1f} MB')
print('Kernel TEMIZ tamamlandi — cikti guvenle kaydedilir.')
print('=' * 70)"""


nb = {
    "cells": [md(MD), code(C1), code(C2), code(C3), code(C4), code(C4B),
              code(C5), code(C6), code(C7), code(C8), code(C9)],
    "metadata": {"accelerator": "TPU",
                 "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                 "language_info": {"name": "python"}},
    "nbformat": 4, "nbformat_minor": 4,
}
OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(nb, f, ensure_ascii=False, indent=1)
print(f"Notebook uretildi: {OUT} ({OUT.stat().st_size/1024:.1f} KB)")
