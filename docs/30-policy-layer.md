# 30 — Politika Katmanı, Önceliklendirme ve Replay

Makine-okunur karşılıklar: `spec/roles.json`, `spec/event_contract.json`, `spec/metrics.json`.

## 1. Orkestratör neden "bileşen" değil, "karar" oldu

Orijinal tasarımda Orkestratör hem kaynak izliyor, hem öncelik veriyor, hem kilitlenme
çözüyor, hem dış ağa izin veriyordu. Bu üç sorun doğurur:

1. **Test edilemez.** Karar kuralları koda gömülü, davranışı izlenemez.
2. **SPOF.** Tek bileşen çökerse sistem durur.
3. **Cevaplanamaz soru:** "Bu kötü ispat, kötü modelden mi geldi, kötü bir
   önceliklendirme kararından mı?" Cevaplanamazsa hata düzeltilemez.

Yeni ayrım:

| Bileşen | Doğası | Yan etki |
| --- | --- | --- |
| `POLICY_ENGINE` | Saf fonksiyon | **Yok** |
| `RESOURCE_SCHEDULER` | Reaktif | Var (kuyruk/lease) |
| `SOURCE_GATE` | I/O | Var (ağ) |
| `PROOF_AUDITOR` | Arka plan | Var (olay) |
| `PROOF_CHECKER` | Hesaplayıcı | Var (olay) |
| `METRICS_COLLECTOR` | Toplayıcı | Var (olay) |

## 2. Saf policy şekli

```python
def decide(graph_snapshot, queue, resources, clock, rng_seed) -> list[Action]:
    ...
```

* **Girdi** tam olarak belirtilir, hepsi verilir; hiçbiri "hâlihazırda okunmaz".
* **Zaman** parametredir. İçeride `now()` çağrılmaz (`INV-08`).
* **Rastgelelik** `rng_seed` ile enjekte edilir; aynı tohum → aynı karar.
* **Çıktı** yalnızca eylem listesidir: `CreateTask`, `CancelTask`, `Escalate`,
  `RebalanceLanes`, `OpenCircuitBreaker`, `DeduplicateLane`.
* Her karar `E:PolicyDecisionRecorded` ile gerekçelenir:

```json
{ "decision_id": "D-991", "policy_version": "v3.2.0",
  "inputs_digest": "sha256:…", "outputs": [ … ],
  "rationale": "L4 merkezilik 0.81, açık varsayım 0, kapsam %0.62 → Tier-1 eşiği aşıldı" }
```

**Sonuç:** aynı event log + aynı karar logu → bit bit aynı graph. `K:replay_divergence`
hedefi 0'dır. Bu tek özellik, sistemin debug edilebilir olup olmadığını belirler.

### Doğrulama testi (v0'ın çıkış kriteri)

1. N saatlik koşu yürüt.
2. Event log'u koru.
3. Aynı log'u replay et; policy'yi aynı sürümle çalıştır; zaman ve tohum vektörünü
   kayıttan besle.
4. Graph view hash'i ve karar logu **birebir** aynı olmalı.
5. Fark varsa `K:replay_divergence > 0` → v0 kabul edilmez.

Ajanlar (LLM) bu testin dışındadır: onların nondeterministikliği tek bir olaya
sıkıştırılır, altyapının determinizmi ayrıca test edilir.

## 3. Öncelik ve araştırma değeri (sayısallaştırıldı) (`GAP-24`)

