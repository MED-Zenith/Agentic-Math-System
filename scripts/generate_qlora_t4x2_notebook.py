"""
scripts/generate_qlora_t4x2_notebook.py — Kaggle T4 x2 için Qwen3.8-27B QLoRA notebook üretici.

Üretim: ops/kaggle/train_math_omega_27b/train_math_omega_qlora_t4x2.ipynb

Donanım gerçeği (Kaggle GPU = T4 x2, 2x16GB, BF16 YOK):
  - 27B 4-bit NF4 (~14.5GB agirlik) device_map='auto' ile Iki T4'ye sharding
  - compute dtype FP16 (T4 BF16 desteklemez)
  - gradient checkpointing ZORUNLU, batch 1 x grad_acc 16, MAX_LEN 2048
  - Watchdog 8.2 saat -> control.should_training_stop (TEMIZ durus; Kaggle
    cikti kaydi yalniz basariyla biten koşularda yapilir)
  - 30 dakikada bir checkpoint, son 3 tutulur (20GB cikti limiti)
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "ops" / "kaggle" / "train_math_omega_27b" / "train_math_omega_qlora_t4x2.ipynb"


def cell_code(src: str) -> dict:
    return {"cell_type": "code", "execution_count": None, "metadata": {},
            "outputs": [], "source": src.splitlines(keepends=True)}


def cell_md(src: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": src.splitlines(keepends=True)}


MD_HEADER = """# 🚀 REINMANN-MATHΩ-27B-ULTRA: Kaggle T4 x2 QLoRA (4-bit NF4 + FP16 LoRA)

**Model:** Qwen/Qwen3.8-27B (27B, Apache 2.0)
**Donanım:** Kaggle GPU T4 x2 (2×16GB, toplam 32GB; **BF16 yok → FP16**)
**Veri:** `real_math_master_dataset_v5_gold.jsonl` — **DEKONTAMINE v5-Gold, 6.282 örnek**
(GLM audit F1.2: AIME 1983-2024 / ProofNet / MATH-500 eval parmak izleri eğitimden çıkarıldı)
**Disiplin:** 30-dk checkpoint (son 3 tutulur) · 8.2-saat watchdog TEMİZ duruş · GRPO deterministik ödül motoru

> Not: 'Q4_K_M' GGUF çıkarım formatıdır; eğitim karşılığı bnb 4-bit NF4'tür."""


C1_SETUP = r"""# === 1. ORTAM + GPU KONTROLÜ ===
import os, sys, time, json, gc
from pathlib import Path

# Kaggle ipython OutStream'inde reconfigure yok — korumali yap
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass
# v9 dersibiri: T4 fragmentasyonu — OOM onleme (torch import ONCE)
os.environ['PYTORCH_CUDA_ALLOC_CONF'] = 'expandable_segments:True'
print('=' * 70)
print('REINMANN 27B QLoRA — T4 x2 WORKER BAŞLATILIYOR')
print('=' * 70)
os.system('pip install -q -U bitsandbytes peft accelerate transformers datasets sympy mpmath wandb 2>&1 | tail -1')

import torch
print(f'PyTorch: {torch.__version__} | CUDA: {torch.cuda.is_available()} | GPU sayisi: {torch.cuda.device_count()}')
for i in range(torch.cuda.device_count()):
    p = torch.cuda.get_device_properties(i)
    print(f'  GPU{i}: {torch.cuda.get_device_name(i)} — {p.total_memory/1e9:.1f} GB')
BF16 = torch.cuda.is_bf16_supported()
print(f'BF16 destekli mi: {BF16}  ->  compute dtype: {"bfloat16" if BF16 else "float16"}')
assert torch.cuda.device_count() >= 1, 'GPU yok!'
sys.stdout.flush()"""


