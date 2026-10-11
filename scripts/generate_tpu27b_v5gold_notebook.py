"""
scripts/generate_tpu27b_v5gold_notebook.py — Kaggle TPU v5e-8 için GERÇEK eğitim notebook'u.

Üretim: ops/kaggle/train_math_omega_27b/train_tpu27b_v5gold.ipynb

DÜRÜSTLÜK NOTLARI (eski TPU notebook'uyla karşılaştırma):
  - Eski "1000-EPISODE GRPO SEANS MOTORU" sahteydi: while döngüsü yalnız sayacı
    artırıyordu — hiç forward/backward yoktu. Bu notebook GERÇEK SFT eğitimi yapar.
  - Model: Qwen/Qwen3.8-27B BF16 (bnb 4-bit CUDA-önelidir; TPU'da BF16 doğrudan sığar
    — v5e-8 = 128GB HBM).
  - Veri: DEKONTAMİNE v5-Gold (6.282 örnek) jsonl; eski 1.766'lık npy/parquet DEĞİL.
  - torch_xla ile gerçek TPU adımları; 30-dk LoRA checkpoint (xm.save), 8.2-saat
    watchdog TEMİZ duruş; GRPO bütçe-korumalı bonus faz.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "ops" / "kaggle" / "train_math_omega_27b" / "train_tpu27b_v5gold.ipynb"


def cell_code(src: str) -> dict:
    return {"cell_type": "code", "execution_count": None, "metadata": {},
            "outputs": [], "source": src.splitlines(keepends=True)}


def cell_md(src: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": src.splitlines(keepends=True)}


MD = """# 🚀 REINMANN-27B: Kaggle TPU v5e-8 — GERÇEK SFT + GRPO (v5-Gold dekontamine)

