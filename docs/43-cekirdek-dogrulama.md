# 43 — Çekirdek doğrulama (Lean) ve canary seti

Makine-okunur kanıt: `spec/gaps.json` → `GAP-38`,
`spec/resources.json` → `capabilities.can_run_lean`.

## 1. Ne değişti

`GAP-38` şunu diyordu:

> "Lean yetenek puanı **yalnızca metin deseni**; derleme yapmıyor."

Doğruydu. `probe.py` t3 testleri dosyada `theorem` / `forall` /
`simp` **kelimeleri** arıyordu. Derleme yoktu. Yani "Lean
biliyor" iddiası hiçbir şey kanıtlamıyordu.

Artık `ProofChecker` **gerçekten derliyor**:

```
lake env lean Test/Reinmann/<id>.lean
```

Kabul kuralı iki koşuldan oluşur: **çıkış kodu 0** ve **çıktı
boş**. Arada yorum yoktur — LLM'in yorumu bu sonuca karışamaz.

## 2. Kurulum (ölçülmüş)

| | |
| --- | --- |
| elan | 4.2.4 |
| Lean | **4.34.1** (x86_64-w64-windows-gnu) |
| lake | 5.0.0 |
| mathlib | **8981** hazır `.olean` |
| yol | `F:\elan`, `F:\mathlib4` |

**Derleme yapılmadı.** `lake exe cache get` ile hazır önbellek
indirildi. Mathlib'i kaynaktan derlemek ~30 GB RAM ister (5 700U'da
OOM). Aynı sonuç, binde bir maliyetle.

## 3. Canary seti

`proofs/canary/` — **elle yazılmış** iddialar, model çıktısı
değildir. "Sistem kendi uydurduğu iddiayı kanıtlamak" ile "sistem
**kanıtlayan kodu** kanıtlamak" farklı şeylerdir; karıştırmamak
için ayrı tutulur.

| | |
| --- | --- |
| doğru iddia | 6 (`c01`–`c06`) — kanıtlanmalı |
| yanlış iddia | 4 (`w01`–`w04`) — **reddedilmeli** |

### Ölçülen sonuç

```
doğru iddia kanıtlandı : 6/6
yanlış iddia reddedildi: 4/4  (itirazla)
K:false_verified_rate  : 0.0   (hedef 0)
karar veremediği koşum  : 0
S:KERNEL_CHECKED       : 6
test                   : 47 geçti, 0 kaldı
```

## 4. En önemli bulgu: "reddedildi" ile "bilmiyor" karışıyordu

İlk koşuda `c04` ve `c06` **başarısız** oldu. Teoremler yanlış
değildi:

```
error: object file 'F:\mathlib4\.lake\...\Mathlib\Tactic\Omega.olean'
       not found
```

`import Mathlib.Tactic.Omega` — Lean 4.23+'te `omega` **çekirdeğe**
taşındı (`Init/Omega.olean`), Mathlib'de o modül artık yok.

Daha kötü sonuç: `w03` ("reddedildi" görünüyordu) aslında **yanlış
iddia olduğu için değil, import hatası yüzünden** reddedilmişti.
Yani sistem, **bilmediği bir şeyi bildiği gibi gösteriyordu.**

Bu, güven ölçümündeki en tehlikeli hata sınıfıdır: sistem
kendinden emin görünür, kendinden emin olmamalıdır. Ve **test geçmişti**
— 6 doğru iddiadan 2'si kaybolurken.

### Çözüm: gerekçe sınıflaması

`classify()` her reddetmeyi bir **gerekçe sınıfına** sokar:

| Sınıf | Anlamı | Güven çıkar mı? |
| --- | --- | --- |
| `REFUTED` | çekirdek **iddiaya** itiraz etti | ✅ ret kanıtlanır |
| `TOOLCHAIN` | import / `.olean` / sürüm hatası | ❌ iddia hakkında **hiçbir şey** bilinmiyor |
| `SYNTAX` | kod ayrıştırılamadı, taktik yok | ❌ |
| `TIMEOUT` | zaman aşımı | ❌ |
| `UNAVAILABLE` | Lean hiç kurulu değil | ❌ |
| `UNKNOWN` | sınıflanamadı | ❌ **asla** ret sayılmaz |

