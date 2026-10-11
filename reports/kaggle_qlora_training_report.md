# REINMANN QLoRA Eğitim Raporu — Kaggle T4x2 (v8 koşusu)

**Karar zinciri:** Kullanıcı talimatıyla yanlış konfigürasyonlu Kaggle TPU koşusu durduruldu →
doğru konfigürasyon (Qwen3.8-27B + v5-Gold) için Lightning.ai denendi → **kredi/ödeme engeli**
(L40S 403; A100/H100 hesapta yok) → kullanıcı yönlendirmesiyle **Kaggle GPU T4x2'de devam**.

---

## 1. Eski eğitim (Kaggle TPU) — neden durduruldu

- **v6 koşusu** (Qwen2.5-Math-7B slot, 1.766 satırlık `clean_dataset`, TPU v5e-8) —
  kullanıcının "doğru konfigürasyon" tanımına uymuyordu (model 27B değil, veri v5-Gold değil, platform Lightning olacaktı).
- Kaggle CLI'de `kernels stop` komutu **yok** → sıradaki koşu, **CPU no-op v7 push** ile
  geçersiz kılındı (`enable_tpu=false`); v7 `COMPLETE` oldu — **TPU kotası hiç harcanmadı**.
- Monitör işi öldürüldü; kütük: `reports/tpu_training_monitor_cancelled.log` (gitignored, yerelde).

## 2. Lightning.ai denemesi — engel (3 turda doğrulandı)

| Makine | Sonuç |
|---|---|
| L40S (48GB — 27B QLoRA için tek yaşanabilir) | **403 Forbidden** (kredi/ödeme yetersiz) |
| A100-40GB / H100 | `NotSupportedError` — hesabın bulutunda (lightning-public-prod) sunulmuyor |

- Kimlik çözüldü: kullanıcı **muhafiz783**, teamspace **general**; Studio `reinmann-qlora-27b` oluşturuldu.
- Headless auth gereksinimi: `LIGHTNING_USER_ID` + `LIGHTNING_API_KEY` (Basic token) — `.env`'e `LIGHTNING_USER_ID` eklendi.
- Tüm Lightning varlıkları hazır: `ops/lightning/{train_qlora.py, requirements.txt, monitor_lightning.py, launch_training.py}` —
  kredi eklenirse tek komutla (`launch_training.py`) kullanılabilir.
- Kaggle checkpoint veri seti de hazır: `muhafz/reinmann-qlora-checkpoints` (ready).

## 3. Yeni eğitim (Kaggle GPU T4x2) — çalışıyor

| Öğe | Değer |
|---|---|
| Kernel | `muhafz/reinmann-math-omega-27b-ultra-tpu-trainer` **v8** — [koşu sayfası](https://www.kaggle.com/code/muhafz/reinmann-math-omega-27b-ultra-tpu-trainer) |
| Model | **Qwen/Qwen3.8-27B** (HF'de doğrulandı: Apache 2.0, safetensors) |
| Quantization | **4-bit NF4** (bitsandbytes, double-quant) — "Q4_K_M" GGUF çıkarım formatının eğitim karşılığı |
| LoRA | **r=64, α=128, dropout 0.05**, tüm projeksiyonlar; **FP16** (T4 BF16 desteklemez) |
| Veri | **Dekontamine v5-Gold: 6.282 örnek** (GLM audit F1.2 — eval parmak izleri eğitimden çıkarıldı; 8.478 beklentisi dekontaminasyon öncesi sayıydı, kullanıcı onayıyla 6.282 kullanılıyor) |
| Donanım uyumu | T4x2 = 2×16GB → 27B NF4 (~14.5GB) `device_map='auto'` ile **2 GPU'ya sharding**; gradient checkpointing ZORUNLU; MAX_LEN 2048, batch 1 × grad_acc 16 |
| Güvenlik disiplini | **8.2-saat watchdog** → `control.should_training_stop` (TEMİZ duruş — Kaggle çıktısı yalnız başarılı biten koşularda kaydedilir); 30-dk'da bir checkpoint, **son 3 tutulur** (20GB çıktı limiti); yeni oturumda `latest_ckpt` ile devam |
| GRPO | Deterministik ödül motoru (sorry/örtük-RH cezaları, yol-keşfi, self-check, doğru-cevap ödülü) + grup-relative advantage; 20 episode (T4 üretim hızı için makul); bütçe korumalı |
| Durum | `KernelWorkerStatus.RUNNING` (ilk sorgu) — monitör 10 dk'da bir sorguluyor |

## 4. Monitoring

- `ops/monitor_tpu_training.py --interval 600` arka planda (10 dakikada bir durum sorgusu;
  terminal durumda kernel çıktısını/logları `reports/tpu_training_output/` altına indirir).
- Kütük: `reports/tpu_training_monitor.log` (yerelde).
- Beklenen süre (dürüst tahmin): T4x2'de 27B 4-bit SFT yavaştır — 1 epoch (≈18.3M token)
  kabaca 4-8 saat + GRPO ~1-2 saat. Watchdog 8.2 saatte temiz durur; ikinci oturum
  kernel yeniden push edilerek checkpoint'ten devam eder.

## 5. Kalan riskler (dürüst liste)

1. **OOM riski:** 27B NF4 + LoRA, T4x2'de sıkışık (16GB/GPU). MAX_LEN 2048 + batch 1 +
   gradient checkpointing ile hesaplandı; yine de ilk batch'lerde OOM çıkarsa kernel erken
   hata verir — monitör yakalar, rapor ederim (alternatif: MAX_LEN 1024 veya daha küçük model).
2. **Hız:** T4 ≈ L40S'in çeyreği; epoch süreleri uzun. Seans başına 1 epoch + kısmi GRPO gerçekçi.
3. **Veri doğrulama:** notebook satır sayısını >5000 assert'iyle doğruluyor (6.282 bekler).
4. **Çıktı boyutu:** LoRA adaptör checkpoint'leri ~0.5-1.5GB/adet; son 3 tutma rotasyonu limiti korur.

## 6. Commit dizisi (bu aşama)

- `be128a6` — dataset'e dekontamine v5-Gold eklendi (yeni sürüm, ready; 50.3MB)
- (bu commit) — T4x2 QLoRA notebook üretici + notebook + kernel-metadata GPU modu + rapor
