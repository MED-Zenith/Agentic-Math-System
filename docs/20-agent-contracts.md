# 20 — Ajan Sözleşmeleri (Düzeltilmiş + Genişletilmiş)

Bu dosya, paylaşılan dokuz rol spesifikasyonuna **yapılan değişikliklerin** kaydıdır.
Değiştirilmeyen her madde geçerlidir; burada yalnızca müdahale edilen yerler anlatılır.
Rol listesi: `spec/roles.json`. İzinler: `spec/permissions.json`.

---

## 0. Bağlam protokolü (tüm roller için, yeni)

Ajanın bağlamı bir konuşma geçmişi değil, bir **manifesttir**:

```
  Ajan çalışma alanı (görev ömürlü, özel, grafik dışı)
    ├── CALISMA.md          ← ajanın kendi not defteri
    ├── ADIMLAR/            ← adım adım çalışma dosyaları
    ├── IDDIA.md            ← üretilen iddia taslakları
    └── KAPSAM.md           ← saldırı kapsam kaydı
  + baglam bütçesi: yalnızca manifest + özet + son N adım
```

* Ara durum global grafiğe **yayınlanmadan** girmez (`INV-11`).
* Uzun bağlam gerekirse ajan diske yazar, bağlamda yalnızca işaretçi durur (`INV-12`).
  6×T4 (16 GB) ile 100k+ bağlam modeli yerelde çalıştırılamaz; bu bir kısıt değil,
  mimariyi doğru yönlendiren bir zorunluluktur.
* Yayınlanan olay **gerekçeyi de taşır** (`: ...` gerekçesi). Saldırgan, düşünülmüş
  niyeti değil, bildirilen gerekçeyi saldırır — ama gerekçe de kanıt nesnesidir.

---

## 1. R:ORCHESTRATOR — tanrı-nesnesi olarak çözüldü (`GAP-21`)

Orijinal spec 41 bölümde tek bir ajan olarak her şeyi yapıyordu: kaynak, politika,
kapı, sağlık, tekrar, kilitlenme. Bu hem SPOF hem de test edilemez bir bileşendir.

| Sorumluluk | Yeni sahibi |
| --- | --- |
| Önceliklendirme, tekrar, kilitlenme, escalation kararı | `POLICY_ENGINE` (saf fonksiyon) |
| Worker dağıtımı, lease, ölçekleme, lane bakiyeleri | `RESOURCE_SCHEDULER` |
| Dış ağ erişimi, güven katmanı | `SOURCE_GATE` |
| Global DAG taraması, politika ihlali, kırılma tespiti | `PROOF_AUDITOR` |
| Çekirdek doğrulama | `PROOF_CHECKER` |
| Metrikler, alarm, canary ölçümü | `METRICS_COLLECTOR` |

`R:ORCHESTRATOR` artık yalnızca **hedef belirler** ve kaynak tahsis kararını onaylar;
kararların gerekçesini `E:PolicyDecisionRecorded` ile yazar, böylece replay edilebilir
hâle gelir. 39. bölümdeki "matematiksel karar verme" yasağı korunur ve güçlendirilmiştir:
Orkestratör artık matematiksel yargıya varamaz, yalnızca **operasyonel** yargıya varabilir.

## 2. R:REPORTER — yazma yetkisi geri alındı (`CTR-03`)

Doğrulayıcı'nın 10. bölümü "Raporlayıcı sonucu araştırma grafiğine ekler" diyordu; bu
ana mimarinin salt-okunurluk değişmezini deliyordu.

* Raporlayıcı **hiçbir `N:*` düğümü yazamaz.** Okur, özetler, `E:TaskCreated` üretir.
* Yazma yolu `GRAPH_WRITER`'dır (`INV-04`).
* Raporlayıcının ürettiği "durum etiketi" önerileri `E:NodeStatusChanged` **önerisi**
  olarak işaretlenir; kararı grafik katlaması verir.
* Duplicate tespiti artık LLM yargısına değil, `approach_fingerprint`'e dayanır (§30).
* "Aynı problem ≠ aynı araştırma" kuralı korunur ve sayısallaştırılır.

## 3. `R:RESEARCHER` — güven katmanları eklendi (`GAP-10`)

