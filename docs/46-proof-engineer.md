# 46 — PROOF_ENGINEER: Sistem Artık Kendi İddiasını Kanıtlıyor

Bu, `docs/43`'te açıkça yazılan sınırı kaldırır. Orada şöyle
duruyordu:

> *"Bugün doğrulanan şey: sistem **kanıtlayan kodu** kanıtlıyor.
> İstediğimiz: **sistemin kendi iddiasını** kanıtlaması."*

Bu ikincisi artık ölçülüyor.

---

## 1. Ölçülen sonuç

`tools/formalization_e2e.py` — üç görev, tam zincir, canlı model:

| görev | matematikçi | kanıt mühendisi | çekirdek | durum |
| --- | --- | --- | --- | --- |
| `n²+3n+2 = (n+1)(n+2)` | OK / 4 olay | OK | `E:KernelCheckPassed` | **`S:KERNEL_CHECKED`** |
| `(a+b)² = a²+2ab+b²` | **TRUNCATED** / 0 olay | OK | `E:KernelCheckPassed` | **`S:KERNEL_CHECKED`** |
| `2¹⁰ = 1024` | OK / 5 olay | OK | `E:KernelCheckPassed` | **`S:KERNEL_CHECKED`** |

```
toplam_gecen : 3/3
kernel_check_rate : 1.0     refuted 0     undecided 0
```

### Modelin ürettiği Lean (gerçek, kısaltılmamış)

```lean
import Mathlib
theorem nat_square_plus_three_n_plus_two_eq_mul_add (n : ℕ) :
    n^2 + 3*n + 2 = (n+1)*(n+2) := by ring
```

```lean
import Mathlib
theorem square_sum (a b : ℤ) : (a + b)^2 = a^2 + 2*a*b + b^2 := by ring
```

```lean
import Mathlib
theorem two_pow_ten_eq_one_thousand_twenty_four : 2^10 = 1024 := by
  norm_num
```

Unicode tip notasyonu (`ℕ`, `ℤ`) doğru, taktikler doğru, üçü de
derlendi.

### Dürüstlük notu

2. görevde matematikçi `TRUNCATED` verdi (0 olay). O turun
biçimleştirilen iddiası modelin kendi çıktısı **değil**, görev
metnindeki iddiaydı. Yani:

- **2/3** görevde modelin kendi ürettiği iddia kanıtlandı
- **1/3** görevde model üretemedi, yedek görev iddiası kanıtlandı

Bu, olumlu bir sonuç ama olduğundan daha büyük gösterilmemeli.
Kayıt `reports/formalization_e2e.json`'da ayrı ayrı duruyor.

---

## 2. Zincir ve rol ayrımı

```
R:MATHEMATICIAN  → E:ProofStepPublished      → S:PROPOSED
R:PROOF_ENGINEER → E:FormalizationRequested  → S:FORMALIZING
R:PROOF_ENGINEER → E:KernelCheckRequested    → S:FORMALIZED
PROOF_CHECKER    → E:KernelCheckPassed       → S:KERNEL_CHECKED
PROOF_CHECKER    → E:KernelCheckFailed       → S:KERNEL_FAILED
```

**Kanıt mühendisi çekirdeği çalıştırmaz.** Yalnızca kodu ve isteği
yayınlar. Bu ayrımın nedeni:

| | |
| --- | --- |
| "derlenmedi" | biçimleştirme hatası — iddiayı düzelt |
| "derlendi" | iddia hatası — iddiayı çürüt |

İkisini aynı ajan yapsaydı ayrım kaybolurdu. `docs/43`'te
anlatılan tuzak tam olarak budur: reddedilen bir şeyi
"doğrulanmış" saymak.

Kanıt mühendisi boş kod üretirse `E:FormalizationFailed` yazar —
`S:FORMALIZED`'e **yükselmez**, `S:KERNEL_FAILED`'a düşer.

---

## 3. Yolun üstündeki hata: 43 olay kodda yoktu

Kanıt mühendisi ilk denemede çalışmadı:

```
PermissionError: tanimsiz olay tipi: E:FormalizationFailed
```

Nedeni: `core/event.py` içindeki `ALLOWED_EMITTERS` **elle yazılmış
bir sözlüktü** ve spec'ten koymuş bir kopya:

| | |
| --- | --- |
| `spec/event_contract.json` | 68 olay |
| kod | **25 olay** |

43 olay `"tanımsız olay tipi"` ile reddediliyordu — aralarında
`E:FormalizationFailed`, `E:TaskCreated`, `E:ProofStepRevised`,
`E:CounterexampleProduced`, `E:TheoremUseDeclared`.

Hatayı ajanda aramak yerine sözleşmenin koptuğunu fark etmek
gerekti. **Elle tutulan ikinci kopya kayar.**

### Çözüm

