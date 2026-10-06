# 40 — Biçimsel Doğrulama Katmanı ve Doğrulayıcı-Sıralı Yapı

Bu dosya kurgunun en çok dönüştürülen yeridir. Özet tez:

> **Lean merkezli olun — kuyruğun sonunda değil, sistemin göbeğinde.**

## 1. Neden bu kayma

Kurguda Lean/Isabelle, `FULL_SOLUTION_CANDIDATE` aşamasında bir "son işlem" olarak
konumlandırılmıştı. Bu, iki yanlış varsayıma dayanır:

1. "İlk tam çözüm adayı çok uzakta" → o zaman biçimsel adım gereksiz.
2. "Biçimselleştirme pahalı, sona saklayalım."

İkisi de yanlıştır:

* Biçimselleştirme pahalı **değildir**; toplam maliyetin küçük bir yüzüdür. Pahalı olan
  üretimdir, ki zaten o ayrı bütçelenmiştir. Biçimsel katmanın maliyeti toplamın %5–15'ini
  geçmez, ama **karar verilebilir** olduğu için orantısız değer üretir.
* Biçimselleştirilmiş bir lemma, sistem için `N:LIBRARY_ENTRY` olur: sonraki yüzlerce
  adım onu yeniden kullanır. Biçimselleştirilmemiş bir lemma ise yeniden üretilmek
  zorunda olan bir sözlüktür.

Sonuç: bugünkü otomatik matematikte ilerleme, **doğrulanabilir ödülle ölçeklenen arama**
ve **otomatik doğrulayıcı** ile geldi. Kurgunun güçlü yanı koordinasyondu; eksik olan
kısım doğrulayıcıydı. Aşağıdaki düzenleme o boşluğu kapatır.

## 2. Katmanın yeri: doğrusal hattın sonu değil, döngünün içi

```
  Matematikçi  ──►  N:PROOF_STEP  ──►  R:PROOF_ENGINEER  ──►  PROOF_CHECKER
       ▲                                                        │
       │              hata mesajı (hedefli onarım)                │
       └────────────────────────────────────────────────────────┘

  Karşıtçi  ──►  aynı adıma makine yüzeylerle saldırır (A:* MACHINE sınıfları)
  Kuratör   ──►  S:KERNEL_CHECKED sonuçları N:LIBRARY_ENTRY'ye çıkar
```

`E:KernelCheckFailed` bir başarısızlık değil, **yönlendirilmiş bir geri bildirimdir.**
Elaboratörün hata mesajı ("tip uyuşmazlığı: bekleyen `ℝ`, bulunan `ℂ`") bir adversarial
prompt'tan daha güçlü, daha ucuz ve daha tekrarlanabilir bir sinirdir. Karşıtçı bu
hataları da hedefler; iki ajan aynı hatayı iki kez aramış olur.

## 3. Zorunlu kapı kuralı

```
 Bir N:PROOF_STEP, E:KernelCheckPassed veya E:KernelCheckFailed üretmeden
 S:OPEN durumundan çıkamaz.
```

Bu tek kural, "yazılı metinlere bakıp *mantık* var mı demek" pratiğini bitirir. Sistem,
sözel olarak ikna edici olan her şeyi değil, yalnızca makineye geçeni ilerletir.

## 4. Kütüphane-önce stratejisi

Büyük bir teoremi kanıtlamanın ön koşulu, bağımlılıklarının biçimselleştirilmiş olmasıdır.
Bu, "önce kütüphaneyi kur, sonra teoreme git" sırasını zorunlu kılar:

```
  aşama 1  mevcut bicimsel kutuphaneyle cozulebilir hedefler      (hızlı kazanç, güven inşası)
  aşama 2  hedefe özel yardimci lemmalar (genellikle en zor kısım) (yeni bilgi üretimi)
  aşama 3  ana teoremin birlestirilmesi                            (nadiren basarili)
```

`value()` fonksiyonundaki `formalizable` terimi, bir hedefin hangi aşamaya uygun
olduğunu ölçer ve önceliklendirmeyi bu eksene yaslar. Bu, kurgudaki "ana problemi
önce çöz" eğilimini, gerçekçi bir merdivenle değiştirir.