Kaynak erişimi iki kademeye ayrıldı:

| Katman | Ne | Kullanım |
| --- | --- | --- |
| T0 | mathlib, AFP, hakemli kitap/makale (kurumsal) | **Doğrudan kullanılabilir** |
| T1 | Denetimli kaynak, teorem düzeyinde alıntı doğrulandı | Doğrulanmış kabul |
| T2 | arXiv/preprint/blog/forum, web | **Yalnızca ipucu.** Hiçbir iddia doğrudan kullanılamaz; yeniden kanıtlanmalı. |

* T2'den gelen hiçbir `N:THEOREM_USE` yaratılamaz; en fazla `N:RESEARCH_DIRECTION` doğar.
* İndirilen içerik kod olarak çalıştırılamaz (`INV-16`).
* Başarısızlık madenciliği korunur, çıktısı `E:FailurePatternDerived` olur.

## 4. `R:HYPOTHESIS_GENERATOR` — ön kontrol eklendi (`GAP-05`)

Pahalı Şüpheci şeridine gitmeden önce üç ucuz kontrol kendi içinde:

1. İfade edilebilir mi? (tanımsız sembol, çelişkili niceleyici → `S:MALFORMED`)
2. Zaten bilinen bir sonuç mu? (kütüphane eşleşmesi → `S:TRIVIAL_OR_KNOWN`)
3. Daha önce üretilmiş ve reddedilmiş mi? (soy hattı kontrolü)

Bu üçü, Şüpheci önündeki gereksiz iş yükünü keser. Reddi itiraz hakkı (aşağıya bakınız).

## 5. `R:SKEPTIC` — iki şerit + itiraz yolu (`GAP-05`, `CTR-04`)

Orijinal tek kapı ("ACCEPTED olmadan Matematikçi'ye aktarılmaz") keşif darboğazıdır.
Şüpheci hem yanlış kabul edip sahte ispat ürettirir hem de yanlış reddedip en iyi fikri
sessizce öldürür. Bu, tek kapılı bir tasarımın kaçınılmaz sonucudur.

```
 Hipotez
   │
   ├─► ŞERİT A (ucuz, otomatik olabilir): ÖLÜMCÜL SINIF FİLTRESİ
   │      • bilinen-yanlış • döngüsel • trivial • kütüphanede var
   │      • biçimsel olarak ifade edilemiyor • daha önce sertifikalı çürütülmüş
   │      Sonuç: GEÇ → doğrudan biçimsel adım adım denetime (§40)
   │      Sonuç: RED → §5 itiraz yolu
   │
   └─► ŞERİT B (pahalı, LLM + kaynak denetimi): ARAŞTIRMA DEĞERİ DENETİMİ
          Sonuç: ARAŞTIRILMAYA DEĞER / YETERSİZ DESTEK / YANLIŞ / BELİRSİZ
```

Kural değişiklikleri:

* "Araştırılmaya değer" hipotez **Matematikçi'ye girmez**; doğrudan biçimsel denetim
  hattına girer. Bu, keşifle kanıt arasındaki ayrımı korur, ama ölümcül hataları
  pahalı aşamalara taşımaz.
* **İtiraz hakkı:** reddedilen bir hipotez, Hipotez Üretici tarafından **bir kez**, yeni
  ve maddi bir argümanla temyize alınabilir. Sonsuz itiraz yolu yoktur (aksi hâlde
  geri-çelişki döngüsü); itiraz sayısı hipotez düğümünde sayılır.
* **Kabul oranı telemetrisi:** her soy hattı (lineage) için kabul/red oranı izlenir.
  Bir soy hattında red oranı %90'ın üzerindeyse bu, hipotezlerin değil **o yaklaşımın**
  başarısız olduğunun sinyalidir; politika yaklaşımı kapatır, Şüpheciyi cezalandırmaz.
* Deneyselci kanalı daraltıldı: yalnızca `REPRODUCTION_AUDIT` (`CTR-04`).
* Şüpheci'nin çoklu durum bildirimi korunur, ancak bunlar **node durumu değil**, Şüpheci
  görüşüdür. Düğüm durumunu yalnızca katlama yazar (§12).