C2_CONSTANTS = r"""# === 2. SABITLER + WATCHDOG + CHECKPOINT YÖNETİMİ ===
BASE_MODEL = 'Qwen/Qwen3.8-27B'
MAX_LEN     = int(os.environ.get('REINMANN_MAX_LEN', '2048'))   # T4 VRAM disiplini
SFT_EPOCHS  = float(os.environ.get('REINMANN_SFT_EPOCHS', '1'))
GRPO_EPISODES = int(os.environ.get('REINMANN_GRPO_EPISODES', '20'))
BATCH, GRAD_ACC, GROUP = 1, 16, 4

T0 = time.time()
MAX_HOURS = float(os.environ.get('REINMANN_MAX_HOURS', '8.2'))
def budget_left(): return MAX_HOURS * 3600 - (time.time() - T0)

CKPT = Path('/kaggle/working/checkpoints')
CKPT.mkdir(parents=True, exist_ok=True)
KEEP_LAST = 3  # 20GB çıktı limiti disiplini

def save_ckpt(model, tokenizer, tag=None):
    global _CK_N
    _CK_N = getattr(save_ckpt, '_n', 0) + 1
    save_ckpt._n = _CK_N
    out = CKPT / (tag or f'qlora-v{_CK_N:04d}')
    model.save_pretrained(out)
    tokenizer.save_pretrained(out)
    print(f'  CHECKPOINT: {out.name} kaydedildi', flush=True)
    # rotasyon: eskiyi sil
    dirs = sorted([d for d in CKPT.glob('qlora-v*')], key=lambda p: p.name)
    for old in dirs[:-KEEP_LAST]:
        for f in old.rglob('*'):
            f.unlink(missing_ok=True)
        old.rmdir()
    return out

def latest_ckpt():
    dirs = sorted([d for d in CKPT.glob('qlora-v*')], key=lambda p: p.name)
    return dirs[-1] if dirs else None

print(f'Sabitleme: model={BASE_MODEL} max_len={MAX_LEN} epoch={SFT_EPOCHS} grpo={GRPO_EPISODES}')
print(f'Watchdog: {MAX_HOURS} saat | budget_left: {budget_left()/3600:.2f} saat')
sys.stdout.flush()"""


C3_WANDB = r"""# === 3. WANDB (secret yoksa offline — eğitim aksamaz) ===
import wandb
try:
    from kaggle_secrets import UserSecretsClient
    wandb.login(key=UserSecretsClient().get_secret('wandb_api_key'))
    wandb.init(project='reinmann-math-omega-27b-ultra',
               name=f't4x2_qlora_{time.strftime("%Y%m%d_%H%M")}',
               config={'model': BASE_MODEL, 'quant': '4bit-NF4-fp16',
                       'lora': 'r64-a128', 'data': 'v5_gold_decontaminated_6282'})
    print('WandB baglandi.')
except Exception as e:
    print(f'WandB secret yok — offline mod: {e}')
    wandb.init(project='reinmann-math-omega-27b-ultra', mode='offline')
sys.stdout.flush()"""


C4_DATA = r"""# === 4. DEKONTAMİNE V5-GOLD VERİSİ (6.282 örnek beklenir) ===
INPUT = Path('/kaggle/input')
files = list(INPUT.rglob('*v5_gold*.jsonl'))
print('Bulunan dosyalar:', [str(f) for f in files])
assert files, 'v5_gold jsonl bulunamadi — dataset surumu kontrol edin!'
data_file = files[0]

dataset_items = []
with open(data_file, 'r', encoding='utf-8') as f:
    for line in f:
        line = line.strip()
        if line:
            dataset_items.append(json.loads(line))
print(f'Yuklenen ornek: {len(dataset_items):,} (beklenen: 6,282 — dekontamine)')
assert len(dataset_items) > 5000, f'Beklenmedik satir sayisi: {len(dataset_items)}'
sys.stdout.flush()"""


C5_TOKENIZER = r"""# === 5. TOKENIZER ===
# v9 dersibiri: 12 'REINMANN ozel tokeni' + resize_token_embeddings GPU0'da
# 4.73 GiB fp32 embedding ayirmaya calisirken OOM'u patlatti. v5-Gold verisi
# duz metin (<user>/<assistant> ISLIGI degil) kullandigi icin ozel token
# GEREKSIZDIR -> eklemiyoruz, embedding'i buyutmuyoruz (4.7+ GB tasarruf).
from transformers import AutoTokenizer
tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, trust_remote_code=True)
tokenizer.pad_token = tokenizer.eos_token
print(f'Tokenizer hazir: sozluk {len(tokenizer):,} token (embedding resize YOK)')
sys.stdout.flush()"""