**Model:** Qwen/Qwen3.8-27B · **BF16** (bnb 4-bit CUDA-önelidir; TPU'da gerek yok — 128GB HBM)
**Veri:** `real_math_master_dataset_v5_gold.jsonl` — **6.282 dekontamine örnek** (GLM audit F1.2)
**Eğitim:** LoRA r=64/α128 (tüm proj) + torch_xla gerçek TPU adımları
**Disiplin:** 30-dk checkpoint (xm.save) · 8.2-saat watchdog TEMİZ duruş · GRPO bütçe-korumalı

> Bu notebook eski "1000-episode" taslağının AKSİNE gerçek forward/backward ile eğitir."""


C1 = r"""# === 1. ORTAM + TPU KONTROLÜ ===
import os, sys, time, json, math
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass
os.environ['PJRT_DEVICE'] = 'TPU'
os.environ['XLA_USE_BF16'] = '1'
print('=' * 70)
print('REINMANN 27B — TPU v5e-8 GERÇEK EĞİTİM WORKER')
print('=' * 70)
os.system('pip install -q -U transformers peft accelerate datasets sympy mpmath wandb 2>&1 | tail -1')

import torch
import torch_xla.core.xla_model as xm
import torch_xla.distributed.parallel_loader as pl

try:
    import jax
    print(f'JAX TPU: {jax.devices()} ({jax.device_count()} cip)')
except Exception as e:
    print(f'JAX kontrolu atlandi: {e}')

device = xm.xla_device()
print(f'PyTorch XLA aygiti: {device} (torch {torch.__version__})')
sys.stdout.flush()"""


C2 = r"""# === 2. SABITLER + WATCHDOG + CHECKPOINT YÖNETİMİ ===
BASE_MODEL = 'Qwen/Qwen3.8-27B'
MAX_LEN = int(os.environ.get('REINMANN_MAX_LEN', '2048'))
MICRO_BS = int(os.environ.get('REINMANN_MICRO_BS', '2'))
GRAD_ACC = int(os.environ.get('REINMANN_GRAD_ACC', '8'))
SFT_EPOCHS = float(os.environ.get('REINMANN_SFT_EPOCHS', '1'))
LR = float(os.environ.get('REINMANN_LR', '2e-4'))
GRPO_EPISODES = int(os.environ.get('REINMANN_GRPO_EPISODES', '10'))
GROUP = 4

T0 = time.time()
MAX_HOURS = float(os.environ.get('REINMANN_MAX_HOURS', '8.2'))
def budget_left(): return MAX_HOURS * 3600 - (time.time() - T0)

CKPT = Path('/kaggle/working/checkpoints')
CKPT.mkdir(parents=True, exist_ok=True)
STATE_FILE = CKPT / 'training_state.json'
KEEP_LAST = 3  # 20GB cikti limiti

state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {
    'completed_sft_batches': 0, 'epoch': 0, 'grpo_done': 0}

def save_ckpt(model, tag):
    import torch_xla.core.xla_model as xm_
    out = CKPT / tag
    out.mkdir(parents=True, exist_ok=True)
    lora_state = {k: v for k, v in model.state_dict().items() if 'lora_' in k}
    xm_.save(lora_state, str(out / 'adapter.pt'))
    STATE_FILE.write_text(json.dumps(state))
    print(f'  CHECKPOINT: {tag} kaydedildi', flush=True)
    dirs = sorted([d for d in CKPT.glob('step_*')], key=lambda p: p.name)
    for old in dirs[:-KEEP_LAST]:
        for f in old.rglob('*'): f.unlink(missing_ok=True)
        old.rmdir()

def latest_ckpt():
    dirs = sorted([d for d in CKPT.glob('step_*')], key=lambda p: p.name)
    return dirs[-1] if dirs else None

print(f'Model: {BASE_MODEL} | max_len={MAX_LEN} | micro_bs={MICRO_BS}xacc{GRAD_ACC} '
      f'| epoch={SFT_EPOCHS} | watchdog={MAX_HOURS}h | kaldı: {budget_left()/3600:.2f}h')
sys.stdout.flush()"""


C3 = r"""# === 3. WANDB (secret yoksa offline) ===
import wandb
try:
    from kaggle_secrets import UserSecretsClient
    wandb.login(key=UserSecretsClient().get_secret('wandb_api_key'))
    wandb.init(project='reinmann-math-omega-27b-ultra',
               name=f'tpu_v5e_{time.strftime("%Y%m%d_%H%M")}',
               config={'model': BASE_MODEL, 'precision': 'bf16-tpu',
                       'lora': 'r64-a128', 'data': 'v5_gold_decontaminated_6282'})
    print('WandB baglandi.')
except Exception as e:
    print(f'WandB offline mod: {e}')
    wandb.init(project='reinmann-math-omega-27b-ultra', mode='offline')
sys.stdout.flush()"""


C4 = r"""# === 4. DEKONTAMİNE V5-GOLD (6.282 örnek) ===
INPUT = Path('/kaggle/input')
files = sorted(INPUT.rglob('*v5_gold*.jsonl'))
print('Bulunan:', [f.name for f in files])
assert files, 'v5_gold jsonl yok — dataset surumunu kontrol et!'

dataset_items = []
with open(files[-1], encoding='utf-8') as f:
    for line in f:
        line = line.strip()
        if line:
            dataset_items.append(json.loads(line))
print(f'Yuklenen ornek: {len(dataset_items):,} (beklenen 6,282 dekontamine)')
assert len(dataset_items) > 5000, f'Beklenmedik satir sayisi: {len(dataset_items)}'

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


C5 = r"""# === 5. TOKENIZER (özel token YOK — resize YOK; v9/v10 T4 dersleri) ===
from transformers import AutoTokenizer
tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, trust_remote_code=True)
tokenizer.pad_token = tokenizer.eos_token
print(f'Tokenizer: {len(tokenizer):,} token (embedding resize YOK)')
sys.stdout.flush()"""


C6 = r"""# === 6. MODEL (BF16, TPU) + LoRA + RESUME ===
from transformers import AutoModelForCausalLM
from peft import LoraConfig, PeftModel, get_peft_model

print('Model BF16 yukleniyor (27B — TPU HBM 128GB)...')
t0 = time.time()
try:
    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL, torch_dtype=torch.bfloat16, trust_remote_code=True)
except Exception as exc:
    print(f'CausalLM basarisiz ({exc}) — multimodal yolu:')
    from transformers import AutoModelForImageTextToText
    model = AutoModelForImageTextToText.from_pretrained(
        BASE_MODEL, torch_dtype=torch.bfloat16, trust_remote_code=True)
print(f'Model {time.time()-t0:.0f} sn surde yuklendi.')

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
model.to(device)
model.train()
try:
    model.gradient_checkpointing_enable()
except Exception as e:
    print(f'grad ckpt uyarisi: {e}')
sys.stdout.flush()"""


C7 = r"""# === 7. RUNTIME TOKENIZASYON + SFT EĞİTİM DÖNGÜSÜ (torch_xla, GERÇEK adımlar) ===
texts = format_prompts(dataset_items)
print(f'SFT metni: {len(texts):,} — tokenizasyon basliyor...')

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
loader = torch.utils.data.DataLoader(
    train_ds, batch_size=MICRO_BS, shuffle=True,
    collate_fn=collate, drop_last=True)

params = [p for p in model.parameters() if p.requires_grad]
optimizer = torch.optim.AdamW(params, lr=LR, weight_decay=0.01)
steps_per_epoch = math.ceil(len(loader) / GRAD_ACC)
total_opt_steps = int(steps_per_epoch * SFT_EPOCHS)
print(f'Epoch: {SFT_EPOCHS} | optimizasyon adimi: {total_opt_steps} '
      f'(micro {len(loader)} / acc {GRAD_ACC})')

def move(inp, lab, msk):
    return (inp.to(device), lab.to(device), msk.to(device))

model.train()
opt_step = 0
micro = 0
last_save = time.time()
t_start = time.time()
done = state['epoch'] >= SFT_EPOCHS

for epoch in range(int(state['epoch']), int(SFT_EPOCHS) + int(SFT_EPOCHS % 1 > 0)):
    if done or budget_left() <= 600:
        break
    for inp, lab, msk in loader:
        if budget_left() <= 600:
            print('WATCHDOG: SFT bütçe tükendi — temiz durus'); done = True; break
        inp, lab, msk = move(inp, lab, msk)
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
                wandb.log({'sft_step': opt_step, 'loss': float(out.loss.detach())})
            if time.time() - last_save >= 1800:
                save_ckpt(model, f'step_{opt_step:06d}')
                last_save = time.time()
    state['epoch'] = epoch + 1
    state['completed_sft_batches'] = micro
    save_ckpt(model, f'step_{opt_step:06d}_ep{state["epoch"]}')
    if state['epoch'] >= SFT_EPOCHS:
        done = True

save_ckpt(model, 'after_sft')
print(f'SFT TAMAM: {opt_step} optimizasyon adimi, {micro} micro adim.')
sys.stdout.flush()"""


C8 = r"""# === 8. GRPO (deterministik ödül, bütçe-korumalı bonus faz) ===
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
for ep in range(1, GRPO_EPISODES + 1):
    if budget_left() <= 900:  # son 15 dk: final kayit icin birak
        print(f'WATCHDOG: GRPO {ep} oncesi butce tukendi.'); break
    sample = _rnd.choice(dataset_items)
    prompts_ = format_prompts([sample])
    if not prompts_: continue
    prompt_text = prompts_[0].split('<assistant>\n')[0] + '<assistant>\n'
    expected = str(sample.get('answer', sample.get('output', '')))
    enc = tokenizer(prompt_text, return_tensors='pt', truncation=True, max_length=MAX_LEN)
    enc = {k: v.to(device) for k, v in enc.items()}
    with torch.no_grad():
        gen = model.generate(**enc, max_new_tokens=256, do_sample=True,
                            temperature=0.7, top_p=0.95,
                            num_return_sequences=GROUP,
                            pad_token_id=tokenizer.eos_token_id)
    comps = tokenizer.batch_decode(gen[:, enc['input_ids'].shape[1]:], skip_special_tokens=True)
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
print(f'GRPO bitti: {state["grpo_done"]} episode.')
sys.stdout.flush()"""


C9 = r"""# === 9. FİNAL KAYIT + ÖZET ===
save_ckpt(model, 'qlora-final')
wandb.finish()
total_h = (time.time() - T0) / 3600
print('=' * 70)
print(f'OTURUM OZETI: {total_h:.2f} saat | SFT adim: {state["completed_sft_batches"]} micro '
      f'| GRPO episode: {state["grpo_done"]}')
for d in sorted(CKPT.glob('step_*')) + sorted(CKPT.glob('after_*')) + sorted(CKPT.glob('qlora-final')):
    sz = sum(f.stat().st_size for f in d.rglob('*') if f.is_file())
    print(f'  {d.name}: {sz/1e6:.1f} MB')
print('Kernel TEMIZ tamamlandi — cikti guvenle kaydedilir.')
print('=' * 70)"""


nb = {
    "cells": [cell_md(MD), cell_code(C1), cell_code(C2), cell_code(C3), cell_code(C4),
              cell_code(C5), cell_code(C6), cell_code(C7), cell_code(C8), cell_code(C9)],
    "metadata": {"accelerator": "TPU",
                 "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                 "language_info": {"name": "python"}},
    "nbformat": 4, "nbformat_minor": 4,
}
OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(nb, f, ensure_ascii=False, indent=1)
print(f"Notebook uretildi: {OUT} ({OUT.stat().st_size/1024:.1f} KB)")
