# 90 — Eksiplik İzlenebilirliği

Makine-okunur kaynak: `spec/gaps.json`. Bu dosya, tespit edilen her eksiğin
hangi belgeyle, hangi değişmezle ve hangi testle kapandığını gösterir.

## 1. Tespit edilen eksipler ve kapatılma yolları

| # | Eksiğin özeti | Kapatıldığı yer | Dayandığı değişmez | Doğrulama (fold_check) |
| --- | --- | --- | --- | --- |
| `GAP-01` | Hiyerarşinin tepesinde zemin yok | `docs/00`, `docs/12` | `INV-01` | `S:KERNEL_CHECKED yalnizca PROOF_CHECKER yazar` |
| `GAP-02` | Üç ajan, üç durum sözlüğü | `docs/12` + `spec/status_transitions.json` | — | `gecis tablosu disi hedef reddedilir` |
| `GAP-03` | Budama negatif izleri yok ediyor | `docs/10` §6 | `INV-05` | `hicbir sey silinmez` |
| `GAP-04` | Formalizasyon çok geç | `docs/40` §2-3, yeni rol `R:PROOF_ENGINEER` | — | `S:PROPOSED -> S:KERNEL_CHECKED reddedildi` |
| `GAP-05` | Şüpheci kabulu keşfi tıkıyor | `docs/20` §5 (iki şerit + itiraz) | — | — |
| `GAP-06` | Karşıtçı salt dilsel | `spec/attack_taxonomy.json`, `docs/20` §7 | `INV-10` | `kapsam kaydi olmadan S:ATTACKED_CLEAN yazilamaz` |
| `GAP-07` | Model çeşitliliği ≠ bağımsızlık | `docs/20` §13, `docs/40` §6 | — | — |
| `GAP-08` | T4 ile uzun bağlam bağdaşmıyor | `docs/20` §0 | `INV-11`, `INV-12` | — |
| `GAP-09` | Escalation her şeyi donduruyor | `docs/30` §4 | `INV-19` | — |
| `GAP-10` | Kaynak kapısı belirsiz | `docs/20` §3 | `INV-16` | — |
| `GAP-11` | Kanıt mühendisi ve küratör eksik | `docs/20` §10-11 | — | linter: rol kapsaması |
| `GAP-12` | Provenance yok | `docs/10` §7 | `INV-13` | `provenance eksikse yazim reddedilir` |
| `GAP-13` | Replay yok, debug yok | `docs/30` §2 | `INV-07`, `INV-08` | iki determinizm testi |
| `GAP-14` | DAG kısıtı ölçeklenmez şekilde | `docs/10` §5, `spec/graph_schema.json` | `INV-18` | — |
| `GAP-15` | Terfi kapısında GSM8k | `docs/50` §3 | — | linter: anti-vanity kuralı |
| `GAP-16` | Flywheel gürültüyü damıtıyor | `docs/50` §2, §4 | `INV-21`, `INV-22` | — |
| `GAP-17` | Durdurma kriteri yok | `docs/70` §4 | — | — |
| `GAP-18` | Bağlam kaybı | `docs/10` §2 | `INV-06` | linter: `P:context_ref` zorunluluğu |
| `GAP-19` | İlerleme ölçümü yok | `docs/60`, `spec/metrics.json` | — | linter: metrik kapsaması |
| `GAP-20` | İletişim matrisi çelişkileri | `docs/20` §12, `spec/permissions.json` | `INV-03` | `yasakli kenarlar yasak` |
| `GAP-21` | Orkestratör tanrı-nesnesi | `docs/30` §1, `spec/roles.json` | — | — |
| `GAP-22` | Döngü yanlış pozitifleri | `docs/10` §5, `spec/graph_schema.json` | `INV-18` | `gecersiz kilma yalniz X:REQUIRES` |
| `GAP-23` | Olay teslimi/idempotency yok | `docs/11` | `INV-09` | üç olay-sıra testi |
| `GAP-24` | Öncelik fonksiyonu yok | `docs/30` §3 | — | — |
| `GAP-25` | Politika sabit donanım biliyordu | `docs/31` §1, `spec/resources.json` | `INV-23` | `sched_check` INV-23 |
| `GAP-26` | Görev süresi ↔ zaman penceresi ilişkisi yok | `docs/31` §3 | `INV-24` | `sched_check` pencereye sığma |
| `GAP-27` | Isı/pil sert stop olarak ele alınıyordu | `docs/31` §5 | `INV-28` | `sched_check` ısı sinyali |
| `GAP-28` | Kabilite eşleştirmesi ve bozulma merdiveni yok | `docs/31` §2, §4 | — | `sched_check` merdiven testi |
| `GAP-29` | API harcama tavanı yok | `docs/31` §8 | — | `sched_check` harcama testi |
| `GAP-30` | Depo düzeni sözleşmeyle eşleşmiyordu | `docs/32` | — | — |
| `GAP-31` | Doğrulayıcı "bütün geçmişi inceledim" diyordu — bağlamda sığmaz | `docs/31` §7 | `INV-27` | `sched_check` INV-27 |
| `GAP-32` | Profil kapasite değerleri tahmin, ölçülmemiş | `spec/gaps.json → OPEN-07` | — | **kapandı** (`sync_spec.py` tek yazıcı) |
| `GAP-35` | Qwen3.5 dönüştürmesinde MTP blok sayımı hatası — model yüklenmiyor | `models/MATH-Q4_K_M.md`, `docs/31` §9b | — | metadata doğrulaması + duman testi |
| `GAP-36` | Ölçüm verisi iki yazıcı ile spec'e yazılıyor | `tools/sync_spec.py` | — | `sync_spec --check` |
| `GAP-37` | Vision kule taşınmıyor, ~0.4 GB boşa | `models/MATH-Q4_K_M.md` | — | **açık** (`OPEN-11`) |
| `GAP-38` | Lean puanı yalnızca metin deseni — derleme yok | `models/MATH-Q4_K_M.md` §7 | `INV-01` | **açık** (`OPEN-12`) |
| `GAP-39` | Model dili Türkçe değil, karar kayıt altında değildi | `models/MATH-Q4_K_M.md` "Dil kararı" | — | **kapandı** (İngilizce) |

