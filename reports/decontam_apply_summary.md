# Decontamination Apply Özeti — GLM Audit F1.2 (2026-10)

`tools/decontam_eval_sets.py --apply` çalıştırmasının kalıcı kaydı.
Silinen **her satır** `<dosya>.contam_removed.jsonl` karantina yedeğinde korunur
(veri kaybı yok; geri yükleme mümkün).

## Eval parmak izi kaynakları (eğitimden çıkarılan, korunan)
- `data/real_aime_1983_2024.jsonl` (933 AIME problemi)
- `data/real_proofnet_lean4.jsonl` (185 ProofNet problemi)
- `data/aime_2024_official_30.json`, `data/aime_2024_2025_2026_benchmark.json`
- `data/official_benchmarks/math_500_official.jsonl` (500 MATH-500 problemi)

Toplam parmak izi: 1680 normalize metin + 1118 problem_id.

## Çıkarılan kayıtlar (dosya → önceki/sonraki satır)

| Dosya | Önce | Çıkarılan | Sonra |
| --- | ---: | ---: | ---: |
| data/clean_dataset_for_kaggle.jsonl | 3962 | 2196 | 1766 |
| data/mathmax_reasoning_train.jsonl | 305 | 1 | 304 |
| data/olympiad_multipath_reasoning.jsonl | 423 | 138 | 285 |
| data/olympiad_multipath_reasoning_backup.jsonl | 226 | 1 | 225 |
| data/olympiad_multipath_reasoning_clean.jsonl | 428 | 139 | 289 |
| data/olympiad_multipath_reasoning_raw_backup.jsonl | 450 | 145 | 305 |
| data/qwen_max_1000_reasoning.jsonl | 1015 | 501 | 514 |
| data/real_math_master_dataset.jsonl | 3962 | 2196 | 1766 |
| data/real_math_master_dataset_v3.jsonl | 15366 | 2196 | 13170 |
| data/real_math_master_dataset_v4.jsonl | 15382 | 2196 | 13186 |
| data/real_math_master_dataset_v5.jsonl | 15085 | 2172 | 12913 |
| data/real_math_master_dataset_v5_gold.jsonl | 8478 | 2196 | 6282 |
| data/reinmann_eye_sharp_master.jsonl | 1401 | 438 | 963 |
| data/reinmann_master_r2_r3.jsonl | 951 | 453 | 498 |
| data/reinmann_qwen35_train_clean.jsonl | 670 | 355 | 315 |
| ops/kaggle/dataset_math_omega/clean_dataset_for_kaggle.jsonl | 3962 | 2196 | 1766 |
| ops/kaggle/dataset_math_omega/real_math_master_dataset.jsonl | 3962 | 2196 | 1766 |
| **TOPLAM** | | **19715** | |

## Bulgular (denetim genişlemesi)
- Master setlerde beklenen 1118 AIME/ProofNet satırının yanında **+1078 MATH-500
  downstream gömmesi** çıktı (toplam 2196/6 dosya).
- Sızıntı, denetimin bildirdiği 6 dosyadan **18 dosyaya** yayılmıştı (olympiad
  ailesi, qwen35_train_clean, r2_r3, eye_sharp, Kaggle dağıtım kopyaları).
- `aime_style_synthetic_15k.jsonl` literal metin sızıntısı taşımıyor (tek şablon
  türevi — ayrı bir veri-kalitesi sorunudur, bu araç kapsamı dışında bırakıldı).

## Pipeline kapısı
`tools/run_official_benchmark.py` artık koşum öncesi `contamination_gate()`
çağırır: eğitim verisi kirliyse benchmark exit 2 ile başlamaz (fail-closed).
Kontrol modu: `python tools/decontam_eval_sets.py --check` → temizlik sonrası
**exit 0** (tüm dosyalar TEMMİZ).

## Not
`reports/official_benchmark_results.json` içindeki eski skorlar kirli korpusla
üretilmiştir ve geçersizdir; yeni benchmark ancak temiz veriyle eğitilen
modelle anlamlıdır.
