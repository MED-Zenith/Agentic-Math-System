# 31 — Kaynak Modeli: Politika Donanımı Bilmez

Makine-okunur karşılık: `spec/resources.json`. Davranışsal testi: `tools/sched_check.py`
(11 test). Kapattığı açık işler: `spec/gaps.json → open_items` (`OPEN-01`…`OPEN-04`).

## 1. Temel kural

```
  Politika donanımı bilmez.        →  politika KABİLİTE listesini bilir.
  Donanım profili bir GİRDİDİR.   →  kod değişikliği değil, yapılandırma değişikliğidir.
```

Kurgunun eski hâlinde "6×T4 havuzu", "VRAM %95'te dondur" gibi sabitler vardı. Bu,
donanım değiştiğinde kodun değişmesi demektir. Doğrusu:

```python
# YANLIŞ — donanım koda gömülü
if gpu_count == 6 and vram_ratio > 0.95: freeze()

# DOĞRU — kabilite üzerinden
if min(workers, key=lambda w: w.sustained_tok_s) < 2.0: defer()
```

Sonuç (`INV-23`): laptop'tan GPU'ya geçtiğinizde hiçbir politika kodu değişmez.
`spec/resources.json → profiles` içine yeni bir profil eklemeniz yeterlidir.

## 2. Kabiliteler (ne ölçülür, ne varsayılır)

| Kabilite | Birim | Not |
| --- | --- | --- |
| `context_tokens` | token | **Beyan değil, ölçüm.** Şişirilmiş değer en sık sessiz hatadır. |
| `sustained_tok_s` | token/s | Termal throttling **sonrası** ölçüm. İlk dakika hızlıdır, saat sonra değildir. |
| `peak_tok_s` | token/s | Soğuk başlangıç ölçümü. |
| `ram_gb` | GB | OS ve diğer süreçler düşüldükten sonra kullanılabilir. |
| `vram_gb` | GB | Ayrık GPU yoksa 0. |
| `model_slots` | slot | Aynı ağırlıkları paylaşan eşzamanlı yol sayısı. |
| `can_run_lean` | bool | **Doğrulama CPU'dur.** |
| `can_run_symbolic` | bool | sympy/mpmath/Arb. |
| `network_egress` | bool | Yalnızca `SOURCE_GATE` için. |
| `wall_clock_window_s` | s | Kesintisiz kullanılabilir süre. |

Görev gereksinimleri aynı sözlüktendir (`task_requirements`). Eşleştirme kuralı:

```
Görevin TÜM gereksinimlerini karşılayan ≥1 worker varsa → dispatch.
Yoksa → WAITING.  FAILED değil.  Kabilite değişecektir.
```

Bu ayrım önemlidir: **hiçbir görev "başarısız" olmaz, sadece bekler.** Başarısızlık
matematiksel bir olaydır; kaynak eksikliği değildir.

Eşleştirme yalnızca *ölçülebilir* sayılarla sıralanır (en az fazla kapasini harcayan
worker seçilir). Bir değeri ölçemiyorsak o kriter sıralamaya girmez — tahminle
sıralama yapmayız.

## 3. Pencere kuralı: görev pencereye sığmalı (`INV-24`)

```
Hiçbir görev, en büyük kesintisiz pencereden uzun olamaz.
Sığmıyorsa → PARÇALANIR veya ERTELENİR.   Kesilmez.
```

Kurgunun "3 haftalık Doğrulayıcı penceresi" tek makinede imkânsızdır. Parçalama
kuralı bunu bir sorun olmaktan çıkarır:

* Parçalama birimi: **tek ispat adımı** (`docs/40` §3'teki biçimsel kapı zaten
  adım bazlıdır — iki tasarım burada örtüşüyor).
* Checkpoint = olay. Bu, `INV-25`'i doğrudan verir: **worker çökerse kayıp en fazla
  bir adımdır.** Uzun görevin yarısı kaybolmaz.