C6_MODEL = r"""# === 6. QLoRA: 4-bit NF4 model + FP16 LoRA (T4 x2 sharding) ===
from transformers import AutoModelForCausalLM, BitsAndBytesConfig
from peft import LoraConfig, PeftModel, get_peft_model, prepare_model_for_kbit_training

compute_dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
bnb_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type='nf4',
    bnb_4bit_compute_dtype=compute_dtype,
    bnb_4bit_use_double_quant=True,
)
print('Model 4-bit NF4 yukleniyor (device_map=auto ile 2 GPU shard)...')
try:
    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL, quantization_config=bnb_config,
        device_map='auto', trust_remote_code=True)
except Exception as exc:
    print(f'CausalLM yolu basarisiz ({exc}) — multimodal yolu deneniyor...')
    from transformers import AutoModelForImageTextToText
    model = AutoModelForImageTextToText.from_pretrained(
        BASE_MODEL, quantization_config=bnb_config,
        device_map='auto', trust_remote_code=True)

model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
# v9 dersibiri: resize_token_embeddings KALDIRILDI (4.73 GiB fp32 ayirim GPU0'da
# OOM patlatti; ozel token eklenmedigi icin resize gereksiz).
model.config.use_cache = False

lora_config = LoraConfig(
    r=64, lora_alpha=128, lora_dropout=0.05,
    target_modules=['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj'],
    bias='none', task_type='CAUSAL_LM',
)
prev = latest_ckpt()
if prev:
    print(f'Checkpoint devam: {prev}')
    model = PeftModel.from_pretrained(model, str(prev), is_trainable=True)
else:
    model = get_peft_model(model, lora_config)
model.print_trainable_parameters()
for i in range(torch.cuda.device_count()):
    print(f'  GPU{i} bellek: {torch.cuda.memory_allocated(i)/1e9:.2f} GB')
sys.stdout.flush()"""


C7_SFT = r"""# === 7. SFT (Trainer + Watchdog: temiz duruş, 30-dk checkpoint) ===
from torch.utils.data import Dataset as TorchDataset
from transformers import (DataCollatorForLanguageModeling, Trainer,
                          TrainerCallback, TrainingArguments)

def format_prompts(items):
    texts = []
    for item in items:
        if 'messages' in item:
            p = ''.join(m['content'] for m in item['messages'] if m['role'] == 'user')
            r = ''.join(m['content'] for m in item['messages'] if m['role'] == 'assistant')
            texts.append(f'<user>\n{p}\n<assistant>\n{r}')
        elif 'input' in item:
            texts.append(f'<user>\n{item["input"]}\n<assistant>\n{item.get("output", "")}')
        elif 'question' in item:
            texts.append(f'<user>\n{item["question"]}\n<assistant>\n{item.get("answer", "")}')
    return [t for t in texts if t.strip()]

class JsonlSft(TorchDataset):
    def __init__(self, texts): self.texts = texts
    def __len__(self): return len(self.texts)
    def __getitem__(self, i):
        enc = tokenizer(self.texts[i], truncation=True, max_length=MAX_LEN, return_tensors='pt')
        ids = enc['input_ids'][0]
        return {'input_ids': ids, 'labels': ids.clone()}

class WatchdogCB(TrainerCallback):
    def __init__(self):
        self.last_save = time.time()
    def on_step_end(self, args, state, control, model=None, **kw):
        now = time.time()
        if now - self.last_save >= 1800 or budget_left() <= 0:
            save_ckpt(model, tokenizer)
            self.last_save = now
        if budget_left() <= 0:
            print(f'WATCHDOG: butce tukendi — TEMIZ durus ({MAX_HOURS} saat)', flush=True)
            control.should_training_stop = True
        return control

texts = format_prompts(dataset_items)
print(f'SFT metni: {len(texts):,}')
args = TrainingArguments(
    output_dir=str(CKPT / 'trainer'),
    num_train_epochs=SFT_EPOCHS,
    per_device_train_batch_size=BATCH,
    gradient_accumulation_steps=GRAD_ACC,
    learning_rate=2e-4, warmup_ratio=0.03, lr_scheduler_type='cosine',
    fp16=not BF16, bf16=BF16,
    logging_steps=10, save_strategy='no', report_to='none',
    optim='paged_adamw_8bit',
)
trainer = Trainer(model=model, args=args,
                  train_dataset=JsonlSft(texts),
                  data_collator=DataCollatorForLanguageModeling(tokenizer, mlm=False),
                  callbacks=[WatchdogCB()])
print('SFT basliyor... (T4x2 27B 4-bit: yavastir; sabirli olun)')
trainer.train()
save_ckpt(model, tokenizer, tag='after_sft')
print('SFT TAMAM.')
sys.stdout.flush()"""