## 6. `R:MATHEMATICIAN` — en kritik düzeltme (`CTR-01`, `GAP-04`)

8. bölümdeki **"L1 çözüldüğünde L1 = VERIFIED"** cümlesi kurgunun en tehlikeli
hatasıydı: Matematikçi kendi çıktısını doğrulanmış ilan ediyor, Doğrulayıcı'nın var
olma nedenini ortadan kaldırıyor.

| Durum | Durum |
| --- | --- |
| Matematikçi `S:KERNEL_CHECKED` yazabilir mi? | **Hayır, hiçbir koşulda.** |
| Matematikçi'nin ulaşabileceği en yüksek durum | `S:FORMALIZED` |
| 26. bölmedeki `VERIFIED` maddesi | Emekliye ayrıldı → `spec/statuses.json → retired_vocabulary` |

Ek zorunluluklar:

* **Biçimsel kapı:** Her `N:PROOF_STEP`, `R:PROOF_ENGINEER` tarafından biçimsel
  denetime sokulmadan `S:OPEN`'dan çıkamaz. Matematikçi "adımımı teslim ediyorum" der,
  kanıt mü (`§40`).
* **Varsayım beyanı zorunlu:** her adım hangi `N:CLAIM`'e `X:REQUIRES` / `X:ASSUMES`
  ile dayandığını açıkça bildirir. Beyan edilmeyen dayanak = gizli varsayım = saldırı
  bulgusu.
* **Teorem kullanımı:** "bilinen bir teoremdir" ifadesi yasak. `N:THEOREM_USE` düğümü
  tam ifade + kabul koşulları + güven katmanı taşımak zorundadır.
* **Başarısızlık kaydı:** `N:FAILURE` silinmez; `root_cause` zorunludur. Aynı hatayı
  tekrarlamak, kayıtta var olan bir hatayı tekrarlamak demektir.
* **Rapor alanı düzeltmesi:** 27. bölmedeki `"confidence": "…"` alanı kaldırıldı
  (`CTR-08`, `INV-14`). Yerine `coverage`, `limitations`, `evidence_kind` zorunlu.

## 7. `R:ADVERSARY` — dilsel değil, kapsamlı (`GAP-06`, `CTR-12`)

En yüksek getirili değişiklik. LLM üretimi ispatlardaki hataların büyük kısmı
**yereldir** ve bir elaboratör bunları dil modelinden daha iyi yakalar.

* Zorunlu mekanik yüzeyler (bedava, otomatik): kapsam, tip, kabul koşulu, tanım açılımı,
  kütüphane çelişkisi → `spec/attack_taxonomy.json` (`A:*`).
* En az bir deterministik sınıf başarıyla uygulanmadan `S:ATTACKED_CLEAN` **yazılamaz**
  (`INV-10`).
* **Kapsam kaydı zorunlu:** hangi sınıflar, hangi yüzey, hangi sonuç. Kayıt yoksa
  kapsam yüzdesi 0 sayılır. "İncelenmedi" ile "incelendi" arasındaki fark teknik hâle gelir.
* Kapsam kaydı, saldırganın kendi beyanı değil `PROOF_AUDITOR` tarafından yeniden
  denetlenir.
* **Sertifikalı karşı örnek:** Deneyselci'nin bulduğu `COUNTEREXAMPLE_CANDIDATE`,
  `PROOF_CHECKER` onayı olmadan hiçbir yere giremez (`INV-02`).
* **Bağımsızlık:** Aynı model ailesiyle yapılan saldırı "bağımsız kontrol" sayılmaz.
  Bağımsızlık **yüzeye** göre tanımlanır: farklı yüzey = bağımsız, aynı yüzey = örtüşme.
  (Aynı anda iki ajanın "bir şeyi doğru bulması" **kanıt değildir**, `spec/metrics.json
  → anti_vanity`.)
* 19. bölümdeki "bulamadım ≠ doğru" kuralı korunur ve sistemin tek gerçek doğruluk
  kaynağıyla (`§40`) çelişmez hâle getirilir: Karşıtçı zaten hiçbir zaman "doğru" diyemez.

## 8. `R:EXPERIMENTALIST` — sertifika kademesi eklendi (`CTR-09`)

