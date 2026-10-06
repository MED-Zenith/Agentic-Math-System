# 12 — Durum Modeli (Tek Otorite)

Makine-okunur karşılığı: `spec/statuses.json`, `spec/status_transitions.json`.

## 1. Problem

Kurguda üç ajan aynı düğümün durumunu yazıyor:

* Raporlayıcı: `VERIFIED`, `STRONGLY_SUPPORTED`, `UNVERIFIED`, `QUESTIONABLE`, `FAILED`, `DISPROVED`
* Şüpheci: `YANLIŞ`, `YETERSİZ DESTEKLENMİŞ`, `BELİRSİZ`, `ARAŞTIRILMAYA DEĞER`, `GÜÇLÜ ŞEKİLDE DESTEKLENMİŞ`
* Matematikçi: `IN_PROGRESS` … `PROOF_READY`, `VERIFIED` (ve `CTR-01`: "L1 çözüldü → VERIFIED")

Sonuç: "bu lemma ne durumda?" sorusunun cevabı zamana ve okuyan kişiye bağlıdır.
Uçtan uca denetim imkânsızdır.

## 2. Çözüm: durum bir alan değil, bir katlamadır

```
durum(düğüm) = fold(event log | düğüm)
```

* Tek yazar: `GRAPH_WRITER`.
* Ajanlar durum **yazmaz**; olay **yayınlar**.
* Katlama deterministiktir; aynı log → aynı durum.

Bu, tek başına iki şey kazandırır: tek otorite (`GAP-02`) ve replay (`GAP-13`).

## 3. Durum sözlüğü (15 durum)

| Durum | Anlamı | Terminal? |
| --- | --- | --- |
| `S:PROPOSED` | Yayınlandı, denetim geçmedi | hayır |
| `S:OPEN` | Aktif araştırma hedefi | hayır |
| `S:ATTACKED_CLEAN` | Kayıtlı kapsam uygulandı, açık bulunamadı | hayır |
| `S:FORMALIZING` | Biçimsel hedefe çevriliyor | hayır |
| `S:FORMALIZED` | Çevrildi, çekirdek henüz çalışmadı | hayır |
| `S:KERNEL_CHECKED` | **Çekirdek onayladı** | **evet**\* |
| `S:KERNEL_FAILED` | Çekirdek reddetti (yeniden yazılacak) | hayır |
| `S:REFUTED` | Sertifikalı çürütme | **evet** |
| `S:INVALIDATED` | Koşulsuz dayanağı çürütüldü — **silinmez** | **evet** |
| `S:SUPERSEDED` | Yeni sürümle değiştirildi | **evet** |
| `S:BLOCKED_ASSUMPTION` | Kabul dışı varsayıma bağlı | hayır |
| `S:UNRESOLVED` | Denetim penceresi kapandı, sonuç yok | hayır |
| `S:MALFORMED` | Biçim/bağlam hatası | **evet** |
| `S:TRIVIAL_OR_KNOWN` | Trivial veya kütüphanede zaten var | **evet** |
| `S:WITHDRAWN` | Üreten ajan geri çekti | **evet** |

\* `S:KERNEL_CHECKED` yalnızca `S:SUPERSEDED` ve `S:INVALIDATED`'a çıkabilir.

### Emekliye ayrılan sözlük

| Eski | Yerine |
| --- | --- |
| `VERIFIED` | `S:KERNEL_CHECKED` |
| `STRONGLY_SUPPORTED` | `S:ATTACKED_CLEAN` |
| `UNVERIFIED` | `S:OPEN` |
| `FAILED` / `DISPROVED` / `FAILED_AT_STEP_N` | `S:REFUTED` |
| `PROOF_READY` | `S:FORMALIZED` |
| `ACCEPTED` | `S:OPEN` |
| `PARTIAL_RESULT` | *durum değil* — aşağıya bakınız |

**`PARTIAL_RESULT` bir durum değildir.** "Problemin yarısı çözüldü" ifadesi tek bir
etiketle temsil edilemez; bu, kurgunun en sevdiği ama en tehlikeli kelimeydi. Doğru
gösterim şudur:

```
N:CLAIM (ana teorem)      → S:OPEN,  X:REQUIRES → Lemma X
N:CLAIM (Lemma X)         → S:KERNEL_CHECKED
N:RESEARCH_DIRECTION      → "Lemma X'in ana teoreme bağlanması"
```

Yani kısmi sonuç, **hangi parçanın hangi durumda olduğudur** — tek bir rozet değil.
`E:PartialResultPublished` bu paketi taşır.

## 4. Geçiş tablosu

`spec/status_transitions.json` tablosu **topaldır**: her `from` için geçerli `to` kümesi
tanımlıdır. Tablo dışı geçiş sessizce yutulmaz; `E:PolicyViolationDetected` üretilir.

Kritik geçişler:

| `from` | `to` | Tetikleyen olay |
| --- | --- | --- |
| `S:OPEN` | `S:ATTACKED_CLEAN` | `E:AttackCoverageRecorded` |
| `S:OPEN` | `S:FORMALIZING` | `E:FormalizationRequested` |
| `S:FORMALIZED` | `S:KERNEL_CHECKED` | `E:KernelCheckPassed` |
| `S:FORMALIZED` | `S:KERNEL_FAILED` | `E:KernelCheckFailed` |
| herhangi biri | `S:REFUTED` | `E:CounterexampleCertified` |
| `S:KERNEL_CHECKED` | `S:INVALIDATED` | `E:InvalidationPropagated` |

### Çelişki önceliği

1. `S:KERNEL_CHECKED` her zaman kazanır. Hiçbir olay, çekirdek onaylı bir iddiayı
   `S:REFUTED` yapamaz.
2. `S:REFUTED` sertifikasız oluşamaz.
3. Eşit öncelikli çelişki → `E:EventConflictDetected` + dead-letter + auditor uyarısı.

## 5. Zorunlu ön koşullar (transition guard'ları)

| Geçiş | Ön koşul |
| --- | --- |
| → `S:ATTACKED_CLEAN` | `attack_coverage` kaydı var **ve** zorunlu sınıflar dolu (`INV-10`) |
| → `S:KERNEL_CHECKED` | olay kaynağı `PROOF_CHECKER` (`INV-01`) |
| → `S:REFUTED` | kanıt `N:COUNTEREXAMPLE` veya `N:REFUTATION` ve o düğüm `S:KERNEL_CHECKED` (`INV-02`) |
| → `S:INVALIDATED` | yayılım yalnızca `X:REQUIRES` kenarı üzerinden |
| → `S:TRIVIAL_OR_KNOWN` | `N:THEOREM_USE` ile kütüphane eşleşmesi gösterilmiş |

## 6. Neden bu kadar katı bir tablo?

Çünkü "iyi niyetli" belirsizlik, uzun ölçümlü bir araştırma sisteminde en pahalı
hatadır. Sözlük ne kadar gevşekse, sistemin ürettiği her cümle o kadar az anlam
taşır. Bu tablo biraz fazlalık gibi görünebilir; ama 14 duruma indirgemiş bir sistemin
`K:kernel_check_rate` metriği ölçülebilir hâle gelir. Metrik yoksa iyileştirme de yoktur.