* Bekleyen görev bilgi taşır: "neden çalışmadı" cevabı `WAITING` + kabilite
  eksikliğidir, sessizce kaybolmak değil.

## 4. Bozulma merdiveni

Sistem hiçbir koşulda durmaz; kapsamını daraltır.

| Seviye | Koşul | Davranış |
| --- | --- | --- |
| 0 | Her şey karşılanıyor | Tam işleyiş |
| 1 | Bağlam karşı değil | Görev parçalanır, **işaretçi listesi** devreye girer |
| 2 | Yavaş slot yok, hızlı slot var | İş kolaylaştırılır, hedef küçülür |
| 3 | Hiçbir kabilite karşılamıyor | Görev `WAITING`; kayıt tutulur |
| 4 | Üretim sıfır, Lean/RAM var | **Yalnızca biçimsel katman çalışır** |

Seviye 4 en önemli olanıdır. LLM yavaşladığında ya da durduğunda devreye giren şey
elaborasyon, karşı örnek arama ve kütüphane biriktirmedir. Bu, laptop senaryosunda
sistemin **en değerli kısmının en ucuz katman olduğu** gerçeğinin doğrudan ifadesidir.

## 5. Sinyaller: sert stop değil, kapasite (`INV-28`)

| Sinyal | Tür | Etki |
| --- | --- | --- |
| Termal throttling | kapasite | Kapasite faktörü düşer, iş sürer |
| Pil < %20 | gate | Uzun görev **başlatılmaz**; devam edenler durdurulmaz |
| Disk dolmak üzere | gate | Yeni artifact yazımı durur, okuma sürer |
| Olay gecikmesi yüksek | backpressure | Yeni görev alınmaz, mevcutlar bitirilir |
| Olay çelişkisi | alarm | Politika sürümü geri alınabilir |

Laptopta 15 W TDP ile uzun süreli tam çekirdek yükü altında termal throttling kaçınılmaz
(`spec/resources.json → thermal.sustained_throttle_ratio: 0.45`). Bu bir arıza değil,
kapasite gerçeğidir. İlk ölçüm yanıltır; 15 dakika sonra yeniden ölçülür.

## 6. Ağırlık paylaşımı (`INV-26`)

Beş rol, beş ayrı süreç → ağırlıklar beş kez bellekte. Tek sunucu, çoklu slot → bir kez.

```
5 ayrı süreç : 5 × 2.7 GB = 13.5 GB ağırlık
1 sunucu      : 1 × 2.7 GB =  2.7 GB ağırlık   → ~10.8 GB tasarruf
```

Tasarruf doğrudan bağlama gider. `tools/sched_check.py` bunu test eder.

> Uyarı: Bu, "5 slot = 5 kat hız" anlamına gelmez. Bellek bant genişliği token hızını
> sınırlar; slot sayısı **hız değil paralellik** kazandırır. 4B Q4 için toplam 8–15
> token/s, 5 slot açık da kapalı da yaklaşık aynıdır.

## 7. Büyük geçmiş kuralı (`INV-27`) — kurgunun en sessiz yalanı

Doğrulayıcı spesifikasyonu "araştırmanın bütün geçmişini inceleyebilir" diyordu.
16k bağlamda 2M token'lık bir geçmiş **fiziksel olarak sığmaz.** Sığmadığını bildiğiniz
halde öyle davranmak, sistemi en tehlikeli biçimde yanlış bilgilendirir.

Düzeltme:

```
Geçmiş tek seferde bağlanmaz.
Denetleyici grafik üzerinde ilerleyen bir İMLEÇLE gezer,
diske bir KAPSAM DEFTERİ (coverage ledger) yazar.
"Her şeyi inceledim" diyebilmek için defter sunmak ZORUNDADIR.
Defter yoksa inceleme "incelenmedi" sayılır.
```