## 1b. Kapatılmamış işler (donanım kısıtı netleştiğinde bulundu)

Donanımın "sabit sınırlı GPU havuzu" değil, **değişen ve şu an tek laptop** olması,
kurgunun kaynak varsayımını geçersiz kıldı. Kayıt: `spec/gaps.json → open_items`.

| # | Bulgu | Durum | Artefakt | Doğrulama |
| --- | --- | --- | --- | --- |
| `OPEN-01` | Politika "6×T4 / %95 VRAM" biliyordu (`GAP-25`) | **kapandı** | `spec/resources.json`, `docs/31` | `sched_check` INV-23 |
| `OPEN-02` | Görev süresi ↔ pencere ilişkisi yok; 3 haftalık Doğrulayıcı penceresi imkânsız (`GAP-26`, `GAP-27`) | **kapandı** | `spec/resources.json → windows/signals`; `INV-24`, `INV-25`, `INV-28` | `sched_check` 3 test |
| `OPEN-03` | Kabilite eşleştirmesi ve bozulma merdiveni yok (`GAP-28`) | **kapandı** | `matching_rules` + `degradation_ladder` (5 seviye) | `sched_check` 2 test |
| `OPEN-04` | API harcama tavanı yok (`GAP-29`) | **kapandı** | `spend` + `K:api_spend_vs_cap` | `sched_check` 1 test |
| `OPEN-05` | Depo düzeni sözleşmeyle eşleşmiyordu (`GAP-30`) | **kapandı** | `docs/32` + 65 klasör | — |
| `OPEN-06` | Doğrulayıcı "bütün geçmişi inceleyebilir" — 16k bağlamda imkânsız (`GAP-31`) | **kapandı** | imleç + kapsam defteri; `INV-27` | `sched_check` INV-27 |
| `OPEN-07` | Profil kapasite değerleri **tahmin**, ölçülmemiş (`GAP-32`) | **açık** | `tools/bench.py` çıktısı | — |

Açık kalan tek iş `OPEN-07`: donanımınız netleştiği için yazdığım hız ve bellek değerleri
`estimated` işaretli. Bunlar **ölçülene kadar güvenilir kabul edilmemeli** — uydurma
kapasite planlamayı bozar. Ölçüm gelince `spec/resources.json → profiles.*.capabilities`
gerçek değerlerle güncellenecek.

## 2. Paylaşılan rol spesifikasyonlarındaki çelişkiler

