# 10 — Research Graph: Şema ve Yazma Kuralları

Makine-okunur karşılığı: `spec/graph_schema.json`, `spec/provenance.json`.

## 1. Graph bir görünümdür, event log ise gerçektir

```
  event log (append-only, tek doğruluk kaynağı)
            │
            │  deterministik katlama (fold)
            ▼
  Research Graph (materialized view)  ──► sorgu / raporlama
```

Bu, tek başına bir "mimari tercih" değil, bir **dayanıklılık kararıdır**: graph bozulursa
event log'dan yeniden üretilir. Worker çöker, Raporlayıcı çöker, ağ kopar — durum kaybolmaz.

## 2. Kuram bağlamı (N:CONTEXT) — anlamsal kaybın kapatılması

Bir ispat adımı, kendi başına bir dize değildir. `A |- B` ancak bir ortamda anlamlıdır.
Bu yüzden **her iddia bir bağlama bağlanır:**

```json
{
  "id": "N:CONTEXT:9f2a…",            // içerik adresli: context_hash
  "theory": "ZFC + Complex + Mathlib/analysis",
  "axioms": ["ZFC"],
  "definitions": ["N:CLAIM:7c1e (zeta)"],
  "notation": {"H": "…", "T": "…"},
  "library_refs": ["mathlib#MeasureTheory"],
  "context_hash": "sha256:…"
}
```

Kurallar:

* Aynı bağlam = aynı içerik adresi. Bağlam değişiyorsa yeni bir `N:CONTEXT` doğar; eskisi
  de kalır (silinmez, `INV-05`).
* **Karşılaştırılabilirlik kuralı:** iki iddiayı birbirine karşı koyabilmek için
  bağlamları eşleşmeli ya da aralarında açık bir zayıflatma ilişkisi (`X:DERIVES_FROM`
  + `N:CLAIM(kind=equivalence)`) bulunmalıdır.
* "Aynı problem" tanımı bağlamsızdır. Bağlam olmadan "aynı problem" tespiti yapılamaz.

## 3. Düğüm tipleri

| Tip | Ne zaman | Kritik alan |
| --- | --- | --- |
| `N:PROBLEM` | Üst problem | `formal_statement` (varsa) |
| `N:CONTEXT` | Kuram anlık görüntüsü | `context_hash` |
| `N:CLAIM` | `kind`: hypothesis, lemma, theorem, equivalence, definition, conjecture | `statement`, `context_ref` |
| `N:PROOF` | Bir iddiaya yönelik deneme paketi | `version`, `strategy`, `target` |
| `N:PROOF_STEP` | Tek gerekçe adımı | `premise`, `conclusion`, `justification`, `justification_kind` |
| `N:COUNTEREXAMPLE` | İddiayı bozan nesne | `certificate`, `certificate_kind` — zorunlu |
| `N:THEOREM_USE` | Dışarıdan kullanılan sonuç | `trust_tier`, `hypotheses` — zorunlu |
| `N:EXPERIMENT` | Hesaplamalı çıktı | `seed`, `limitations` — zorunlu |
| `N:SOURCE` | Erişilen kaynak | `tier`, `content_hash` |
| `N:ATTACK` | Tek saldırı denemesi | `attack_class`, `surface` — zorunlu |
| `N:FAILURE` | Başarısız yolun nedeni | `root_cause` |
| `N:REFUTATION` | "P yanlıştır" iddiası | `evidence_ref` — zorunlu |
| `N:ARTIFACT` | Lean paketi, log, sertifika, script | `hash`, `toolchain` |
| `N:LIBRARY_ENTRY` | Yeniden kullanıma çıkarılmış çekirdek onaylı sonuç | `reuse_count` |
| `N:RESEARCH_DIRECTION` | Yeni araştırma noktası | `next_question` |
| `N:FAILURE_PATTERN` | Genellenmiş ders | `detector` |

## 4. Kenarlar: ne kenar, ne iddia

Bu ayrım kurgunun en sık yapılan hatasını kapatır. **Gerekçe gerektiren her ilişki bir
iddia (düğüm) olmalıdır; kenar yalnızca yapısal/kitap defteri niteliğindeki ilişkiyi taşır.**

| Kenar | Anlamı | Gerekçe mi? | INVALIDATED yayar mı? |
| --- | --- | --- | --- |
| `X:DERIVES_FROM` | Adım ondan türedi | evet | hayır |
| `X:REQUIRES` | **Koşulsuz** bağımlılık | evet | **evet** |
| `X:ASSUMES` | **Koşullu** varsayım | evet | hayır |
| `X:APPLIES` | Adım bir teoremi uyguladı | evet | hayır |
| `X:REFUTES` | Sertifikalı çürütme | evet | hayır |
| `X:ATTACKS` | Saldırı → hedef | hayır | hayır |
| `X:RESPONDS_TO` | Açık/onarım → saldırı | hayır | hayır |
| `X:SUPERSEDES` | Yeni sürüm eskisini değiştirdi | hayır | hayır |
| `X:FORMALIZED_AS` | Doğal dil ↔ biçimsel paket | hayır | hayır |
| `X:INVALIDATES` | Türetilmiş geçersiz kılma (hızlı sorgu) | hayır | hayır |

