# 60 — Metrikler, SLO'lar ve Kendini Denetleme

Makine-okunur karşılık: `spec/metrics.json`.

## 1. Temel ilke

```
  Kaynak ölçümleri (VRAM, GPU) ilerleme ölçümü değildir.
  İlerleme ölçümü tanımlanmazsa, sistemin bir şey yapıp yapmadığı bilinemez.
```

Orijinal kurguda 30. bölüm "canlı sistem durumu" listesi vardı: aktif worker, boşta
worker, kuyruk derinliği, GPU kullanımı. Bunların hepsi **operasyonel** metriktir;
hiçbiri araştırmanın ilerlediğini söylemez. Bunlar ayakta kalma (SLO) içindir,
ilerleme için değil.

## 2. İlerleme metrikleri

| Kimlik | Tanım | Neden önemli |
| --- | --- | --- |
| `K:kernel_check_rate` | Dönemde `S:KERNEL_CHECKED` alan yeni iddia / yayınlanan yeni iddia | V1'in **başlık metriği**. Sistemin gerçek matematiksel üretimini tek sayıda özetler. |
| `K:false_verified_rate` | Canary setindeki bilinen **yanlış** iddialara "ispatlandı" denme oranı | Güvenin tek sayısı. Hedef **0**. |
| `K:refutation_precision` | `S:REFUTED` iddiaların yeniden doğrulanma oranı | Yanlış refütasyon, doğru iddiayı öldürür. Hedef ≥ 0.98. |
| `K:certified_counterexample_rate` | Sertifika alan / iddia edilen karşı örnek | Hedef 1.0. Sertifikasız karşı örnek iddiası sayılmaz. |
| `K:novel_lemma_rate` | İnsan panelinin "yeni ve doğru" dediği lemma sayısı | En geç gelen, en değerli metrik. Otomatikleştirilemez. |
| `K:gpu_hours_per_novel` | Yeni lemma başına GPU-saat | Verimliliğin dürüst ölçüsü. |
| `K:frontier_depth` | Ana hedefe en yakın açık düğüme uzaklık | İlerleme yönü ve mesafesi. |
| `K:human_hours_per_novel` | Yeni lemma başına insan uzman saati | **İnsan maliyetini gizlemez.** Projenin en önemli maliyet kalemidir. |
| `K:attack_yield` | 100 ispat adımı başına bulunan gerçek kusur (makine/dilsel ayrı raporlanır). | Hedef değil, ölçüm. Yüksek çıkması hedefin çok yakın veya hizayla uyumsuz olduğuna işaret eder. |
| `K:attack_coverage_mean` | Ortalama kayıtlı kapsam yüzdesi | "İnceleme"nin niteliksel iddiasını ölçülebilir kılar. |
| `K:library_entries` | Promote edilmiş çekirdek onaylı sonuç sayısı | Bileşik varlığın büyüklüğü. |
| `K:stagnation_events` | Devre kesicisi açılma sayısı | Tıkanma oranı. |
| `K:replay_divergence` | Replay farkı | 0 değilse sistem debug edilemez. |
| `K:open_assumption_count` | Açık dış varsayım sayısı | Kırılganlık ölçüsü. |
| `K:duplicate_lane_rate` | Kapatılan tekrar şeritlerinin oranı | Kaynak israfı. |
| `K:event_lag_p99` | Olay gecikmesi p99 | Altyapı sağlığı. |
| `K:context_cache_hit` | İşaretçi listesi ön bellek isabeti | Bağlam maliyeti. |

### Anti-vanity kuralları

* Token sayısı, üretilen adım sayısı, özet uzunluğu **metrik değildir**.
* "X deneme yapıldı" ilerleme değildir; `K:kernel_check_rate` ve `K:novel_lemma_rate`'dir.
* Ucuz metrikler (ör. `S:ATTACKED_CLEAN` sayısı) tek başına raporlanmaz; her zaman
  `K:false_verified_rate` ve `K:refutation_precision` ile birlikte verilir.

### Kaynak tarafı metrikler

Donanım değişebilir (`docs/31`); ölçüm değişmez. Bu metrikler "yeterli kaynak kullanıyor
muyuz?" sorusunu yanıtır ve her zaman `K:kernel_check_rate` ile birlikte raporlanır.