`stats()` bunu sayıcıya da yansıtır:

```json
{"runs": 10, "passed": 6, "refuted": 4, "undecided": 0,
 "by_reason": {"REFUTED": 4}, "kernel_check_rate": 0.6}
```

`undecided` **ayrı** bir sayıdır ve oran hesabına **girmez**. Aleti
kapalıyken oran yayınlamak, sistem çalışmıyorken iyi görünmektir.

Test artık her yanlış iddia için şunu zorunlu tutar:

```
[OK] ret CEKIRDEK ITIRAZI (arac hatasi degil)  -> sinif=REFUTED
```

## 5. Kanıt özeti kırpılır — ama işaretlenir

Lean'in hata çıktısı yüzlerce satır olabilir. Olay zarfına tamamı
konursa günlük dolar ve önemli satır kaybolur.

Bu yüzden: ilk 40 satır + **toplam satır sayısı** + ilk gerçek hata
satırı. Kırpma `summary_truncated: true` olarak **açıkça** işaretlenir.

`INV-13` (eksik provenance ile olay oluşmaz) burada ihlal edilmez:
kırpma gizleme değil, işaretlenmiş bir özetlemedir ve sayı korunur.

## 6. Kim yazabilir

`S:KERNEL_CHECKED`'i yazan tek yol `PROOF_CHECKER` →
`E:KernelCheckPassed` → `fold.apply`. İki kapı var, ikisi de testli:

```
[OK] R:MATHEMATICIAN  Passed uretemEDI  -> reddedildi
[OK] PROOF_ENGINEER   Passed uretemEDI  -> reddedildi
[OK] R:ADVERSARY      Passed uretemEDI  -> reddedildi
[OK] GRAPH_WRITER     Passed uretemEDI  -> reddedildi
[OK] PROOF_CHECKER    ureteBILIR
[OK] graph katmani da kabul etti  -> S:KERNEL_CHECKED
[OK] olum mektubu YOK
```

Birinci kapı zarf (`Event.validate`, rol seması), ikinci kapı
`fold.py`'nin `KERNEL_ACTORS` kontrolü. Biri aşılırsa diğeri durdurur.

## 7. Sınırlar — dürüstçe

Bu **gerçek çekirdek doğrulamadır**, ama şunları **yapmıyor**:

1. **Model çıktısını bicimleştirmiyor.** Matematikçinin ürettiği
   metin Lean kodu değil. Aradaki `PROOF_ENGINEER` **yazılmadı**.
   Bugün doğrulanan şey: "sistem kanıtlayan kodu kanıtlıyor."
   İstediğimiz: "sistemin kendi iddiasını kanıtlaması." Bu ikisi
   karıştırılmaz ve panelde de karıştırılmıyor.

2. **`K:kernel_check_rate = 0.6` içerik oranı değil.**
   Canary seti bilinçli olarak 6 doğru / 4 yanlış içeriyor. Gerçek
   araştırmada bu oran "iddiaların ne kadarı kanıtlandı" olur ve
   yüksek olması **iyi** değil, **düşük** olması iyidir (çoğu iddia
   yanlıştır). Buradaki 0.6 yalnızca hattın çalıştığını gösterir.

3. **Süre değişken.** Tek kontrol **13–15 sn** sıcak önbellekte,
   disk önbelleği soğukken **114 sn** ölçüldü. Nedeni tahmin
   edilmedi, gözlem olarak kaydedildi.

4. **Determinizm 3/3 aynı sonuç** — ama aynı makinede. Farklı
   Lean sürümünde farklı sonuç mümkündür; `toolchain` alanında
   sürüm yazılıdır.

## 8. Komut

```
python tools/lean_check.py      # altyapi sagligi (9 test)
python tools/kernel_check.py    # canary + guven olcumu (47 test)
python panel/baslat.bat         # panelde canli izle
```

`kernel_check.py` exit kodu, `K:false_verified_rate != 0` ise
pipeline'ı durdurur.