* Kendi inisiyatifiyle deney başlatmaz (korunur, `INV-15`).
* Her deney isteği `seed`, `domain`, `budget`, `toolchain` taşımak zorundadır; seed'siz
  deney deney sayılmaz.
* Çıktı iki kademelidir: **gözlem** (veri) ve **yorum** (şüphe). İkisi ayrı alanlardır
  ve yorum otomatik olarak hipoteze dönüştürülmez.
* **Sertifika üretmez**, sertifika adayı üretir. Deneyselci "karşı örnek bulunamadı"
  diyebilir, "karşı örnek yoktur" diyemez.
* Bütçe ve iptal: her deney görevine `budget` (GPU-saat, duvar saati) ve iptal
  kanalı eklenir; Deneyselci sonsuza kadar çalışan bir görev tutamaz.
* V.I.P'ye yeni rol: R:VERIFIER'dan hedefli karşı örnek isteği artık serbesttir
  (`CTR-11`), dönüş yalnızca Verifier'a yapılır.

## 9. `R:VERIFIER` — "daha büyük Karşıtçı" değil, farklı bir nesne (`CTR-02`, `GAP-01`)

19. bölümdeki "Doğrulayıcı Karşıtçının daha büyük versiyonu değildir" cümlesi doğru
teknolojiyi tarif ediyordu ama sistemde bu "farklılık" tanımlı değildi. Şimdi:

* Doğrulayıcının çıktısı bir **paket**tir, bir rozet değil:

```
  Doğrulayıcı paketi =
      S:KERNEL_CHECKED  iddialar  (somut, doğrulanmış)
    + S:REFUTED iddialar      (sertifikalı)
    + S:OPEN kalan iddialar    (ne kanıtlandı ne çürütüldü)
    + N:RESEARCH_DIRECTION     (buradan devam noktası)
```

* `FULL_SOLUTION_CANDIDATE` = **çekirdek onaylı paket**. 14. bölümdeki "yeniden
  Matematikçi/Karşıtçı/insan incelemesinden geçmeli" cümlesi döngüyü kapatmıyordu;
  yerine: paket **çıktı olarak dağıtılır**, sistem yeni bir hattan devam eder
  (`CTR-02`).
* Doğrulayıcı da `S:KERNEL_CHECKED` **yazamaz**; yalnızca `PROOF_CHECKER` yazabilir.
  Doğrulayıcı bu olayı **isteyebilir** ve sonucunu okur.
* 3. bölümdeki öncelikli dondurma kaldırıldı: Doğrulayıcı **ek** kapasite alır, mevcut
  işi kesmez (`INV-19`, `CTR-10`). Kesintisiz çalışan ucuz denetim (Tier-0) her zaman ayakta kalır.
* 8. bölümdeki "ara sonuç kurtarma" korunur, ancak `PARTIAL_RESULT` bir etiket değil,
  yukarıdaki paketin bir parçasıdır (§12).
* 12. bölümdeki rollback "budulur" yerine `S:INVALIDATED` yayılımıdır (`CTR-05`).

## 10. `R:PROOF_ENGINEER` — yeni rol (`GAP-04`, `GAP-11`)

Kurguda formalizasyon yalnızca `FULL_SOLUTION_CANDIDATE` aşamasında, kuyrukta bir
"aşama" olarak vardı. Oysa gerçek çıktı büyük olasılıkla kısmi sonuçtur ve en değerli,
en yeni, en makine-doğrulanabilir olan da odur.

Görevi:

1. Doğal dil ispat adımını Lean/Isabelle paketine çevirir.
2. `E:KernelCheckRequested` yayar; çekirdeğin hata mesajını hedefli onarım döngüsüne
   çevirir. **Elaboratörün hata mesajı, adversarial prompt'tan daha güçlü bir sinirdir.**
3. Adım bazında zorunlu kapı: adım biçimsel denetimden geçmeden `S:OPEN`'dan çıkmaz.
4. Kütüphane inşası: `N:LIBRARY_ENTRY` üretir, tekrar kullanılabilir çekirdek onaylı
   lemmaları çıkarır.
5. Biçimsel sürüm yönetimi: Lean/mathlib sürümünü provenance'ye yazar.