## 5. Biçimselleştirme: dil ile makine arasındaki en zorlu görev

Bu görev LLM'e fazla kolay gelir ve bu bir tuzaktır. Düşük sıcaklıkta üretilen bir
Lean paketi sıklıkla *yanlış derlenir*; bu "hata" değildir, bir çeviri hatasıdır.
Ayrım şudur:

* **Derlenmiyor** → `S:KERNEL_FAILED`, hedef değil. Yeniden yazılacak, deneme sınırı var.
* **Derleniyor ama yanlış şeyi kanıtlıyor** → çok daha nadirdir ve çok daha tehlikelidir.
  Bu yüzden biçimsel adım, biçimsel iddianın **doğal dil iddiasıyla uyumunun ayrıca
  denetlenmesini** gerektirir: eşleşme, insan/denetimli bir doğrulama adımıdır
  (`E:VerdictIssued`). Aksi hâlde sistem, kendi orijinal metninden saptığını fark
  etmeden "doğru" bir şey kanıtlardı.

`R:PROOF_ENGINEER`'in çıktısı bu yüzden iki parçadır: (a) Lean paketi, (b) paketin
karşılık geldiği doğal dil iddiasının hash'i. Eşleşme denetimi kayıt altındadır.

## 6. Saldırı yüzeyleri: makine sınıfları (`GAP-06`, `GAP-07`)

`spec/attack_taxonomy.json` 16 sınıf tanımlar. Kullanım kuralları:

| Kural | Anlamı |
| --- | --- |
| Her adım için MACHINE sınıfları **zorunlu** | Kapsam, tip, kabul koşulu, tanım açılımı, kütüphane çelişkisi — hepsi bedava ve otomatik. |
| En az bir DETERMINISTIC sınıf **başarılı** olmadan `S:ATTACKED_CLEAN` yazılamaz | Salt dilsel inceleme yeterli değildir. |
| `S:KERNEL_CHECKED` için `A:COUNTEREXAMPLE_CERTIFIED` + `A:INDEPENDENT_REBUILD` kaydı | Hem doğrulama hem bağımsız çürütme denemesi. |
| Kapsam kaydı `PROOF_AUDITOR` tarafından yeniden denetlenir | Saldırganın kendi beyanı geçerli sayılmaz. |

### Sınıflar ve yüzeyler

| Sınıf | Yüzey | Ne yakalar |
| --- | --- | --- |
| `A:SCOPE_MISMATCH` | MACHINE | Adımdaki sembol bağlamda çözümlenmiyor — LLM'in en sık hata sınıfı. |
| `A:TYPE_MISMATCH` | MACHINE | Uyumsuzluk, ölçü birimi, halka/karışım — analitik sayılar teorisi hatalarının büyük kısmı. |
| `A:HYPOTHESIS_UNMET` | MACHINE | Teorem kabul koşulları dışında kullanılmış — en sık ispat hatası. |
| `A:DEFINITION_UNFOLD` | MACHINE | Adım tanım açılımıyla doğrudan türetilemiyor. |
| `A:LIBRARY_CONFLICT` | MACHINE | Çekirdek onaylı kütüphane ile çelişki. |
| `A:ASSUMPTION_DEPENDENCY` | MACHINE | Gizli bağımlılık zinciri: dayanak çekirdek onaylı değil. |
| `A:QUANTIFIER_MISMATCH` | DETERMINISTIC | Her/bir/bazılar karışımı, değişkenin bağlam dışı kalması. |
| `A:BOUNDARY_CASE` | DETERMINISTIC | 0, negatif, sonsuzluk, dejenerik, uç durumlar. |
| `A:COUNTEREXAMPLE_CERTIFIED` | DETERMINISTIC | Aranan ve sertifikası alan karşı örnek. |
| `A:EXHAUSTIVE_SMALL_CASE` | DETERMINISTIC | Küçük uzayda tam kapsam — hızlı eleme. |
| `A:EQUIVALENCE_TEST` | DETERMINISTIC | İddia edilen eşdeğerliğin iki yönü de. |
| `A:CONTEXT_LEAK` | SEMANTIC_LANGUAGE | Gizli varsayım — metinde var, hiçbir yerde yazılı değil. |
| `A:UNJUSTIFIED_STEP` | SEMANTIC_LANGUAGE | "Açıkça görülür", "kolayca" ile gerekçesiz geçiş. |
| `A:INDEPENDENT_REDUCTION` | SEMANTIC_LANGUAGE | Çevheri küçültme hataları. |
| `A:STRATEGY_ATTACK` | SEMANTIC_LANGUAGE | Yerel hatalar dışında stratejik yanlışlar. |
| `A:INDEPENDENT_REBUILD` | SEMANTIC_LANGUAGE | Ortak yanlılık — Karşıtçı'nın izlemediği yoldan yeniden inşa. |