Bu, `A:INDEPENDENT_REBUILD` ve genel geçmiş denetimi için de kullanılır. Mekanizma
zaten var: saldırı kapsamı kaydı (`docs/40` §6). Doğrulayıcıya da aynısı uygulanır.

## 8. Harcama tavanı

API tabanlı yükseltme bir maliyet kalemidir. Tavan dolduğunda sistem kapanmaz —
API'li seçenek kapatılır, yerel yuva veya bekleme devreye girer. Ölçüm:
`K:api_spend_vs_cap`.

Yerel modelin gerçek maliyeti elektriktir. `models/MANIFEST.yaml → measured.power_w`
ölçümü gece penceresi planlamasını iyileştirir; ölçüm değil **planlama** aracıdır.

## 9. Referans profil: R7 5700U / 32 GB / `math-v3` (Qwen3.5-4B fine-tune)

Profil: `spec/resources.json -> profiles.laptop_5700u_32gb_4b`.
Model karti: `models/MATH-Q4_K_M.md`. Yuva: `models/MANIFEST.yaml -> math-v3`.

**Olculmus veri (2026-09-30, `tools/bench.py`)** — bu profil artik tahmin degil,
olcum. Kaynak: `reports/bench_math-v3.json`.

| Olcum | Deger |
| --- | --- |
| Tek slot, surekli hiz | **5.70 tok/s** |
| Tek slot, tepe hiz | 5.91 tok/s |
| **Prefill (baglam okuma)** | **284.12 tok/s** |
| **5 slot, toplam** | **6.06 tok/s** |
| 5 slot, slot basina | 1.21 tok/s |
| **Eszamanlilik kazanci** | **1.06x** |
| Sok baslangic | 20.6 sn |
| Yukluyken bellek | 3.5 GB |
| Calisan en buyuk baglam | 16384 |

Donanim sabitleri:

| Ozellik | Deger | Not |
| --- | --- | --- |
| CPU | 8 cekirdek / 16 is parcacigi, Zen 2 | AVX-512 yok |
| GPU | Entegre, cikarim icin **kullanilamaz** | `vram_gb = 0`; her sey CPU |

### Prefill/decode orani 50 — sistemin en onemli kurali

```
Baglam okumak : 284 tok/s   (ucuz)
Metin uretmek : 5.7 tok/s   (pahali)
oran          : 50 : 1
```

> **Ajanlar uzun okumali, kisa yazmali.**

| Dogru | Yanlis |
| --- | --- |
| 4000 token baglam oku, 500 token cevap ver | 500 token oku, 4000 token uret |
| Uzun ispat taslagini diske yaz, ozetle | Uzun taslagi baglamda uret |
| Karitici hata raporunu 800 token'de ozetlesin | 3000 token'lik uzun rapor yazsin |

`INV-12`'nin performans gerekcesi budur: sadece baglam penceresi dar oldugu icin
degil, **cunku okumak 50 kat ucuz.**

> Denetim tabani (`llama3.2:3b`) icin oran 113:1 idi. Ayni donanimda, ayni
> kural, farkli sayi — kural degismedi, sayi modele bagli. Bu yuzden oran
> **sabit varsayim degil, olcum** olarak tutulur.

### 5 slot ne kazandiriyor, ne kazandirmiyor

| Model | Tek slot | 5 slot toplam | Kazanc |
| --- | --- | --- | --- |
| `llama3.2:3b` (denetim) | 10.09 | 9.68 | 0.96x |
| **`math-v3`** | **5.70** | **6.06** | **1.06x** |

Iki modelde de katsayi ~ 1. **Uretim hacmi slot acmakla artmiyor.** Tek akis
zaten donanimi doyuruyor.

| Kazanc | Deger |
| --- | --- |
| Uretim hacmi | x artmiyor (1.06x) |
| Dayaniklilik | + bir rol takilirsa digerleri surer |
| Bakis acisi cesitliligi | + farkli elestiriler es zamanli |

