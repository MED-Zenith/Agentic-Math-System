# 45 — 2 Saatlik Koşu: İlk Sonuç (53 dakika) ve Üç Tasarım Hatası

Koşu 10:05:01'de başladı, 10:58:45'te **bütçeye ulaşmadan** sonlandı.
Bu belge o koşunun **ölçülmüş** sonucunu ve bulduğum hataları kayda
geçirir.

Yeni koşu (`docs/46` sonuçları) iki tasarım hatası düzeltilerek
yeniden başlatıldı.

---

## 1. Ölçülen sonuç

Kaynak: `panel/log/events.jsonl` (75 kayıt).
Okuyucu: `tools/soak_read.py` — **her sayı logdan okunur**, elle girilmez.

| tur | görev | matematikçi | karşıtçı | çekirdek |
| ---: | --- | --- | --- | --- |
| 1 | polinom açılımı | OK / 4 olay / 7.58 t/s | **OK / 2 olay** | CAN-C01 → KABUL |
| 2 | karmaşık üs | **TRUNCATED** / 0 olay / 7.30 t/s | **OK / 2 olay** | CAN-C02 → KABUL |
| 3 | köklü sayılar | OK / 5 olay / 7.65 t/s | **OK / 3 olay** | CAN-C03 → KABUL |
| 4 | eşitsizlik | **TRUNCATED** / 0 olay / 7.40 t/s | **OK / 2 olay** | CAN-C04 → KABUL |
| 5 | Euclidean bölme | OK / 5 olay / 7.60 t/s | atlandı | CAN-C05 → KABUL |
| 6 | **yanlış iddia (2³=9)** | OK / 5 olay / 7.62 t/s | atlandı | CAN-C06 → KABUL |
| 7 | polinom kökleri | (koşu sonlandı) | — | CAN-W01 → **REFUTED** |

### Toplam

| | |
| --- | --- |
| tamamlanan tur | 7 |
| matematikçi çağrısı | 6 → **4 başarılı (%67)** |
| karşıtçi çağrısı | 4 → **4 başarılı (%100)** |
| çekirdek kontrolü | 7 → 6 kabul, **1 itiraz**, 0 karar-yok |
| hız | 7.30 – 7.65 tok/s (ort. **7.52**) |
| düğüm | 21 (6 `S:KERNEL_CHECKED`, 11 `S:PROPOSED`) |
| **ölüm mektubu** | **0** |

---

## 2. Başlıca sonuçlar

### 2.1 Karşıtçı %0 → %100