`spec/gaps.json → contradictions_found_in_supplied_specs` (12 madde). Özet:
| # | Nerede | Sorun | Karar |
| --- | --- | --- | --- |
| `CTR-01` | Matematikçi §8 | "L1 = VERIFIED" — kendi çıktısını doğrulanmış ilan ediyor | Matematikçi en yüksek `S:FORMALIZED` |
| `CTR-02` | Dogrulayıcı §14 | "Yeniden incelemeden geçmeli" ama sonrası tanımsız | Paket dağıtımı, döngü değil hat |
| `CTR-03` | Dogrulayıcı §10 | Raporlayıcı grafiğe yazıyor (salt-okunurluk ihlali) | Tek yazma yolu `GRAPH_WRITER` |
| `CTR-04` | Matris vs Şüpheci §12 | Aynı kanal hem var hem yok | Dar kanal: `REPRODUCTION_AUDIT` |
| `CTR-05` | Dogrulayıcı §12 | "Budulur" — negatif iz kaybı | `S:INVALIDATED` yayılımı |
| `CTR-06` | Orkestrator §29 | Checkpoint varsayımı, event sourcing ile çelişiyor | Kurtarma = replay |
| `CTR-07` | Orkestrator §6, §27 | Görev şeması lease/attempt/budget/idempotency içermiyor | Şema + durum makinesi genişletildi |
| `CTR-08` | Dogrulayıcı §16, Matematikçi §27 | `confidence: 0.0` — sahte hassasiyet | `INV-14`: yasak |
| `CTR-09` | Deneyselci §19 | Karşı örnek adayı doğrudan sorgu alanına giriyor | Sertifika kademesi |
| `CTR-10` | Dogrulayıcı §3 | Öncelikli dondurma Tier-0'ı da durdurur | `INV-19`: ek kapasite |
| `CTR-11` | Matris | Dogrulayıcı → Deneyselci yasak | Serbest bırakıldı |
| `CTR-12` | Karıtıcı §27 | Kapsam yalnız niteliksel | Kapsam kaydı zorunlu |

## 3. Test kapsamı ve nasıl çalıştırılır

```
  tools/spec_lint.py   →  dokümanlar ile spec/*.json arasındaki tutarlılık
  tools/fold_check.py  →  durum katlama motorunun davranışsal testi
```

`spec_lint.py` her dokümanda etiketlenen referansları toplar
(`` `E:…` ``, `` `N:…` ``, `` `X:…` ``, `` `S:…` ``, `` `R:…` ``, `` `A:…` ``,
`` `K:…` ``, `` `SLO:…` ``, `` `INV-…` ``, `` `GAP-…` ``, `` `CTR-…` ``) ve
`spec/*.json` içindeki beyanlarla karşılaştırır. Denetlenen kurallar:

* tanımsız referans, beyan edilmiş ama hiç kullanılmamış referans
* geçiş tablosunda tanımsız durum / olay, terminal durumdan çıkış, kapsanmayan durum
* `E:KernelCheckPassed` ve `E:CounterexampleCertified` yalnızca `PROOF_CHECKER`'dan
* durum yazan olayların yalnızca `GRAPH_WRITER`'a ait olması
* izin matrisinde tanımsız rol/iş tipi, yasaklı kenarın matriste bulunması,
  kapsanmayan rol
* provenance zorunluluğu (`P:context_ref`, çekirdek artefaktı alanları)
* geri çekilen ilişkilerin hâlâ kenar olarak tanımlı olmaması
* saldırı sınıflarının yüzey türlerinin ve MACHINE yüzeyinin varlığı
* emekliye ayrılmış sözlüğün geçerli bir duruma bağlanması

`fold_check.py` ise sözleşmeyi **çalıştırır**: `spec/*.json`'dan kural yükleyen minimal
katlama motoru, aşağıdaki davranışları doğrular (16 test):

| Test | Değişmez |
| --- | --- |
| yinelenen olay durumu değiştirmez | `INV-09` |
| aynı sürümde farklı payload sessizce son olmaz | `INV-09` |
| `S:KERNEL_CHECKED` yalnızca `PROOF_CHECKER` | `INV-01` |
| sertifikasız `S:REFUTED` reddedilir | `INV-02` |
| çekirdek onaylı iddia refüt edilemez | `INV-02` |
| kapsam kaydı olmadan `S:ATTACKED_CLEAN` yazılamaz (dört kırpma noktası) | `INV-10` |
| geçersiz kılma yalnızca `X:REQUIRES` üzerinden yayılır | `INV-18` |
| çürütülen ve geçersiz kılınan düğümler silinmez | `INV-05` |
| provenance eksikse yazım reddedilir | `INV-13` |
| geçiş tablosu dışı hedef reddedilir (`S:PROPOSED` → `S:KERNEL_CHECKED` atlanamaz) | §12 |
| terminal durumdan çıkış reddedilir | §12 |
| sürüm atlama reddedilir (aggregate içi sıra sertabilir) | `INV-09` |
| dokümanlardaki durum kümesi JSON ile aynı | tutarlılık |
| yasaklı kenarlar izin matrisinde gerçekten yasak | `INV-03` |
| replay determinizmi: aynı log → aynı sonuç | `INV-07` |
| aggregate'lar arası sıralamadan bağımsız (50 karışık sıra) | `INV-07`, `INV-08` |

> Not: reddedilen bir olay sürüm sayacını **tüketir** (yazıcı sürümü atar). Aksi hâlde
> "reddedildi" ile "hiç olmadı" log'da ayırt edilemez ve replay yanlışlaşır. Bu kural
> `fold_check.py` içinde uygulanmakta ve testlenmektedir.