**Slot sayisi performans degil, dayaniklilik olcegidir.** "5 tane ayni anda"
hedefi bu eksende degerlendirilmelidir: sebebi hiz degil, bir ajan takilinca
sistemin durmamasi olmalidir. Kayit: `OPEN-08` / `GAP-33`.

### Gece penceresi (hesaplanmis, elle yazilmaz)

```
500 token uretim / 5.7 tok/s   ~ 88 sn
4000 token okuma  / 284 tok/s  ~ 14 sn
bir ajan turu                  ~ 102 sn
8 saat (28800 sn)              ->  ~280 ajan turu
```

`tools/sync_spec.py` bu degerleri turetir; elle yazilamaz.

### Taban karsilastirmasi — modelin maliyeti

| | `llama3.2:3b` | **`math-v3`** | Fark |
| --- | --- | --- | --- |
| Uretim hizi | 10.09 | 5.70 | **1.77x yavas** |
| Prefill | 1138 | 284 | **4.0x yavas** |
| Prefill/decode orani | 113:1 | 50:1 | |
| Boyut | 2.0 GB | 2.52 GB | |

Yavasligin nedeni boyut degil, **mimari**: `math-v3` hibrit lineer/full attention
kullaniyor (32 katmanin 24'u lineer dikkat). CPU'da bu dikkat turleri tam
GPU hizinda degil. Bu bir bedel, ama `t3` (Lean) puani 0.39 -> 0.72 oldugu icin
acikca buna deger.

### Donusturme ve bilinen sinirlamalar

Model `convert_hf_to_gguf.py --no-mtp` ile cevrildi ve Q4_K_M ile kuantize
edildi (8.41 GB -> 2.52 GB, 426 tensor, 110 sn). `--no-mtp` **zorunlu**: yoksa
`block_count=33` yazilir ve model yuklenmez. Ayri ti: `models/MATH-Q4_K_M.md`.

Vision kule (24 katman, 297 tensor) GGUF'de duruyor ama kullanilmiyor —
sistem yalnizca metin kullaniyor. ~0.4 GB bosa yer kapliliyor. Kayit: `OPEN-11` /
`GAP-37`.

### Olcumun tek yazici ilkesi

`spec/resources.json` **iki yazici** tarafindan bozuldu: `bench.py --emit`
yalnizca `capabilities` alanlarini guncelleyip `throughput`/`thermal` bloklarini
eski modelin verisiyle birakmisti — `sustained_tok_s` 5.61 iken
`prefill_decode_ratio` "113" diyordu. Kayit: `OPEN-10` / `GAP-36`.

Artik: `bench.py --emit reports` yalnizca **olcum dosyasi** uretir;
`tools/sync_spec.py` spec'e yazan **tek** arac ve tutarlilik denetimi yapar.
Turetilmis alanlar (`prefill_decode_ratio`, gece turu, hukum metni) elle
yazilamaz.

## 9b. Ölçüm aracı hakkında bir uyarı

`tools/bench.py`'nin ilk sürümü Ollama CLI'sını ve karakter/3.6 kaba tahminini
kullanıyordu ve **42.5 tok/s** üretti — gerçek değer 10.09. İlk ölçüm **4 kat yanlıştı.**
Arac, HTTP `/api/generate` yanıtındaki `eval_count` ve `eval_duration` alanlarına
geçirildi (kesin sayım). Kayıt: `GAP-34`.

Bu, sistemin genel ilkesiyle aynı: **bir sayı iki yolla ölçülebiliyorsa kaba ölçümü
kullanmayın.** Karakter/token tahmini, token/char tahmini, "yaklaşık" aritmetik —
hepsi sessizce yanlış çalışır ve planlama yanlış kurulur.

**İkinci örnek, daha sessiz olanı:** dönüştürme sırasında (bkz.
`models/MATH-Q4_K_M.md`). GGUF metadata'sındaki `block_count` elle düzeltilmek
istendi; `gguf-py` kütüphanesinin `field.offset` değeri KV alanına değil **tensor
verisine** işaret ediyor. İlk iki denemede dosya bozuldu (33 yerine 18 yazıldı).
Üçüncü denemede dizi kırpma denendi ve o da durduruldu — diziyi kırpma sonraki
tüm offset'leri kaydırır, güvenli bir dosya düzenlemesi değildir. Gerçek çözüm
dönüştürücünün `--no-mtp` bayrağında hazır duruyordu.

> İki ayrı olayda da hata **sessizdi**: dosya bozuldu ama hiçbir araç çökmeyecekti.
> Bu, `GAP-34`'teki ölçüm hatasıyla aynı sınıftır. Doğrulama katmanı,
> sistemin geri kalanından daha güvenilir olmalıdır.

Bellek bütçesi (formül doğrulandı, `sched_check.py` test eder):

```
kv_bytes_per_token = 2 × layers × n_kv_heads × head_dim × bytes
                    = 2 × 36 × 8 × 128 × 2 = 147456 B ≈ 144 KiB/token

5 slot × 16k token : 11.5 GB KV
paylaşılan ağırlık :  4.3 GB   (2×4B + 3×küçük model)
────────────────────────────────────
toplam             : 15.8 GB < 26 GB kullanılabilir   ✓
```

Ölçülen gerçek: **`math-v3` yüklüyken 3.5 GB** (`ollama ps`). 16k bağlamda KV
≈ 1.0 GB, ağırlık 2.52 GB. Beklenen bütçe tuttu.

Önerilen iki model grubu:

| Grup | Ağırlık | Slot | Kime |
| --- | --- | --- | --- |
| `mg-main-4b` | 2.7 GB | 2 | Matematikçi, Kanıt Mühendisi |
| `mg-fast-small` | 1.6 GB | 3 | Araştırmacı, Hipotez Üretici, Şüpheci, Karşıtçı, Raporlayıcı |

> **Uyarı:** bu iki gruplu plan, `llama3.2:3b` denetim tabanı üzerinden yapıldı.
> `math-v3` ölçümü **tek slotlu** bir modelle alındı; küçük model grubu
> (`mg-fast-small`) kurulu **değil**. 32 GB RAM'de 4B + 3×1.5B birlikte
> çalıştırılmadı. Bu plan ölçülmüş bir kabilite olarak **doğrulanmamıştır**;
> ikinci model yuvası kurulduğunda yeniden ölçülmelidir.

Küçük model yüksek frekanslı rol grubuna, 4B yüksek meşguliyetli rollere ayrılır.
Beş rol "aynı anda" çalışır ama aynı hızda değil — bu, `docs/30` §3'teki **lane
taban payı** mekanizmasının donanım tarafındaki karşılığıdır.

### Bu profille neler yapılabilir, neler yapılamaz

| Yapılabilir | Yapılamaz |
| --- | --- |
| Lean/isabelle elabörasyonu, kernel kontrolü | Büyük model (≥70B) yerel |
| Karşı örnek arama, taramalar, sembolik hesap | Gerçek zamanlı keşif |
| Kütüphane biriktirme, hata örüntüsü madenciliği | Kesintisiz 3 haftalık Doğrulayıcı penceresi |
| Nokta atışı üretim (gece penceresi) | Kesintisiz kesif döngüsü |

Sonuç: **darboğazınız üretim hızıdır, doğrulama değil.** Doğrulama katmanı — sistemin
değer ürettiği yer — tam olarak laptopun başaracağı iştir.

## 10. Numaralandırma notu

`INV-23`…`INV-28` bu dosyadan doğdu. `GAP-25`…`GAP-29` karşılık gelen eksiğin kaydıdır;
`GAP-30` (depo düzeni) `docs/32` ile kapandı.
