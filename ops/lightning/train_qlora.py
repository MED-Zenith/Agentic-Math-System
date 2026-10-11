"""
train_qlora.py — REINMANN-MATHΩ-27B-ULTRA: Qwen3.8-27B QLoRA (4-bit NF4 + BF16 LoRA) SFT & GRPO
Lightning.ai A100/H100 için (ADIM 4 — eski Kaggle QLoRA notebook'unun Lightning uyarlaması).

Konfigürasyon (kullanıcı talimatı):
  Model      : Qwen/Qwen3.8-27B  (27B, Apache 2.0, safetensors)
  Quantization: 4-bit NF4 (bitsandbytes, double-quant) + BF16 compute
               NOT: 'Q4_K_M' bir GGUF ÇIKARIM formatıdır; EĞİTİM zamanındaki
               karşılığı bnb 4-bit NF4'tür (QLoRA standardı).
  LoRA       : r=64, alpha=128, dropout=0.05, tüm projeksiyonlar
  Veri       : real_math_master_dataset_v5_gold.jsonl (DEKONTAMINE, 6.282 satır)
  Watchdog   : REINMANN_MAX_HOURS (varsayılan 14) — dolunca temiz duruş + son checkpoint
  Checkpoint : her 30 dk (zaman bazlı callback) -> checkpoints/qlora-vXXX

Çalıştırma (Studio içinde):
  python train_qlora.py
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

import torch

T0 = time.time()
MAX_HOURS = float(os.environ.get("REINMANN_MAX_HOURS", "14"))
DATA_PATH = os.environ.get("REINMANN_DATA", "data/real_math_master_dataset_v5_gold.jsonl")
BASE_MODEL = os.environ.get("REINMANN_BASE_MODEL", "Qwen/Qwen3.8-27B")
CKPT_DIR = Path("checkpoints")
LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True, parents=True)
CKPT_DIR.mkdir(exist_ok=True, parents=True)


def log(msg: str) -> None:
    stamp = time.strftime("%H:%M:%S")
    print(f"[{stamp}] {msg}", flush=True)


def budget_left() -> float:
    return MAX_HOURS * 3600 - (time.time() - T0)


# ============================================================================
# 1. WANDB — anahtar yoksa offline (önceki kodla aynı davranış)
# ============================================================================
import wandb

try:
    wandb.init(
        project="reinmann-math-omega-27b-ultra",
        name=f"lightning_qlora_{time.strftime('%Y%m%d_%H%M')}",
        config={
            "architecture": "QLoRA 4-bit NF4 + BF16 LoRA",
            "base_model": BASE_MODEL,
            "lora_r": 64,
            "lora_alpha": 128,
            "dataset": "v5_gold_decontaminated_6282",
        },
    )
    log("WandB baglandi.")
except Exception as exc:  # noqa: BLE001
    log(f"WandB anahtari yok — offline mod: {exc}")
    wandb.init(project="reinmann-math-omega-27b-ultra", mode="offline")

# ============================================================================
# 2. VERİ — dekontamine v5-Gold (6.282 satır)
# ============================================================================
dataset_items: list[dict] = []
with open(DATA_PATH, "r", encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if line:
            dataset_items.append(json.loads(line))
log(f"Veri seti yuklendi: {len(dataset_items):,} ornek ({DATA_PATH})")

# ============================================================================
# 3. TOKENIZER + REINMANN ÖZEL TOKENLARI (önceki kodla aynı)
# ============================================================================
from transformers import AutoTokenizer

log(f"Tokenizer yukleniyor: {BASE_MODEL}")
tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, trust_remote_code=True)
tokenizer.pad_token = tokenizer.eos_token

REINMANN_SPECIAL_TOKENS = [
    "<scratchpad>", "</scratchpad>",
    "<claim>", "</claim>",
    "<tool_request>", "</tool_request>",
    "<self_check>", "</self_check>",
    "<nc_violation>", "</nc_violation>",
    "<verified>", "<rejected>",
]
num_added = tokenizer.add_special_tokens({"additional_special_tokens": REINMANN_SPECIAL_TOKENS})
log(f"Eklenen ozel ajan tokeni: {num_added} adet.")

# ============================================================================
# 4. QLORA — 4-bit NF4 base + BF16 LoRA (önceki kodla aynı, model 27B)
# ============================================================================
from transformers import AutoModelForCausalLM, BitsAndBytesConfig
from peft import (LoraConfig, PeftModel, get_peft_model,
                  prepare_model_for_kbit_training)

bnb_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16,
    bnb_4bit_use_double_quant=True,
)

log("Model 4-bit NF4 QLoRA formatinda yukleniyor (27B)...")
model = None
try:
    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL, quantization_config=bnb_config,
        device_map="auto", trust_remote_code=True,
    )
except Exception as exc:  # noqa: BLE001
    log(f"AutoModelForCausalLM basarisiz ({type(exc).__name__}) — multimodal yolu deneniyor...")
    from transformers import AutoModelForImageTextToText
    model = AutoModelForImageTextToText.from_pretrained(
        BASE_MODEL, quantization_config=bnb_config,
        device_map="auto", trust_remote_code=True,
    )
assert model is not None

model = prepare_model_for_kbit_training(model)
model.resize_token_embeddings(len(tokenizer))

lora_config = LoraConfig(
    r=64,
    lora_alpha=128,
    lora_dropout=0.05,
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    bias="none",
    task_type="CAUSAL_LM",
)

# Checkpoint'ten devam (varsa LoRA adaptörünü geri yükle)
def latest_checkpoint() -> Path | None:
    cks = sorted(CKPT_DIR.glob("qlora-v*"), key=lambda p: p.name)
    return cks[-1] if cks else None

prev = latest_checkpoint()
if prev:
    log(f"Checkpoint'ten devam ediliyor: {prev}")
    model = PeftModel.from_pretrained(model, str(prev), is_trainable=True)
else:
    model = get_peft_model(model, lora_config)
model.print_trainable_parameters()
log(f"Tahsis edilen GPU bellegi: {torch.cuda.memory_allocated() / (1024**3):.2f} GB")

# ============================================================================
# 5. DETERMINISTIK GRPO ÖDÜL MOTORU (önceki kodla birebir)
# ============================================================================
def evaluate_deterministic_reward(prompt: str, completion: str, expected_answer: str = "") -> float:
    reward = 0.0
    low = completion.lower()

    # 1. Negatif cezalar (kesin kural)
    if "sorry" in low or "sorryax" in low:
        reward -= 2.0
    if "assuming rh" in low or "assume the riemann hypothesis" in low:
        reward -= 2.0
    if "nc_violation: true" in low or "nc-11 violation" in low:
        reward -= 2.0

    # 2. Yol keşfi ödülü
    path_count = completion.count("PATH ") + completion.count("Path ")
    if path_count >= 5:
        reward += 1.0

    # 3. Self-critique ödülü
    if "<self_check>" in completion and "</self_check>" in completion:
        reward += 0.5

    # 4. Doğru cevap ödülü
    if expected_answer and expected_answer.strip() in completion:
        reward += 3.0

    return reward

log("Deterministik GRPO odul motoru hazir.")

# ============================================================================
# 6. PROMPT FORMATLAMA (önceki kodla aynı şemalar: messages / input / question)
# ============================================================================
MAX_LEN = int(os.environ.get("REINMANN_MAX_LEN", "4096"))

def format_prompts(items: list[dict]) -> list[str]:
    texts: list[str] = []
    for item in items:
        if "messages" in item:
            p = "".join(m["content"] for m in item["messages"] if m["role"] == "user")
            r = "".join(m["content"] for m in item["messages"] if m["role"] == "assistant")
            texts.append(f"<user>\n{p}\n<assistant>\n{r}")
        elif "input" in item:
            texts.append(f"<user>\n{item['input']}\n<assistant>\n{item.get('output', '')}")
        elif "question" in item:
            texts.append(f"<user>\n{item['question']}\n<assistant>\n{item.get('answer', '')}")
    return [t for t in texts if t.strip()]


# ============================================================================
# 7. PHASE A — SFT (Trainer, 30 dakikalık zaman bazlı checkpoint callback'i)
# ============================================================================
from torch.utils.data import Dataset as TorchDataset
from transformers import (DataCollatorForLanguageModeling, Trainer,
                          TrainingArguments)


class JsonlSftDataset(TorchDataset):
    def __init__(self, texts: list[str]) -> None:
        self.texts = texts

    def __len__(self) -> int:
        return len(self.texts)

    def __getitem__(self, idx: int):
        enc = tokenizer(
            self.texts[idx], truncation=True, max_length=MAX_LEN,
            return_tensors="pt",
        )
        input_ids = enc["input_ids"][0]
        return {"input_ids": input_ids, "labels": input_ids.clone()}


class TimedCheckpointCallback:
    """30 dakikada bir LoRA adaptörü kaydeder (önceki disiplin)."""

    def __init__(self, interval_s: int = 1800) -> None:
        self.interval = interval_s
        self.last = time.time()
        self.counter = len(list(CKPT_DIR.glob("qlora-v*")))

    def on_step_end(self) -> None:
        now = time.time()
        if now - self.last >= self.interval or budget_left() <= 0:
            self.counter += 1
            out = CKPT_DIR / f"qlora-v{self.counter:04d}"
            model.save_pretrained(out)
            tokenizer.save_pretrained(out)
            log(f"CHECKPOINT KAYDEDILDI: {out.name}")
            wandb.log({"checkpoint": self.counter})
            self.last = now


SFT_EPOCHS = float(os.environ.get("REINMANN_SFT_EPOCHS", "1"))
BATCH = int(os.environ.get("REINMANN_BATCH", "2"))
GRAD_ACC = int(os.environ.get("REINMANN_GRAD_ACC", "8"))

texts = format_prompts(dataset_items)
log(f"SFT ornegi hazirlandi: {len(texts):,} metin")

sft_args = TrainingArguments(
    output_dir=str(CKPT_DIR / "sft_trainer"),
    num_train_epochs=SFT_EPOCHS,
    per_device_train_batch_size=BATCH,
    gradient_accumulation_steps=GRAD_ACC,
    learning_rate=2e-4,
    bf16=torch.cuda.is_bf16_supported(),
    logging_steps=20,
    save_strategy="no",          # zaman bazlı callback kullanıyoruz
    report_to="none",
    optim="paged_adamw_8bit",
    warmup_ratio=0.03,
    lr_scheduler_type="cosine",
)

trainer = Trainer(
    model=model,
    args=sft_args,
    train_dataset=JsonlSftDataset(texts),
    data_collator=DataCollatorForLanguageModeling(tokenizer, mlm=False),
)

ckpt_cb = TimedCheckpointCallback()
original_step = trainer.training_step

def training_step_with_checkpoint(*args, **kwargs):
    out = original_step(*args, **kwargs)
    ckpt_cb.on_step_end()
    return out

trainer.training_step = training_step_with_checkpoint  # type: ignore[method-assign]

log("PHASE A (SFT) basliyor...")
trainer.train()
ckpt_cb.on_step_end()
log("PHASE A (SFT) tamamlandi.")

# ============================================================================
# 8. PHASE B — GRPO EPISODE'LARI (deterministik ödül, group-relative advantage)
# ============================================================================
GRPO_EPISODES = int(os.environ.get("REINMANN_GRPO_EPISODES", "40"))
GROUP = 4  # grup içi örneklem sayısı (GRPO grup boyu)

log(f"PHASE B (GRPO) basliyor: {GRPO_EPISODES} episode, grup boyu {GROUP}...")
model.train()

episode_rng = torch.Generator(device="cpu").manual_seed(41)
for ep in range(1, GRPO_EPISODES + 1):
    if budget_left() <= 0:
        log("Butce watchdog: GRPO durduruluyor.")
        break

    sample = dataset_items[int(torch.randint(len(dataset_items), (1,), generator=episode_rng))]
    prompt_texts = format_prompts([sample])
    if not prompt_texts:
        continue
    prompt_text = prompt_texts[0].split("<assistant>\n")[0] + "<assistant>\n"

    expected = str(sample.get("answer", sample.get("output", "")))
    enc = tokenizer(prompt_text, return_tensors="pt", truncation=True, max_length=MAX_LEN).to(model.device)

    # GRPO: aynı prompt için GROUP tamamlama üret
    with torch.no_grad():
        gen = model.generate(
            **enc,
            max_new_tokens=512,
            do_sample=True,
            temperature=0.7,
            top_p=0.95,
            num_return_sequences=GROUP,
            pad_token_id=tokenizer.eos_token_id,
        )
    comps = tokenizer.batch_decode(gen[:, enc["input_ids"].shape[1]:], skip_special_tokens=True)

    rewards = [evaluate_deterministic_reward(prompt_text, c, expected) for c in comps]
    group_mean = sum(rewards) / len(rewards)
    advantages = [r - group_mean for r in rewards]

    # Sadece grup ortalamasının ÜSTÜNDEKI tamamlamalar üstünden policy-gradient adımı
    positives = [(c, a) for c, a in zip(comps, advantages) if a > 0]
    if not positives:
        continue

    loss_total = torch.tensor(0.0, device=model.device)
    for comp_text, adv in positives:
        full = prompt_text + comp_text
        ids = tokenizer(full, return_tensors="pt", truncation=True, max_length=MAX_LEN).to(model.device)
        labels = ids["input_ids"].clone()
        labels[:, : enc["input_ids"].shape[1]] = -100  # promptu maskele
        out = model(**ids, labels=labels)
        loss_total = loss_total + adv * out.loss
    loss_total = loss_total / len(positives)
    loss_total.backward()

    wandb.log({"grpo_episode": ep, "reward_mean": group_mean,
               "loss": float(loss_total)})
    if ep % 5 == 0:
        ckpt_cb.on_step_end()
        log(f"GRPO episode {ep}/{GRPO_EPISODES} — ort. odul {group_mean:.2f}")

# ============================================================================
# 9. FİNAL — merged model değil (QLoRA adaptörü ayrı kaydedilir), son checkpoint
# ============================================================================
final_dir = CKPT_DIR / "qlora-final"
model.save_pretrained(final_dir)
tokenizer.save_pretrained(final_dir)
log(f"FINAL ADAPTOR KAYDEDILDI: {final_dir}")
wandb.finish()
log("EGITIM TAMAMLANDI.")