`tools/make_events.py` — tabloyu spec'ten **üretir**. Proje şemaları
zaten böyle üretiliyordu (`tools/make_schemas.py`: *"elle yazılmadi"*);
olay tablosu bu deseni almamıştı.

```
ALLOWED_EMITTERS : 68 olay (spec ile birebir)
```

### Üretim aracının tuzağı — neredeyse `INV-01`'i kırdım

İlk üretimde *"yalnız servislerden biri üretebilen olayları tabloya
yazma"* filtresi koydum. Bu filtre şunları **sildi**:

```
E:KernelCheckPassed        (tek üretici: PROOF_CHECKER)
E:KernelCheckFailed        (tek üretici: PROOF_CHECKER)
E:CounterexampleCertified  (tek üretici: PROOF_CHECKER)
```

`PROOF_CHECKER` bir servis olduğu için "servisler tabloya girmez"
kuralı onu dışladı — ve `INV-01`'in kendisi bozuldu. Tablo 38
olaya düştü, üçüncü kapı gitti.

Fark etmem 30 saniye sürdü ama sonucu şu: **üretim aracı kaynak
veriyi yorumlamaz, kopyalar.** Filtre kaldırıldı, 68/68.

> Bu, projede yasak olan şeyin tam kendisi: makine üretmiş kod,
> sonra makineyi düzeltmek yerine makineyi "akıllılaştırmak".

### Koruma

`tools/event_contract_check.py` — **16 test**:

- spec'teki her olay kodda tanımlı, kodda fazla olay yok
- izin kaynakları **birebir** aynı
- `INV-01`: üç çekirdek olayı yalnız `PROOF_CHECKER`
- beş rol `E:KernelCheckPassed` üretemiyor
- **üretim aracı güncel mi** (`make_events.py` fark yok diyor)

Kayma geri gelirse test kırmızı olur.

---

## 4. Yanlış alarm: kodlama bozuk değildi

`proof_engineer.en.md` dosyasını ilk okuduğumda Lean notasyonu
bozuk göründü (`ℕ` → `�`). Bayt kontrolü yaptım:

```
bayt: 2148    utf-8 cozulebilir    bozuk karakter: 0
ℕ (NAT)   : VAR
∀ (FORALL): VAR
```

Dosya geçerli UTF-8. Bozukluk **benim PowerShell ekranımın**
gösterimiydi. Yanlış alarm verdim ve neredeyse "düzeltiyorum"
diye dosyayı bozacaktım.

---

## 5. Bu neyi değiştirdi

| | önce | sonra |
| --- | --- | --- |
| kanıtlanan şey | elle yazılmış canary iddiaları | **modelin kendi ürettiği iddialar** |
| rol sayısı | 3 (matematikçi, karşıtçı, çekirdek) | **4** (+ kanıt mühendisi) |
| olay sözleşmesi | 25/68 (**kopuk**) | 68/68 (üretilir, testli) |

`docs/70` v1'in ölçtüğü şey artık ölçülebiliyor: *held-out bir
teoremde en az bir çekirdek onayı.*

---

## 6. Hâlâ açık

1. **Matematikçi %33 `TRUNCATED`.** Bu koşuda 1/3. Düzeltilmedi;
   bütçe artırma denendi, işe yaramadı. Kanıt mühendisi bu boşluğu
   kapatmıyor — o, biçimleştirme yapıyor, üretim yapmıyor.
2. **Görevler hâlâ kolay.** `ring` ve `norm_num` ile biten
   kimlikler. `docs/70` v1 "orta zorlukta, bellekte olmayan" diyor.
3. **İddia seçimi yok.** Sistem iddiayı kendisi seçmiyor; ben
   veriyorum. `R:HYPOTHESIS_GENERATOR` hâlâ boş.
4. **Karşıtçı biçimleştirilmiş iddiayı görmüyor.** Doğal dildeki
   adımlara saldırıyor, Lean'e değil. Yani Lean'in reddettiği şey
   ile karşıtçının reddettiği şey **farklı nesneler**.
5. **7 rol hâlâ boş:** şüpheci, doğrulayıcı, raporcu, araştırmacı,
   hipotez üretici, kütüphane küratörü, deneyci.
6. **11 modül boş:** bus, policy, scheduler, gate, verify, metrics,
   audit, config, experiments, flywheel, lean.

---

## 7. Testler

```
spec_lint          GECTI        fold_check          16/16
fold_integration   14/14        sched_check         11/11
vllm_check         41/41        lean_check           9/9
panel_check        27/27        coverage_contract   16/16
attacked_clean_test  7/7        event_contract_check 16/16
kernel_check       47/47        kaggle_check       107/107
```

## Komut

```
python tools/formalization_e2e.py --kuru   # model çağrısı yok, 40 sn
python tools/formalization_e2e.py           # canlı, ~30 dk
python tools/event_contract_check.py        # sözleşme kayması yok mu
```
