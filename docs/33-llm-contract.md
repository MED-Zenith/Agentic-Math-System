# 33 — LLM Sözleşmesi: Sistemi Modele Uygun Hâle Getirmek

Makine-okunur: `spec/llm_contract.json`. Uygulama: `src/reinmann/core/`,
`src/reinmann/llm/`. Test: `tools/contract_check.py` (17 test).

Bu doküman, modelin **ne konuştuğunu** değil, **sistemin onu nasıl dinlediğini**
tanımlar. İkisi farklı katmanlardır.

## 1. Temel ilke

```
  Model ham cıktı üretir. Ham çıktı bir veri yapısı DEĞİLDİR.
  Ayrıştırma → parse → şema denetimi zincirinden geçmeden
  hiçbir yere yazılmaz.                                   (INV-29)
```

Bu, `INV-01`'in (kanıtı yalnız çekirdek onaylar) çıktı katmanındaki karşılığıdır:
modelin ürettiği şey, doğrulanana kadar şüphelidir.

**Ana yapıya dokunulmadı.** `spec/llm_contract.json → must_not_change` dört maddeyi
kaydeder:

| Dokunulmayan | Neden |
| --- | --- |
| Rol ayrımı (`permissions.json`) | Bu katman roller arasında değil, modelin etrafında |
| Durum modeli (`statuses.json`) | Çıktı katlaması değil, **olay** üretir |
| `PROOF_CHECKER` tekliği (`INV-01`) | JSON şeması doğrulamayı **taşımaz** |
| Olay sözleşmesi (`event_contract.json`) | Bu katman onun **altında** çalışır |

## 2. Ayrıştırma zinciri — sıra önemlidir

```
1. strip_think     ← <think>...</think> soy
2. strip_fence     ← ```json ... ``` soy
3. extract_object  ← ilk { ile son } arası
4. parse           ← json.loads
5. validate_schema ← zorunlu alan + tip
6. record_metrics
```

**Sıra neden önemli?** Aklın yürütme metni JSON içinde `{` barındırabilir. Önce
düşünce soyulmazsa, ilk `{` yanlış yerden bulunur.

İki düşünce durumu vardır:

| Durum | Örnek | Çözüm |
| --- | --- | --- |
| Tam etiket | `<think>…</think>\n{…}` | Aradaki her şey atılır |
| **Kapanmamış** | `…\nWe output:\n{…}` | `rfind` ile son etiketten sonrası alınır |

İkinci durum modelin token bütçesi bitmeden etiketi kapatmamasından olur. O zaman
çıktı zaten `TRUNCATED` sayılır; ayrıştırıcı yine de en sağlam bölümü döndürür.

## 3. Kesilme, model hatası değildir

Ölçüldü: `math-v3` ile **900 token bütçe yetmedi.** Model JSON'a ulaşmadan önce
uzun bir planlama akışı üretiyor ("Let's parse the schema: type is probably…").

İlk hatamız burada: bunu **"model JSON üretemiyor"** sandık. Oysa model doğru
üretiyor, sadece bütçeye sığmıyordu. Üç düzeltme:

1. **Durum ayrımı.** `TRUNCATED` ayrı bir durum; `SCHEMA_INVALID`dan farklı.
   `TRUNCATED` modeli **cezalandırmaz** (`INV-30`).
2. **Otomatik bütçe tırmanışı.** `ollama.py` ilk deneme kesilirse bütçeyi 2×
   yapıp bir kez daha dener (tavan 2000). Kesip atmak bilgi kaybıdır.
3. **Rol prompt'u.** Tam bir çalışılmış örnek (`one-shot`) eklendi.

Sonuç: **"butce 900→1800 ile tamamlandi"** — model 4 adım, 2 varsayım üretti.

| | Değer |
| --- | --- |
| Bütçesiz/hatasız | 4 adım, 2 varsayım, `OK` |

## 4. Şema doğrulama — varsayılan doldurulmaz

```json
{"type": "object", "required": ["type","role","claim","assumptions","steps"]}
```

Eksik alan geldiğinde sistem **reddeder**, `null` veya boş dizi koymaz:

```
eksik: claim, assumptions, steps  →  SCHEMA_INVALID  →  RETRY
```

Gerekçe: varsayılan doldurmak, eksik kanıtı üretmektir. Roller eksik alanla
çalışırsa eksik olduğunu bilmez.

İki tuzak yakalandı ve test edildi:

| Tuzak | Sonuç |
| --- | --- |
| `bool` Python'da `int`'tir | `steps[0].n = True` reddedildi |
| Desteklenmeyen anahtar (`allOf`) | **Hata değil, uyarı** — doğrulama sürer |

Desteklenmeyen anahtarı hata saymak, yeni şema alanları sessizce reddetmek
demektir. Bu yüzden ayrı `SchemaWarning` kanalı var.

## 5. Dil kararı (İngilizce) (`INV-32`)

Model bir İngilizce base fine-tune. Türkçe istemde cevabı önce İngilizce'ye
çeviriyor. Bu üç sorun doğurur:

1. Token israfı (her turda çeviri katmanı)
2. Epistemik gürültü — model çeviride hata yaparsa **iddia** bozulur
3. `K:false_verified_rate` mantığını zeder: "çeviri doğru mu" diye ayrı denetim gerekir

> Model dilinde konuşmak, modelin çeviri yapmasından **daha güvenlidir.**

Raporlar ve insan incelemesi Türkçe kalabilir — bu katman modelle konuşmaz.

## 6. Retry geri bildirimi

```python
retry = req.with_feedback("missing required fields", attempts=1)
```

Hata kısa bir döngü hâlinde modele geri verilir. **Sonsuz döngü olmaz:** model
aynı hatayı tekrarlarsa bu kendisi bir bulgudur ve döngü kapanır.

Ölçülen: `ilk 0 alan → retry 2 alan (iyileşme)`.

## 7. Bütçe tablosu alt sınırdır

`llm/roles.yaml` her role farklı `num_predict` verir:

| Rol | Bütçe | Gerekçe |
| --- | --- | --- |
| `R:MATHEMATICIAN` | 900 | adım + gerekçe |
| `R:PROOF_ENGINEER` | 500 | Lean kodu kısa ama tekrarlı |
| `R:ADVERSARY` | 700 | saldırı raporu |
| `R:VERIFIER` | 1200 | paket, en uzun çıktı |
| `R:EXPERIMENTALIST` | — | model kullanmaz (CPU) |

**Bunlar alt sınırdır, gerçek değer değildir.** Gerçek değer ölçümle bulunur
(`K:truncation_rate`) ve spec'e yazılır. Kesin sayı elle uydurulmaz.

Prefill/decode oranı 50:1 olduğu için uzun sistem mesajı (one-shot örnek)
üretimi hızlandırır, prefill maliyeti ekler — bu takas genelde **kazançlıdır.**

## 8. Token bütçesi modelden büyük olmalı

Bu biraz ters görünür ama ölçüm böyle: modelin "hangi şemayı uygulayacağım"
diye uzun bir planlama akışı var. Aynı sebeple `T7` (zonlama sayacı) İngilizce
çalışır — model kendi dilinde düşünür.

## 9. Ölçüm: bu katmanın kendi metrikleri

Ayrıştırma katmanı da görünür olmalı — yoksa "çıktı bozuk" sektisi sessiz kalır:

| Metrik | Tanım | Neden |
| --- | --- | --- |
| `K:truncation_rate` | Bütçe dolduğu için kırpılan çıktı oranı | **Rol başına gerçek token bütçesini ölçer.** Bütçe tablosu alt sınırdır; gerçek değer buradan gelir |
| `K:schema_reject_rate` | İlk denemede şemaya uymayan oran | Yüksekse **şema/prompt tasarımı** kötüdür, model değil |
| `K:think_block_rate` | Çıktıda `<think>` bulunan oran | 0 değilse ayrıştırıcı zorunludur |

Hedef: `K:truncation_rate` ≤ 0.05. Kesilme modeli değil **sistem ayarını**
gösterir; bu yüzden `S:REFUTED` gibi bir durum değil, olay metriğidir.

## 10. İki yeni değişmez

| Kimlik | Kural |
| --- | --- |
| `INV-29` | Ham çıktı hiçbir zaman doğrudan kullanılmaz; extract + parse + şema geçmeli |
| `INV-30` | Bozuk/yarım çıktı sessizce toparlanmaz; `TRUNCATED` model hatası **değildir**, bütçe büyür |
| `INV-31` | `<think>` bloğu grafiğe/olaya/rapora **yazılmaz** — yalnız ayrıştırma girdisi |
| `INV-32` | Model dili İngilizcedir; tüm prompt'lar ve SFT verisi İngilizce |

`INV-29` ve `INV-31` testlerle zorlanır: `contract_check` T1 (ayrıştırma) ve
T1a/T1b (`<think>` soyma) bu iki kuralın uygulamasıdır.

## 11. Test kapsamı — neyi doğrulamıyor

`contract_check.py` 17 test:

| Takım | Test | Kapsam |
| --- | --- | --- |
| T1 | ayrıştırma (4) | `<think>`, fence, düz JSON, prose reddi |
| T2 | şema (4) | eksik alan, yanlış tip, bool tuzağı, uyarı |
| T3 | kesilme (2) | `length` ile kesilme, kesilme tahmini |
| T5 | registry (2) | rol çözümleme, bütçe/yüzey çeşitliliği |
| T4/T6/T7 | canlı (5) | gerçek model: şema, `<think>`, retry, bütçe, zonlama |

**Doğrulamayan:**

| Konu | Nerede |
| --- | --- |
| Matematiksel yetenek | `tools/probe.py` |
| **Kernel-check** | Lean kurulu değil — `GAP-38` |
| Sistem ilerlemesi | Sistem henüz kurulmadı |

> Son hatırlatma: bu katman modelin **biçim** sözleşmesini doğrular, modelin
> **matematiksel** iddiasını değil. İkisi karıştırılamaz — bizim en sık yaptığımız
> hata tam olarak bu oldu.