**Kenar olmaktan çıkarılanlar** (`spec/graph_schema.json → demoted_edges`):

```
EQUIVALENT_TO  →  N:CLAIM(kind=equivalence) + çift yönlü X:DERIVES_FROM
SUPPORTS       →  N:CLAIM(kind=conjecture) + X:REQUIRES
CONTRADICTS    →  N:CLAIM + X:REFUTES  (sertifika zorunlu)
GENERALIZES    →  N:CLAIM + X:DERIVES_FROM
DISPROVES      →  X:REFUTES
```

Gerekçe: `EQUIVALENT_TO` bir kenardırsa, ispatlanmamış bir eşdeğerlik veri modeli
seviyesinde doğru kılınır. Sistem sonra o kenara güvenir. Eşdeğerliğin **kendisi bir
iddiadır** ve kanıtlanmalıdır.

### `X:REQUIRES` ile `X:ASSUMES` ayrımı (en kritik ayrım)

* `X:REQUIRES`: "Bu adım, şunun doğruluğu olmadan yürümez." Dayanak çürütülürse
  bu düğüm `S:INVALIDATED` olur.
* `X:ASSUMES`: "Bu adım şu koşul altında yürür." Dayanak çürütülse bile adım geçerli
  kalır — çünkü zaten koşullu olarak ifade edilmiştir.

Bu ayrım olmadan rollback ya hiçbir şeyi geçersiz kılar (aşırı) ya da hiçbir şeyi
geçersiz kılmaz (yetersiz). İkisi de sistemin kırılma noktasıdır.

## 5. Gerekçe DAG'ı ve döngü politikası

* DAG kısıtı **yalnızca** `justification = true` kenarlarının alt çizgesinde uygulanır.
* Yazma anında: **yerel** bağlam denetimi (sembol çözümleme, tip/niceleyici, kullanım
  kapsamı). Global döngü taraması yazma yolunda **çalıştırılmaz** — ölçeklenmez.
* Global tarama `PROOF_AUDITOR` tarafından periyodik yapılır, ihlal
  `E:CircularReasoningDetected` olarak yayınlanır.
* **Yanlış pozitif kuralı (`INV-18`):** ham döngü hata değildir. Yapısal türev
  (`P(n) → P(n-1) → P(0)`) ve sabit nokta ("T eşdeğer S(T)'dir") gerçek matematiktir.
  Bunlar `justification_kind = structural_induction` / `equivalence_fixpoint` ile
  ayrı bir sema ile temsil edilir; indirgemenin iyi kurulmuşluğu (well-founded ölçü)
  ayrıca denetlenir. Yalnızca **gerekçe döngüsü** hata sayılır.

## 6. Çürütme ve geri alma: budama yok

Kurgunuzdaki hata buradaydı: `L3 → L4` kırılırsa `L3, L4, L5` "budulur". Bu,
flywheel'in negatif izlerini yok eder.

Doğru davranış:

```
L1 ──X:REQUIRES──> L2 ──X:REQUIRES──> L3 ──X:REQUIRES──> L4 ──> L5
                     ↑                  ↑                  ↑
                     |                  |                  |
   (geçerli kalır)  rollback noktası  S:REFUTED (korunur)  S:INVALIDATED (korunur)
```

1. Kırılma bulunan düğüm: `S:REFUTED` + gerekçe kaydı (neden, hangi koşul ihlal edildi).
2. `S:REFUTED` yayılan kenar kümesi (tüm soy kapallığı) hesaplanır.
3. Her düğüm `S:INVALIDATED` + `X:INVALIDATES` (kaynak kenar `X:REQUIRES`'tir) alır ve
   **aktif cepheden çıkar**.
4. Hiçbir şey silinmez. `refuted` alt çizgesi kalıcıdır, sorgulanabilir, eğitim verisidir.
5. Matematikçi `L2`'den yeni bir dal üretmeye yönlendirilir.

`S:KERNEL_CHECKED` bir düğüm geçersiz kılınabilir mi? Evet — ancak **yalnızca** dayandığı
koşulsuz bağımlılık çürütülürse. Böyle bir durumda `N:CLAIM` çürütmeyle değil, açık bir
koşul kaybıyla işaretlenir ve çekirdek onayı tarihsel bir kayıt olarak korunur.

## 7. Provenance zorunluluğu

Her olay ve her iddia düğümü kaynağını taşır: model ailesi, sıcaklık, seed, prompt hash'i,
araç zinciri, olay kimliği, doğurucu olay. Eksik provenance ile yazılan düğüm **reddedilir**
(`INV-13`). Bu bir ajan değil, şema zorunluluğudur — modelin hatırlamasına güvenilmez.

Bicimsel paketlerde ayrıca zorunlu: Lean sürümü, mathlib commit'i, kernel log hash'i,
build komutu, yeniden üretim komutu. Üç ay sonra "bunu kim üretti, hangi sürümle doğrulandı"
sorusu cevaplanabilmelidir.
