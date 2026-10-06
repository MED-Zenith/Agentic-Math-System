# 50 — Flywheel: Veri Kurasyonu ve Terfi Kapısı

Bu dosya, kurgunun en yüksek getirili fikri ile en tehlikeli boşluğunu birlikte ele alır.
Teknik olarak en zor kısımdır; ölçülebilir olduğu için ilk sırada ele alınmalıdır.

## 1. Kurgunun vaadi ve riski

Vaat: başarılı ve başarısız tüm süreçler sentetik bir eğitim fabrikasına dönüşür,
`V_{t+1} = DPO/KTO/SFT( V_t )`, terfi kapısından geçerse üretime alınır.

Risk: bu fabrika, büyük olasılıkla **kendi gürültüsünü damıtır.** İstatistiksel
gerçekler: (a) başarısız ispatlar, düzeltilmiş halleriyle birlikte mevcut değildir;
(b) aynı model ailesinin başarısız çıktısı üzerinde tercih optimizasyonu, tekrar,
ihtiyatlılık ve ret davranışı üretir; (c) modeller aynı literatürü okuduğu için
"başarısız" etiketi çoğu zaman gerçek hatadan değil, sistemik bir eğilimden gelir.

## 2. Veri birimi

```
  Trace = (problem, context, generated_step, defect, repair, verification_of_repair)
```

Bir trace'in eğitime girebilmesi için kabul kuralları:

| Kural | İçerik |
| --- | --- |
| **R1** | `repair` tarafının durumu `S:KERNEL_CHECKED` veya insan onaylı olmalı. Değilse çift **DPO'ya girmez**; en iyi ihtimalle etiketsiz SFT'ye girer, ayrı etiketle. |
| **R2** | `defect` **makine tarafından** tespit edilmiş olmalı (elaboratör, tip denetimi, kabul koşulu denetimi). Kendi kendine bildirilen hata, tercih çifti için gürültüdür. |
| **R3** | %10 kilitli **replay-eval** kümesi: asla eğitime girmez, terfi kararında kullanılır. |
| **R4** | Kirlilik (contamination) kontrolü: benchmark öğeleri ve yakın kopyaları (normalize metin + n-gram/MinHash eşik) eğitim kümesinden çıkarılır. |
| **R5** | Negatif izler **silinmez**; rollere ayrılır: `E:KernelCheckFailed`, `E:CounterexampleCertified`, `E:DefectReported`, `E:CircularReasoningDetected`, `E:DeadlockDetected`. |
| **R6** | Her trace `provenance` taşır; üreten model, prompt sürümü, seed kayıtlıdır. Yoksa eğitim verisi kullanılamaz (`INV-13`). |

**"Düzeltilmiş ispat" nereden gelir?** Kurgunun büyük kısmı burada boştu. Gerçek cevap:
büyük çoğunlukla Matematikçi'den gelir, ama güvenilir olanı R:PROOF_ENGINEER'ın
onayladığıdır. Flywheel'in asıl yakıtı başarısız ispatlar değil,
**`E:PartialResultPublished` paketleri + makine tespitli kusurlar + onaylı onarımlardır.**
Bu, kurgunun §6'sındaki "başarısız ispatlar" vurgusunun düzeltmesidir.

## 3. Terfi kapısı (yeniden tasarlandı) (`GAP-15`)

```
  Aday model V_{t+1}  ──►  KAPILAR
                             ├─ (1) Regresyon: daha önce kazanılmış çekirdek onaylı
                             │       paketleri kaybetmemiş mi?          → zorunlu
                             ├─ (2) Kilitli replay-eval %10'da kazanım   → zorunlu
                             ├─ (3) Davranışsal: kernel-checksiz
                             │       "ispatlandı" iddiası oranı == 0    → zorunlu
                             ├─ (4) Çökme monitörleri eşik altında      → zorunlu
                             ├─ (5) Kendi kütüphanesinde üretim (held-out teoremlerde
                             │       K:kernel_check_rate artışı)         → zorunlu
                             └─ (6) GSM8k / olimpiyat / Minerva
                                     → YALNIZCA regresyon, terfi kriteri DEĞİL
```

GSM8k'nın terfi listesinde olması, kurgunun ölçüm mantığını zayıf gösterdiği için
`spec/metrics.json → anti_vanity` ile açıkça yasaklandı: *ucuz ölçütler tek başına
raporlanmaz, her zaman `K:false_verified_rate` ve `K:refutation_precision` ile birlikte
verilir.*

Kapıdan geçilirse: model üretime alınır, **graph korunur** (`INV-20`), yeni model
önceki modelin ürettiği tüm grafiği, açık lemmaları ve hataları devralır.

## 4. Çökme (collapse) monitörleri

Model çökmesi sessizdir. İzlenmesi gereken sinyaller:

| Sinyal | Neden | Eşik önerisi |
| --- | --- | --- |
| Tekrar oranı (n-gram) | ezberleme | önceki sürümün %1.5 katı |
| İhtiyatlılık oranı ("muhtemelen", "görünüyor", "belki") | belirsizliğe kaçış | +%10 |
| Ret oranı (görev başlamadan "yapamam") | aşırı temkinli | +%5 |
| Çıktı uzunluğu dağılımı | şişme/kısılma | ±%20 sapma |
| Kanıt yapısı çeşitliliği (AST/lemma-fingerprint) | çeşitlilik kaybı | -%15 |
| Referans dağılıma uzaklık | kalite düşüşü | izlenir |

Bunlardan biri eşiği aşarsa terfi durur, veri kümesi ve hiperparametreler yenilenir.
Kurgunun §6'sı "kaldı → yenilenir" diyordu; bu korunur, **ölçütler sayısallaştırıldı.**

## 5. Ne zaman eğitim yapılmaz

En sık yapılan hata, henüz veri üretmeyen bir sistemde flywheel'i başlatmaya çalışmaktır.
Önerilen sıra:

```
  (1) Graph biriktir   ← en yüksek beklenen değer (bileşik varlık)
  (2) Kütüphane kur    ← yeniden kullanım değeri
  (3) Sadece eğitim modeli iyileştir  ← ancak (1) ve (2) doyduğunda
```

Gerekçe: eğitim, üretim kapasitesini artırır; graph ise *bilgi* üretir. Eğitim modeli
iyileştirmesi ancak üretim kapasitesi darboğaz olduğunda darboğazı çözer. Oysa darboğaz
büyük olasılıkla üretim değil, **doğrulama**dır. Doğrulama kapasitesi darboğazsa eğitim
onu çözemez.

Bu sıralamayı bilinçli olarak kırarsanız (grafik zayıfken model eğitirseniz), sistem
kendi hatalarını öğrenir ve hata oranını artırır — bu, "iyi düşünüp tersini yapmak"tir.

## 6. R:LIBRARY_CURATOR'ın flywheel'daki rolü

Kurator yalnızca kütüphane kurmaz; **eğitim verisinin de tek onaylayıcısıdır.**
`INV-21`'i uygulayan tek varlıktır: "seçilen" tarafı doğrulanmamış bir tercih çiftini
`E:TrainingExamplePromoted` ile işaretleme yetkisi yoktur. Bu, gürültü damıtmanın
tek kapısıdır.