Orijinal 7. ve 31. bölümlerdeki değerlendirme nitelikseldi ("ana probleme etkisi yüksek
görünüyor"). Politika fonksiyonu sayısal olmak zorundadır.

Her terim [0,1] aralığına normalize edilir:

| Terim | Tanım |
| --- | --- |
| `frontier` | Ana hedefe uzaklık: `1 / (1 + d)`, d = bağımlılık derinliği |
| `downstream` | Açık düğüme bağlı hâlde kalan alt problem sayısının normalize hâli |
| `novelty` | `1 - max_benzerlik`; benzerlik: aynı `approach_fingerprint` + aynı bağlam |
| `blocking` | Görevin tamamlanmasıyla açılacak *bekleyen* görev sayısı / toplam |
| `formalizable` | Biçimsel hedefe ne kadar yakın (kanıt Mevcut/kitaplık kapsamı/uygulanabilir) |
| `open_assumption` | Çözülmemiş dış varsayım sayısı (ceza) |
| `duplicate` | Aynı fingerprint'li başka aktif şerit (ceza) |
| `cost` | Tahmini GPU-saat (ceza) |

```
value(görev) = 0.30·frontier + 0.20·downstream + 0.15·novelty
             + 0.15·blocking + 0.20·formalizable
             - 0.15·open_assumption - 0.25·duplicate - 0.10·cost

priority = value / (1 + bekleme_saatleri) · lane_ağırlığı
```

Ağırlıklar politika sürümünde yaşar, `v1.2` ile sabitlenir ve haftalık olarak
**etiketli olaylara** göre yeniden uyarlanır (bkz. §6).

### Lane tahsisi: keşif/işletme dengesi keşfin boğulmasına izin vermez

`RESOURCE_SCHEDULER` worker saniyelerini beş şeride böler:

| Lane | İçerik | Taban pay |
| --- | --- | --- |
| `DISCOVERY` | Literatür, yeni bağlantı, hipotez | %15 |
| `PROOF` | Adım üretimi, strateji | %25 |
| `REFUTATION` | Saldırı, karşı örnek, deney | %20 |
| `FORMALIZATION` | Biçimsel çeviri, çekirdek | %25 (taban) |
| `MAINTENANCE` | Auditor, kütüphane, kural ihlali | %15 (taban) |

Taban paylar **korunur**: `FORMALIZATION` ve `MAINTENANCE` asla açlığa uğramaz.
Bu, kurgudaki "dondurma" sorununun kaynağını doğrudan çözer: yüksek `value`'lu tek bir
görev diğer şeritleri açlığa itemez.

## 4. Escalation skoru: tanımlarıyla (`GAP-09`)

Kurgudaki `TriggerScore` bileşenleri isim vermişti ama tanımlamamıştı. Tanımlar:

```
Coverage      = uygulanan zorunlu saldırı sınıfları / zorunlu sınıf sayısı
Diversity     = normalize(entropi( saldırı sınıfı dağılımı ))
Criticality   = normalize(betweenness centrality)   ← PROOF_AUDITOR, sürümlü algoritma
Stagnation    = 1 − normalize(pencere içindeki yeni olay sayısı)
                pencere = max(5 iterasyon, 14 gün)
OpenAssumption= X:ASSUMES kenarlarının, hedefi S:KERNEL_CHECKED olmayanların sayısı
Cost          = tahmini GPU-saat

TriggerScore = 0.25·Coverage + 0.15·Diversity + 0.30·Criticality
            + 0.20·Stagnation + 0.10·(1 − normalize(OpenAssumption))
            − 0.20·normalize(Cost)

Tier-1 açılır  ⟺  TriggerScore > θ  AND  Criticality ∈ ilk ondalık  AND
                    K:kernel_check_rate_malıntesi > θ_m
```

θ = 0.55, θ_m = 0.15. Değişiklikler `policy_version` ile versiyonlanır.

### İki kademeli denetim (`INV-19`)

| Kademe | Kapsam | Maliyet | Kesinti |
| --- | --- | --- | --- |
| **Tier-0** | Her yeni ispat adımı, sürekli, otomatik | Düşük (CPU ağırlıklı) | **Yok** — her zaman ayakta |
| **Tier-1** | Seçilen hedefler, R:VERIFIER | Yüksek (GPU) | **Yok** — ek kapasite alır |

Orijinal tasarımda Doğrulayıcı devreye girince "normal araştırma kaynakları durdurulur"
diyordu (`CTR-10`). Bu, uzun kesitlerde sistemi denetimsiz bırakıyordu. Yeni kural:

```
 Tier-1 açılışı  →  ek worker tahsis (mevcut iş BİTMEZ)
 Tier-1 kapanışı  →  ek worker geri döner, normal akış sürer
 Kesinti yalnız:  sistem sağlığı alarmı (OOM, disk dolu, event lag) → o zaman durdur
```

## 5. Kilitlenme ve devre kesicisi (somut)

Orijinal 37. bölümde "sonsuz döngü oluşmamalı" deniyordu ama kural yoktu.

**Kırılma imzası (fingerprint):** `hash( normalize(yaklaşım), context_hash, hedef_düğüm )`.
Beklenen adım metni değil — metin her seferinde değişir; *yapı* değişmez.

**Devre kesicisi kuralı:**

```
aynı (matematikçi_fingerprint, karşıtçı_fingerprint) çifti
  + aynı hedef
  + N iterasyon boyunca (varsayılan 4) hiçbir yeni S:REFUTED / S:KERNEL_CHECKED / 
    yeni S:ATTACKED_CLEAN (kapsam genişlemesi sayılır) üretmedi
  ⟹ E:CircuitBreakerOpened +  zorunlu alternatif:
       (a) problemin biçimsel kütüphaneye uygunluğuna göre S:FORMALIZING hattına kayma
       (b) kapsam dışı yüzeyle yeni saldırı (A:INDEPENDENT_REBUILD)
       (c) R:RESEARCHER'a "bu yaklaşımın neden çöktüğü" araştırması
     aynı ikili bir kez daha denemeye çalışabilir; ikinci denemede de kırılma → hat kapatılır
```

"İlerleme yok" tanımı, yeni olay **veya** kapsam genişlemesi olmasını içerir; aksi hâlde
sistem, kapsamını geniştirmeden aynı yeri tekrar tekrar "inceleyen" bir döngüye
tutulur ve o döngü ilerleme sanılır.

## 6. Duplicate tespiti ve birleştirme paketi

Orijinal kural ("aynı problem ≠ aynı araştırma") doğru ama yoruma bırakılmıştı.
Sayısallaştırıldı:

```
duplicate(lane_i, lane_j) = fingerprint_i == fingerprint_j
                            AND context_i == context_j
                            AND Jaccard(dayanıkl kümesi) > 0.8
```

* Aynı problem, **farklı** fingerprint → paralel şerit, ikisi de devam eder (kural korunur).
* Aynı fingerprint + yüksek küme örtüşmesi → gerçek tekrar.
* Birleştirme paketi deterministik olarak üretilir: yalnızca **benzersiz** düğümler
  (kopyalar hariç), sıralı ve hash'li.
* Birleştirme **onay olmadan kapatma yok** (11. bölüm korunur): hedef ajan
  `E:MergePackageAcknowledged` yayınlamadan mühürlü kapatma yapılmaz.
* Yeni kural: paketi devralan tek ajan varsa (tek kuşak) kapatma yapılmaz; görev birleşir.
* Birleştirme kaybı ölçülür: `K:duplicate_lane_rate` + acele kapatma sayacı.

## 7. Ağırlıkların yeniden uyarlanması

* Ağırlıklar koda gömülü sabitler değil, versiyonlanmış bir politika dosyasıdır.
* Haftalık: geçmiş olaylardan "doğru karar" etiketleri türetilir
  (ör. "o an escalate edilseydi daha iyi olurdu" işaretli incident'ler).
* Yeniden uyarlama **shadow-run** ile doğrulanır: yeni ağırlıklar canlı sistemde
  yalnız *gölge* olarak çalışır, karar üretmez. Karşılaştırma raporu üretilir.
* Fark yaratan sürüm ancak gölge kazandıysa `policy_version` ile etkinleşir.
* Politika sürümü her kararın kaydında bulunur; 3 ay sonra "geçen ay hangi
  ağırlıklarla karar verildi" sorusu cevaplanabilir.

## 8. Sağlık ve failover (29. bölüm düzeltmesi) (`CTR-06`)

Orijinal metin "son kaydedilen durum korunmalıdır" diyordu; bu periyodik checkpoint
varsayıyor ve event sourcing ile çelişiyordu (kısmi kayıp = bozulma).

```
Kurtarma = replay. Checkpoint yalnızca okuma hızlandırıcısıdır,
tek doğruluk kaynağı değildir.
```

Akış: `WORKER_FAILURE` → görev `RUNNING`'dan `EXPIRED`'a → otomatik `RETRY`
→ yeni worker. Yeniden deneme sayısı `budget.max_attempts` ile sınırlıdır; aşılırsa
görev `FAILED` olur ve `E:TaskFailed` yayınlanır — **sessizce kuyrukta kalmaz.**

İzlenen sağlık sinyalleri: worker çökmesi, model yükleme hatası, VRAM taşması,
kuyruk kilitlenmesi, olay gecikmesi, tekrarlanan inference hatası, `E:EventConflictDetected`
sayısı, `E:EventDeadLettered` sayısı.