C8_GRPO = r"""# === 8. DETERMINISTIK GRPO (grup-relative advantage, budget-korumali) ===
def evaluate_deterministic_reward(prompt, completion, expected_answer=''):
    reward = 0.0
    low = completion.lower()
    if 'sorry' in low or 'sorryax' in low: reward -= 2.0
    if 'assuming rh' in low or 'assume the riemann hypothesis' in low: reward -= 2.0
    if 'nc_violation: true' in low or 'nc-11 violation' in low: reward -= 2.0
    if completion.count('PATH ') + completion.count('Path ') >= 5: reward += 1.0
    if '<self_check>' in completion and '</self_check>' in completion: reward += 0.5
    if expected_answer and expected_answer.strip() in completion: reward += 3.0
    return reward

model.train()
rng = torch.Generator().manual_seed(41)
done_eps = 0
for ep in range(1, GRPO_EPISODES + 1):
    if budget_left() <= 300:  # son 5 dk: final kayit icin birak
        print(f'WATCHDOG: GRPO episode {ep} oncesi butce tukendi — duruluyor.')
        break
    sample = dataset_items[int(torch.randint(len(dataset_items), (1,), generator=rng))]
    prompts = format_prompts([sample])
    if not prompts: continue
    prompt_text = prompts[0].split('<assistant>\n')[0] + '<assistant>\n'
    expected = str(sample.get('answer', sample.get('output', '')))
    enc = tokenizer(prompt_text, return_tensors='pt', truncation=True, max_length=MAX_LEN).to(model.device)
    with torch.no_grad():
        gen = model.generate(**enc, max_new_tokens=384, do_sample=True,
                             temperature=0.7, top_p=0.95,
                             num_return_sequences=GROUP,
                             pad_token_id=tokenizer.eos_token_id)
    comps = tokenizer.batch_decode(gen[:, enc['input_ids'].shape[1]:], skip_special_tokens=True)
    rewards = [evaluate_deterministic_reward(prompt_text, c, expected) for c in comps]
    gmean = sum(rewards) / len(rewards)
    positives = [(c, r - gmean) for c, r in zip(comps, rewards) if r > gmean]
    if positives:
        loss_total = torch.tensor(0.0, device=model.device)
        for comp_text, adv in positives:
            full = prompt_text + comp_text
            ids = tokenizer(full, return_tensors='pt', truncation=True, max_length=MAX_LEN).to(model.device)
            labels = ids['input_ids'].clone()
            labels[:, :enc['input_ids'].shape[1]] = -100
            loss_total = loss_total + adv * model(**ids, labels=labels).loss
        loss_total = loss_total / len(positives)
        loss_total.backward()
    wandb.log({'grpo_episode': ep, 'reward_mean': gmean})
    done_eps = ep
    if ep % 5 == 0:
        save_ckpt(model, tokenizer)
        print(f'GRPO {ep}/{GRPO_EPISODES} — ort. odul {gmean:.2f}', flush=True)
print(f'GRPO tamamlandi: {done_eps} episode.')
sys.stdout.flush()"""


C9_FINAL = r"""# === 9. FİNAL KAYIT + ÖZET ===
final_dir = CKPT / 'qlora-final'
model.save_pretrained(final_dir)
tokenizer.save_pretrained(final_dir)
wandb.finish()

total_h = (time.time() - T0) / 3600
print('=' * 70)
print(f'OTURUM OZETI: {total_h:.2f} saat | checkpoint sayisi: {len(list(CKPT.glob("qlora-v*")))}')
for d in sorted(CKPT.glob('qlora-*')):
    sz = sum(f.stat().st_size for f in d.rglob('*') if f.is_file())
    print(f'  {d.name}: {sz/1e6:.1f} MB')
print(f'FINAL: {final_dir}')
print('Kernel TEMIZ sekilde tamamlandi (cikti guvenle kaydedilir).')
print('=' * 70)"""


nb = {
    "cells": [
        cell_md(MD_HEADER), cell_code(C1_SETUP), cell_code(C2_CONSTANTS),
        cell_code(C3_WANDB), cell_code(C4_DATA), cell_code(C5_TOKENIZER),
        cell_code(C6_MODEL), cell_code(C7_SFT), cell_code(C8_GRPO),
        cell_code(C9_FINAL),
    ],
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
        "accelerator": "GPU",
    },
    "nbformat": 4,
    "nbformat_minor": 4,
}

OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(nb, f, ensure_ascii=False, indent=1)
print(f"Notebook uretildi: {OUT} ({OUT.stat().st_size/1024:.1f} KB)")