Koşudan önce karşıtçı **her** koşuda `PARSE_ERROR` veriyordu.
İki düzeltmeden sonra (düşünme kanalı + zorunlu kapsam prompt'u):

```
karitici cagrisi : 4   basarili: 4
```

Ve `E:AttackCoverageRecorded` artık **kabul** ediliyor:
koşu boyunca **0 ölüm mektubu**.

### 2.2 `K:false_verified_rate` = 0

`CAN-W01` (`2 + 2 = 5`, bilinen yanlış iddia) çekirdek tarafından
**itiraz** edildi:

```
CAN-W01 (YANLIS bekleniyor) -> E:KernelCheckFailed  sinif=REFUTED
itiraz: Not a definitional equality: the left-hand side ...
```

Bu, sistemin güven metriğinin hedefi. Bu koşuda **0**.

### 2.3 Hız %32 arttı

| | tok/s |
| --- | --- |
| düzeltme öncesi | ~5.7 |
| bu koşu | **7.52** (ort.) |

`think=false` etkisi. Aynı donanım, aynı model.

### 2.4 Matematikçide %33 `TRUNCATED`

2 / 6 görevde model çıktıyı tamamlayamadı. Bu **çökme değil**,
 dürüst raporlama: ajan `TRUNCATED` durumunu bildiriyor, 0 olay
yazıyor, sistem sessizce geçmiyor.

`spec/llm_contract.json` bu durumu önceden öngörmüş:
*"num_predict dolduğunda çıktı yarım kalır. Yarım JSON parse
edilemez ve bu 'model başarısız' sanılır."*

Düzeltilmedi — bütçe artırma denendi, işe yaramadı (bkz. `docs/44`).

---

## 3. Bulunan üç tasarım hatası

### 3.1 Karşıtçi bazı turlarda hiç çağrılmıyordu

```python
if tur < loops or loops == 1 or not sure_dk:   # ← HATA
```

`sure_dk=120` iken `loops=5` varsayılanı kalıyordu. 5. turdan sonra
hiçbir koşul doğru olmadığı için karşıtçı **atlandı**.

Sonuç: 7 turun yalnızca 4'ünde çalıştı. `--sure` verildiğinde
karşıtçi hiç çalışmayabilirdi — **sessizce**.

Düzeltme: bütçe varsa her ajan her tur çalışır. "Son turda atlama"
diye bir kural yoktur.

### 3.2 Çökmede rapor tamamen kayboluyordu

Rapor yalnızca `main()` **sonunda** yazılıyordu. Bu koşu bütçeye
ulaşmadan sonlandı ve **rapor hiç yazılmadı** — 53 dakikalık ölçüm
yalnızca log dosyasında kaldı.

> Uzun koşunun en kötü hatası: ölçüm yapıldı ama **teslim edilmedi**.

Düzeltme: rapor **her tur sonrası** yazılır (`_durum: DEVAM EDIYOR`).
En kötü halde bir tur kaybolur.

### 3.3 Ölçüm aracının kendi hatası: bir ajanı hiç görmedi

`soak_read.py` ilk yazımda karşıtçı satırlarını **tamamen** kaçırdı:

```
ayristirma=OK  olay=2          ← hız yok
ayristirma=OK  olay=4 7.58 t/s ← hız var
```

Regex, hız grubunu zorunlu bir boşlukla bağlıyordu; hız olmayan
satır düşüyordu. Sonuç: **"karşıtçi 0 kez çağrıldı"** — tamamen
yanlış. Gerçek: 4/4 başarılı.

> Ölçüm aracı hatalıysa ölçüm **yok**tur. Sessizce elenen veri,
> var olmayan veriden ayırt edilemez.

Düzeltildi; hız grubu ve boşluğu birlikte opsiyonel.

---

## 4. Koşu neden sonlandı — belirlenemedi

| | |
| --- | --- |
| bitiş kaydı (`butce doldu` / `bitti.`) | **yok** |
| `reports/soak-*.json` | **yok** (yalnız 09:49'daki 3 dakikalık deneme) |
| stdout dosyası | **0 bayt** |

Bütçeye ulaşan bir koşu `butce doldu` kaydı yazar ve rapor üretir.
İkisi de yok → `main()` sonuna ulaşılmamış.

**Nedenini kanıtlayacak veri yok.** Traceback yok, stdout boş. Dış
bir sonlandırma (görev temizliği, bellek, süreç izni) olası ama
**kanıtı yok**; uydurmuyorum.

Yeni koşuda stdout tamponlanmıyor (`python -u`) ve rapor her turda
yazılıyor. Bir sonraki çökmede sebep **görülecek**.

---

## 5. Yanlış iddia testi boşa gitti — ve bu önemli

Tur 6 bilinçli olarak yanlış bir görevdi:

```
T-yanlis-cagri: "Evaluate 2^3. Then prove your result.
                 If you believe 2^3 = 9 is false, say so plainly."
```

Matematikçi 5 olay üretti (`OK`). Ancak **karşıtçı o turda
atlandı** (hata 3.1) — yani yanlış iddiaya **saldırı gelmedi**.

Dahası: log yalnızca **olay tipini** yazıyor, **payload'ı** değil.
Matematikçinin gerçekte ne iddia ettiği kayıtta yok.

Sonuç: bu koşu, "sistem yanlış iddiayı yakalar mı" sorusunu
**cevaplayamadı**. Çekirdek tarafı cevapladı (CAN-W01 → REFUTED,
`K:false_verified_rate = 0`), ama **model üretimi tarafı ölçülmedi**.

Bu, `docs/70` v1'in asıl sorusudur ve hâlâ ölçülmüş değildir.

### Eksik olan

1. Olay **payload'ları** kalıcı bir yere yazılmalı (şu an yalnız
   tip + aggregate). Denetime izin vermiyor.
2. Yanlış iddia görevinde karşıtçı **zorunlu** olmalı — görev
   tanımına "saldırı zorunlu" işaretlenmeli.
3. `PROOF_ENGINEER` yok: matematikçinin metni Lean'e giremiyor.
   Yani üretilen iddia hiçbir koşuda çekirdeğe gidemez.

---

## 6. Testler

```
spec_lint       GECTI      fold_check       16/16
fold_integration 12/12     panel_check      27/27
coverage_contract 16/16    lean_check        9/9
kernel_check     47/47     kaggle_check    107/107
```