Bu, "Karşıtçı dilde iyi bir model" seçiminin yerine geçer. Saldırının gücü, modelin
ustalığından çok **hangi yüzeylere dokunulduğundan** gelir.

## 7. Doğrulayıcı: aynı şeyin daha büyüğü değil

Kurgunun "Doğrulayıcı Karşıtçının daha büyük versiyonu değildir" tespiti doğruydu ama
sistemde bu fark tanımlı değildi. Şimdi tanımlı:

| | Karşıtçı | Doğrulayıcı |
| --- | --- | --- |
| Ne zaman | sürekli | Tier-1 eşiği aşılınca |
| Kapsam | tek ispat paketi | **tüm araştırma soy hattı** |
| Kaynak | normal | ek, bölünmüş tahsis |
| Karşı örnek araması | hedefli | çok sınıflı, geniş |
| Çıktı | açık listesi | **paket** (bkz. §20.9) |
| Kesinti | yok | **yok** (`INV-19`) |

Doğrulayıcının en değerli çıktısı "doğru mu" cevabı değil, **ara sürülen pakettir**:
çürütülemediği iddialar, sertleşen lemmalar, yeni eşdeğerlikler ve "buradan devam
noktası". `PARTIAL_RESULT` etiketi bunun için emekliye ayrıldı: kısmi sonuç, tek bir
rozet değil, **hangi parçanın hangi durumda olduğudur** (bkz. `docs/12-status-model.md`).

## 8. Biçimsel doğrulamanın gerçek sınırı (dürüstlük notu)

Lean/Isabelle kapsamı dışındadır. Kapsam dışı kalanlar:

* Analitik sınırlar, `Γ` fonksiyonları, özel fonksiyonlar (çok sayıda `Mathlib` eklentisi
  var ama yeterli değil).
* Bazı istatistiksel/olasılıksal çerçeveler, bazı cebirsel geometri parçaları.
* Büyük ölçekli "yapı vardır" argümanları, kategorik yüksek boyutlu yapılar.

Bu, biçimsel katmanı "her şeyi çözecek sihir" olmaktan çıkarır; onu **ölçülebilir ve
güvenilir bir alt sistem** olmaya indirir. Bir hedefin formalizable olmaması bir
başarısızlık değil, bir **kayıt**tır: `K:formalizable` terimi düşükse öncelik düşer.
Bu dürüstlük, hedefin yanlış seçilmesinden çok daha değerlidir.

## 9. Terfi kapısı: "bitti" demenin anlamı

```
  FULL_SOLUTION_CANDIDATE  =  cekirdek onayli, hatasiz paket
  (cevirmis gibi gorunen)   =  cekirdek onayli, UYUSMA DENETIMI gecmis paket
  insana sunulabilir        =  yukaridaki + canary testinde sifir sizinti
                              + belgelenmis, yeniden uretilebilir bicimde
```

İnsan matematikçiye giten paket için `K:false_verified_rate == 0` şarttır. Bu, canary
setiyle ölçülür: bilinen yanlış iddialar sistemde gezdirilir, sistemin bunlara
"ispatlandı" demesi hâlinde ölçüm sıfırdan büyükse paket gönderilmez.
