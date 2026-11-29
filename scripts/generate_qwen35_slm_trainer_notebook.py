"""
scripts/generate_qwen35_slm_trainer_notebook.py — Generates Kaggle Training Notebook for REINMANN Qwen 3.5 SLM

Produces ops/kaggle/train_qwen35/train_qwen35_slm_reinmann.ipynb for fine-tuning
Qwen 2.5/3.5 (1.5B/3B/7B) as the local REINMANN Linter, Formatter, and Skeptic Triage SLM.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_NB = ROOT / "ops" / "kaggle" / "train_qwen35" / "train_qwen35_slm_reinmann.ipynb"


def generate():
    cells = [
        {
            "cell_type": "markdown",
            "metadata": {},
            "source": [
                "# 🧠 REINMANN SLM Fine-Tuning: Qwen 3.5 / 2.5 (QLoRA 4-bit)\n",
                "\n",
                "Bu notebook, REINMANN otonom matematiksel ajan sistemi için **yerel yardımcı SLM (Küçük Dil Modeli)** eğitir:\n",
                "- **Rol 1 (R:FORMATTER / Pass 2):** Ham matematiksel sezgiyi katı REINMANN gramerine (`[CLAIM_ID]`, `[STATEMENT]`, `[ARGUMENT]`, `[CONCLUSION]`) dönüştürür; format ret oranını %0'a indirir.\n",
                "- **Rol 2 (Skeptic Adversary Triage):** İşaret hataları, Euler çarpımı kusurları, örtük RH varsayımları ve geçersiz PDE eşleşmelerini milisaniyeler içinde yerel olarak eler.\n",
                "- **Donanım:** Dual Tesla T4 (2x16GB VRAM) veya tek GPU üzerinde 4-bit QLoRA.\n"
            ]
        },
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": [
                "# === 1. DONANIM & KÜTÜPHANE KURULUMU ===\n",
                "import os, sys, time, json, torch\n",
                "print('=' * 80)\n",
                "print('🚀 REINMANN SLM FINE-TUNING (Qwen QLoRA 4-bit)')\n",
                "print('=' * 80)\n",
                "sys.stdout.flush()\n",
                "\n",
                "os.system('nvidia-smi')\n",
                "print(f'PyTorch: {torch.__version__}, CUDA: {torch.cuda.is_available()}, GPU Sayısı: {torch.cuda.device_count()}')\n",
                "\n",
                "print('\\nGerekli kütüphaneler kuruluyor...')\n",
                "os.system('pip install -q -U peft bitsandbytes accelerate trl datasets transformers')\n",
                "print('Ortam hazır!')\n",
                "sys.stdout.flush()\n"
            ]
        },
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": [
                "# === 2. VERİ SETİNİN YÜKLENMESİ (reinmann_slm_qwen35_phase3.jsonl) ===\n",
                "from pathlib import Path\n",
                "from datasets import Dataset\n",
                "\n",
                "target_file = None\n",
                "for p in Path('/kaggle/input').rglob('*.jsonl'):\n",
                "    if 'reinmann_slm' in p.name.lower() or 'qwen35' in p.name.lower():\n",
                "        target_file = p\n",
                "        break\n",
                "\n",
                "if not target_file:\n",
                "    for p in Path('/kaggle/input').rglob('*.jsonl'):\n",
                "        target_file = p\n",
                "        break\n",
                "\n",
                "if not target_file:\n",
                "    raise FileNotFoundError('REINMANN eğitim veri seti bulunamadı! Lütfen reinmann_slm_qwen35_phase3.jsonl veri kümesini Kaggle Dataset olarak ekleyin.')\n",
                "\n",
                "print(f'Eğitim Veri Seti: {target_file} ({target_file.stat().st_size / 1024:.1f} KB)')\n",
                "\n",
                "raw_samples = []\n",
                "with open(target_file, 'r', encoding='utf-8') as f:\n",
                "    for line in f:\n",
                "        line = line.strip()\n",
                "        if line:\n",
                "            raw_samples.append(json.loads(line))\n",
                "\n",
                "print(f'Toplam Yüklenen Örnek Sayısı: {len(raw_samples)}')\n",
                "train_dataset = Dataset.from_list(raw_samples)\n",
                "print('\\nÖrnek 0 İstemi: ', raw_samples[0]['messages'][1]['content'][:120])\n",
                "print('Örnek 0 Çıktısı: ', raw_samples[0]['messages'][2]['content'][:120])\n",
                "sys.stdout.flush()\n"
            ]
        },
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": [
                "# === 3. MODEL YÜKLEME & QLoRA 4-BIT KONFİGÜRASYONU ===\n",
                "from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig\n",
                "from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training\n",
                "\n",
                "CANDIDATES = [\n",
                "    'Qwen/Qwen2.5-3B-Instruct',\n",
                "    'Qwen/Qwen2.5-Math-1.5B-Instruct',\n",
                "    'Qwen/Qwen2.5-7B-Instruct'\n",
                "]\n",
                "\n",
                "bnb_config = BitsAndBytesConfig(\n",
                "    load_in_4bit=True,\n",
                "    bnb_4bit_quant_type='nf4',\n",
                "    bnb_4bit_compute_dtype=torch.float16,\n",
                "    bnb_4bit_use_double_quant=True\n",
                ")\n",
                "\n",
                "base_model = None\n",
                "tokenizer = None\n",
                "selected_id = None\n",
                "\n",
                "for mid in CANDIDATES:\n",
                "    try:\n",
                "        print(f'Model deneniyor: {mid}...')\n",
                "        tokenizer = AutoTokenizer.from_pretrained(mid, trust_remote_code=True)\n",
                "        if tokenizer.pad_token is None:\n",
                "            tokenizer.pad_token = tokenizer.eos_token\n",
                "        base_model = AutoModelForCausalLM.from_pretrained(\n",
                "            mid,\n",
                "            quantization_config=bnb_config,\n",
                "            device_map='auto',\n",
                "            torch_dtype=torch.float16,\n",
                "            trust_remote_code=True\n",
                "        )\n",
                "        selected_id = mid\n",
                "        print(f'✅ Başarıyla yüklendi: {selected_id}')\n",
                "        break\n",
                "    except Exception as e:\n",
                "        print(f'⚠️ {mid} yüklenemedi: {e}')\n",
                "\n",
                "if base_model is None:\n",
                "    raise RuntimeError('Hiçbir aday model yüklenemedi!')\n",
                "\n",
                "base_model = prepare_model_for_kbit_training(base_model)\n",
                "base_model.gradient_checkpointing_enable()\n",
                "\n",
                "lora_config = LoraConfig(\n",
                "    r=16,\n",
                "    lora_alpha=32,\n",
                "    target_modules=['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj'],\n",
                "    lora_dropout=0.05,\n",
                "    bias='none',\n",
                "    task_type='CAUSAL_LM'\n",
                ")\n",
                "\n",
                "model = get_peft_model(base_model, lora_config)\n",
                "model.print_trainable_parameters()\n",
                "sys.stdout.flush()\n"
            ]
        },
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": [
                "# === 4. EĞİTİM (SFT TRAINER) ===\n",
                "import gc\n",
                "from transformers import Trainer, TrainingArguments, DataCollatorForLanguageModeling\n",
                "\n",
                "def format_chat(sample):\n",
                "    text = tokenizer.apply_chat_template(sample['messages'], tokenize=False, add_generation_prompt=False)\n",
                "    return {'text': text}\n",
                "\n",
                "train_dataset = train_dataset.map(format_chat)\n",
                "MAX_SEQ_LENGTH = 1024\n",
                "\n",
                "def tokenize_func(batch):\n",
                "    return tokenizer(batch['text'], truncation=True, max_length=MAX_SEQ_LENGTH, padding=False)\n",
                "\n",
                "tokenized = train_dataset.map(tokenize_func, batched=True, remove_columns=train_dataset.column_names)\n",
                "data_collator = DataCollatorForLanguageModeling(tokenizer=tokenizer, mlm=False)\n",
                "\n",
                "gc.collect()\n",
                "torch.cuda.empty_cache()\n",
                "\n",
                "OUTPUT_DIR = '/kaggle/working/reinmann_slm_checkpoints'\n",
                "training_args = TrainingArguments(\n",
                "    output_dir=OUTPUT_DIR,\n",
                "    per_device_train_batch_size=2,\n",
                "    gradient_accumulation_steps=8,\n",
                "    learning_rate=2e-4,\n",
                "    num_train_epochs=3,\n",
                "    logging_steps=5,\n",
                "    fp16=True,\n",
                "    gradient_checkpointing=True,\n",
                "    optim='paged_adamw_8bit',\n",
                "    save_strategy='no',\n",
                "    report_to='none'\n",
                ")\n",
                "\n",
                "trainer = Trainer(\n",
                "    model=model,\n",
                "    args=training_args,\n",
                "    train_dataset=tokenized,\n",
                "    data_collator=data_collator\n",
                ")\n",
                "\n",
                "print('🚀 REINMANN SLM Eğitimi Başlıyor...')\n",
                "start_time = time.time()\n",
                "trainer.train()\n",
                "elapsed = time.time() - start_time\n",
                "print(f'✅ Eğitim Tamamlandı! Süre: {elapsed/60:.2f} dakika')\n",
                "\n",
                "SAVE_DIR = '/kaggle/working/reinmann_qwen35_slm_final'\n",
                "model.save_pretrained(SAVE_DIR)\n",
                "tokenizer.save_pretrained(SAVE_DIR)\n",
                "print(f'✅ LoRA Ağırlıkları Kaydedildi: {SAVE_DIR}')\n",
                "sys.stdout.flush()\n"
            ]
        },
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": [
                "# === 5. DOĞRULAMA: REINMANN ŞEMASI VE SKEPTIC ADVERSARY TESTİ ===\n",
                "model.eval()\n",
                "test_query = 'Verify whether P_t(x) = x^2 - (t - a)/2 satisfies the Rodgers-Tao Unit PDE.'\n",
                "messages = [\n",
                "    {'role': 'system', 'content': 'You are a specialized mathematical formatting agent for the REINMANN proof system.'},\n",
                "    {'role': 'user', 'content': test_query}\n",
                "]\n",
                "prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)\n",
                "inputs = tokenizer(prompt, return_tensors='pt').to('cuda')\n",
                "\n",
                "with torch.no_grad():\n",
                "    outputs = model.generate(**inputs, max_new_tokens=256, temperature=0.1)\n",
                "\n",
                "response = tokenizer.decode(outputs[0][inputs.input_ids.shape[1]:], skip_special_tokens=True)\n",
                "print('=' * 80)\n",
                "print('MODELİN TEST ÇIKTISI:')\n",
                "print('=' * 80)\n",
                "print(response)\n"
            ]
        }
    ]

    notebook_data = {
        "cells": cells,
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3"
            },
            "language_info": {
                "name": "python",
                "version": "3.10.12"
            }
        },
        "nbformat": 4,
        "nbformat_minor": 2
    }

    OUTPUT_NB.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_NB.write_text(json.dumps(notebook_data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Generated Qwen SLM trainer notebook at: {OUTPUT_NB}")


if __name__ == "__main__":
    generate()
