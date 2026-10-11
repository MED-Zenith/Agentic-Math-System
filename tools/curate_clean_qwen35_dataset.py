"""
tools/curate_clean_qwen35_dataset.py — Qwen 3.5 9B için Kesilmemiş, Tertemiz Akıl Yürütme Veri Seti Küratörü

GLM audit F6.2: Betik main-guard'sız ve yedeksiz YIKICI yazıyordu —
  * ops/kaggle/master_dataset/reinmann_eye_sharp_master.jsonl ve
    'reinmann_master_r2_r3.jsonl' (BAŞKA bir veri setinin adı!) w-moduyla
    eziliyordu; kaynak eksikse sessizce atlayıp hedefleri boşaltabiliyordu.
Artık: DRY-RUN varsayılan (yazmak için --yes), her hedef için zaman damgalı
  .bak yedeği, eksik kaynak UYARISI, 0 örnek → yazma REDDİ (fail-closed).
"""
import argparse
import json
import os
import re
import sys
import time as _time
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent.parent

def clean_answer(text: str) -> str:
    # 1. Sahte/şablon başlıkları temizle
    text = re.sub(r'\[STATUS:.*?\]\s*', '', text)
    text = re.sub(r'\[ASSUMPTIONS:.*?\]\s*', '', text)
    text = re.sub(r'\[NORMALIZATION:.*?\]\s*', '', text)
    text = re.sub(r'\[VERIFICATION:.*?\]\s*', '', text)
    
    # 2. Fazla boşlukları toparla
    text = text.strip()
    
    # 3. Eğer <think> açılmış ama </think> ile kapanmamışsa, \boxed{ öncesinde kapat
    if '<think>' in text and '</think>' not in text:
        boxed_idx = text.rfind(r'\boxed{')
        if boxed_idx != -1:
            text = text[:boxed_idx].strip() + '\n</think>\n\n' + text[boxed_idx:]
        else:
            text = text + '\n</think>'
            
    return text

sources = [
    ROOT / "data" / "qwen_max_1000_reasoning.jsonl",
    ROOT / "data" / "olympiad_multipath_reasoning_clean.jsonl",
    ROOT / "data" / "mathmax_reasoning_train.jsonl",
    ROOT / "data" / "reinmann_eye_sharp_master.jsonl"
]

seen_questions = set()
curated_samples = []

# GLM audit F6.2: onay kapısı — varsayılan DRY-RUN; gerçek yazma yalnız --yes ile.
_ap = argparse.ArgumentParser(
    description="Qwen 3.5 temiz veri seti küratörü (dry-run varsayılan)")
_ap.add_argument("--yes", action="store_true",
                 help="hedef dosyalara GERÇEKTEN yaz (önce .bak yedeği alınır)")
_ARGS = _ap.parse_args()

print("=" * 75)
print("🧹 VERİ SETİ KÜRASYONU VE TEMİZLİĞİ BAŞLIYOR..."
      + ("" if _ARGS.yes else "  [DRY-RUN: --yes verilmedikçe yazılmaz]"))
print("=" * 75)

total_scanned = 0
_missing_sources: list[str] = []
_any_source = False
for src in sources:
    if not src.exists():
        _missing_sources.append(str(src.relative_to(ROOT)))
        continue
    _any_source = True
    with open(src, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            total_scanned += 1
            try:
                item = json.loads(line)
            except Exception:
                continue
            
            msgs = item.get("messages", [])
            if len(msgs) < 3:
                continue
                
            user_q = msgs[1].get("content", "").strip()
            # Normalize soru ön eki (duplikasyon kontrolü)
            q_norm = re.sub(r'\s+', ' ', user_q.lower())[:120]
            if not q_norm or q_norm in seen_questions:
                continue
                
            raw_ans = msgs[2].get("content", "").strip()
            # Kesin şart: \boxed{} içermeli
            if r'\boxed{' not in raw_ans:
                continue
                
            clean_ans = clean_answer(raw_ans)
            
            # Uzunluk filtresi: 1024 token sınırına tam sığmalı (~4200 karakter)
            # Böylece eğitim sırasında hiçbir örneğin cevabı kesilmeyecek!
            total_chars = len(user_q) + len(clean_ans)
            if total_chars > 4200:
                continue
            if len(clean_ans) < 100:
                continue
                
            seen_questions.add(q_norm)
            curated_samples.append({
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a rigorous mathematical reasoner. Think carefully step by step through all cases, verify your calculations, and conclude with the final answer inside \\boxed{}."
                    },
                    {
                        "role": "user",
                        "content": user_q
                    },
                    {
                        "role": "assistant",
                        "content": clean_ans
                    }
                ]
            })

print(f"Toplam Taranan Örnek    : {total_scanned}")
print(f"Kriterleri Sağlayan Temiz Örnek : {len(curated_samples)}")

# Hedef dosyalara yaz
OUT_LOCAL = ROOT / "data" / "reinmann_qwen35_train_clean.jsonl"
OUT_STAGE = ROOT / "ops" / "kaggle" / "master_dataset" / "reinmann_eye_sharp_master.jsonl"
OUT_STAGE_BACKUP = ROOT / "ops" / "kaggle" / "master_dataset" / "reinmann_master_r2_r3.jsonl"

OUT_STAGE.parent.mkdir(parents=True, exist_ok=True)

# GLM audit F6.2/H3: uyarı — OUT_STAGE_BACKUP dosya ADI başka bir veri setine
# aittir (reinmann_master_r2_r3); bu betik onun içeriğini qwen35 verisiyle
# DEĞİŞTİRİR. Davranış bilinçli olarak korundu (aşağı akış beklentisi), ama
# artık yedekleniyor ve onay gerektiriyor.
print(f"Hedefler ({len(curated_samples)} örnek yazılacak):")
for t in (OUT_LOCAL, OUT_STAGE, OUT_STAGE_BACKUP):
    mevcut = t.stat().st_size if t.exists() else -1
    print(f"  - {t.relative_to(ROOT)} (mevcut boyut: {mevcut} bayt)")

if _missing_sources:
    print(f"UYARI: {len(_missing_sources)} kaynak dosya EKSİK (eski sürüm sessizce atlıyordu):")
    for m in _missing_sources:
        print(f"  - {m}")
if not _any_source:
    raise SystemExit("HATA: HİÇBİR kaynak dosya yok — hedefleri boş dosyalarla ezme riski nedeniyle DURDURULDU.")
if not curated_samples:
    raise SystemExit("HATA: 0 örnek kürasyonu geçti — hedef dosyaları boşaltmak REDDEDİLDİ (fail-closed).")
if not _ARGS.yes:
    print("\nDRY RUN: --yes verilmediği için HİÇBİR dosyaya yazılmadı.")
    print("Onaylamak ve yazmak için: python tools/curate_clean_qwen35_dataset.py --yes")
    sys.exit(0)

import shutil
_stamp = _time.strftime("%Y%m%d-%H%M%S")
for target in (OUT_LOCAL, OUT_STAGE, OUT_STAGE_BACKUP):
    if target.exists():
        bak = target.with_name(target.name + f".bak-{_stamp}.jsonl")
        shutil.copy2(target, bak)
        print(f"  YEDEK ALINDI: {bak.relative_to(ROOT)}")
    with open(target, "w", encoding="utf-8") as f:
        for s in curated_samples:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")

print(f"✅ Yerel Temiz Veri Seti Kaydedildi: {OUT_LOCAL}")
print(f"✅ Kaggle Sahneleme Veri Seti Güncellendi: {OUT_STAGE}")
print("=" * 75)