Zamanlama: Matematikçi → Karşıtçı döngüsüne **gömülü**, paralel değil sıralı. Karşıtçı,
elaboratörün işaret ettiği hataları da hedefler; böylece iki ajan aynı hatayı iki kez
arar.

## 11. `R:LIBRARY_CURATOR` — yeni rol (`GAP-11`)

Bugünkü kurguda her problem sıfırdan başlar. Oysa matematikte kazanılan şey çoğunlukla
**metot transferidir** ve en pahalı varlık üretilen lemma'lar değil, **biriken kütüphanedir.**

Görevi:

1. Grafigi madencilik eder: `N:FAILURE` örüntülerinden `N:FAILURE_PATTERN` çıkarır
   (aynı hataya düşmemek için dedektör + önleme kontrolü).
2. Çekirdek onaylı sonuçları `N:LIBRARY_ENTRY` olarak promote eder; hangi problemlerde
   yeniden kullanılabileceğini not eder.
3. Toolbox dağıtır: Matematikçi, Hipotez Üretici, Araştırmacı'ya "şu araç şu işe yarar".
4. Eğitim verisi onayı: yalnızca `INV-21`'i sağlayan çiftleri `E:TrainingExamplePromoted`
   ile işaretler.
5. Başarısız yaklaşımların *neden* çöktüğünü genelleştirir (kurgunun "başarısız olmayan
   tek ajan" ihtiyacı).

Bu rol olmadan sistem, tek bir hedef üzerinde sonsuza kadar tekrar eden bir döngüdür.

## 12. İletişim matrisi (düzeltilmiş)

Tam izin listesi: `spec/permissions.json`. Değişen yerler:

| Yol | Karar | Gerekçe |
| --- | --- | --- |
| R:VERIFIER → R:EXPERIMENTALIST | **serbest** | Dogrütme görevi hedefli karşı örnek aramayı gerektirir; dille yapılamaz. Dönüş yalnızca Verifier'a. |
| R:VERIFIER → R:MATHEMATICIAN | **serbest** (yalnız VERDICT/REPAIR/HANDOFF) | Paket dağıtımı gerekir. "Seni onaylıyorum" iletişimi değil. |
| R:PROOF_ENGINEER → R:VERIFIER | **serbest** (yeni) | Biçimsel paket yükseltme. |
| R:SKEPTIC → R:EXPERIMENTALIST | **daraltıldı**: yalnız REPRODUCTION_AUDIT | Matris "okuma" diyordu, Şüpheci spec'i 12. madde yasaklıyordu. Çelişki çözüldü. |
| R:LIBRARY_CURATOR → hepsi | **yeni** | Toolbox dağıtımı. |
| R:MATHEMATICIAN → R:HYPOTHESIS_GENERATOR | **yasak** (korunur) | Keşif → kanıt ayrımı. |
| R:ADVERSARY → R:SKEPTIC | **yasak** (korunur) | Saldırı ≠ epistemik denetim. |

## 13. Model çeşitliliği: neyin değiştiği (`GAP-07`)

Orijinal kurguda çeşitlilik "farklı model ailesi + farklı sıcaklık" idi. Bu, **yanlış
güven** üretir: bütün büyük modeller aynı literatürü okudu; aynı "pırıl pırıl görünen
ama olmayan" ispatlara yakınsarlar. İki ajanın bir şeyi "doğru" bulması kanıt değildir.

Yeni tanım:

```
  bağımsızlık(ajan_i, ajan_j) = 1 - |yüzey_i ∩ yüzey_j| / |yüzey_i ∪ yüzey_j|
```

* Yüzey = `spec/attack_taxonomy.json` sınıfları + kullanılan araç zinciri.
* Aynı aile, farklı sıcaklık → yüzey örtüşmesi yüksek → **zayıf bağımsızlık**, ölçülür ve raporlanır.
* Farklı aile + farklı yüzey → güçlü bağımsırlık.
* Ölçüm `E:AttackCoverageRecorded` ile raporlanır; politika, yüzey örtüşmesi yüksek
  ikili saldırı turlarını **çeşitlendirme talebi** ile yeniden görevlendirir.