| Kimlik | Tanım | Neden |
| --- | --- | --- |
| `K:window_utilization` | En büyük pencerede üretken geçen süre / pencere süresi | **0'a yakınsa donanım boşa yatıyor.** En kolay kazanılan verim. |
| `K:context_resident_ratio` | Bağlam manifestinde olan token / toplam prompt token | `INV-12`'nin ölçülür hâli. Düşükse ajan geçmişi değil işaretçiyi okuyor. |
| `K:kv_pressure` | KV önbellek kullanımı / ayrılan KV bütçesi | > 0.9 ise bağlam düşürülür veya slot azaltılır. |
| `K:task_overshoot_rate` | Bütçesini aşan görev oranı | `INV-24`'ün ölçümü. Sürekli yüksekse pencere kuralı yanlış sınırlanmış. |
| `K:degraded_minutes` | Bozulma merdiveni seviyesi > 0 iken geçen süre | Sürekli bozulma, kapasite planının yanlış olduğunun işaretidir. |
| `K:api_spend_vs_cap` | Dönem API harcaması / aylık tavan | Tavan aşılırsa yerel yuvaya düşülür; sistem kapanmaz. |

Anti-vanity: `K:window_utilization` **tek başına iyi haber değildir.** Pencereyi doldurmak
üretken olmakla aynı şey değildir; bir ajan boşuna token üretip `S:PROPOSED` düğümleri
tıksa pencere dolu, ilerleme sıfırdır.

## 3. SLO'lar (ayakta kalma)

| SLO | Hedef | Neden |
| --- | --- | --- |
| `SLO:hypothesis_to_attack` | < 30 dk | Keşfi yavaşlığı tavanı. |
| `SLO:attack_to_defect` | < 12 saat | Saldırı döngüsü nefes alması. |
| `SLO:step_to_kernel` | < 4 saat | **En kritik SLO.** Biçimsel hat tıkanırsa matematiksel üretim sessizce durur. |
| `SLO:verifier_window` | 1–3 hafta (politika belirler) | Pencere, kaynak planlamasının girdisidir. |

## 4. Panolar

**Günlük (operasyonel):** event lag, worker kaybı, VRAM/RAM, kuyruk derinliği,
`E:EventConflictDetected` sayısı, `E:EventDeadLettered` sayısı, `SLO:step_to_kernel`.

**Haftalık (araştırma):** `K:kernel_check_rate`, `K:attack_coverage_mean`,
`K:frontier_depth`, `K:stagnation_events`, lane dağılımı, `K:gpu_hours_per_checked`.

**Aylık (stratejik):** `K:novel_lemma_rate`, `K:false_verified_rate`,
`K:refutation_precision`, `K:human_hours_per_novel`, model terfi kararları,
**zorunlu olumsuz sonuç raporu** (bkz. `docs/70-phased-plan.md`).

## 5. Olumsuz sonuç raporu (zorunlu çıktı)

Her ay, sistem bir "ne yapamadım" raporu üretir:

```
  Bu dönem denenen yaklaşımlar ve neden çöktükleri
  En çok başarısız olan 10 varsayım
  Zamanın harcanma dağılımı (hangi lane)
  Kilit kalan problemler ve önceki dönemle karşılaştırması
  Yanlış refütasyon denetim sonuçları
  Sistemin uydurma riski taşıyan davranış gözlemleri
```

Bu çıktı zorunludur ve `E:MetricSampleRecorded` ile birlikte saklanır. Amacı ikisidir:
(1) mühendislik sırasında debug aracı, (2) insanlık için dürüst kayıt. Bir sistem
kendi başarısızlığını yazmayan sistem, başarısızlığını saklayan sistemdir.

## 6. Kaynak gerçekliği: 6×T4 gerçeği

`spec/metrics.json → anti_vanity`'nin mühendislik karşılığı: kaynak planı gerçekçi olmalı.

* T4 = 16 GB VRAM. Uzun bağlamlı büyük modeller burada **çalıştırılamaz.**
* Bu, mimariyi zorunlu olarak `INV-12`'ye iter: ajan bağlamı geçmiş değil, işaretçi
  listesidir; uzun içerik diskte durur.
* Aynı gerçek, Doğrulayıcı'nın "özel ve güçlü model" isteğini bir API çağrısına
  (maliyet + hız limiti) dönüştürür. Bütçelenmemişse Doğrulayıcı fazı, kendisine
  ayrılan GPU'larda küçük bir modelle çalışmak zorunda kalır — bu da "daha büyük
  Karşıtçı" tuzağına düşmeyi (daha az güç, daha çok kaynak = daha çok yanlış güven)
  kolaylaştırır.
* Bu yüzden Doğrulayıcı penceresi bir maliyet kalemidir ve politika tarafından
  `Cost` terimiyle hesaba katılır.
