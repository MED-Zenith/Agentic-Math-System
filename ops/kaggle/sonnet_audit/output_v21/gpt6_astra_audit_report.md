# PROJECT REINMANN — NİHAİ DEĞERLENDİRME VE FAZ 0 / FAZ 1 GEÇİŞ RAPORU

**İncelenen çapa:** `fd33d97bfab0484706a10e4e8a738014ce3f7222`  
**Kapsam:** Sunulan raporlar, kod farkı, tetikleyici tanımı, test çıktısı ve sayısal JSON kayıtları.

*Kimlik ve kapsam notu: Ben OpenAI tarafından geliştirilen ChatGPT’yim; “GPT-6 Astra” veya Anthropic modeli olduğumu doğrulayamam. Aşağıdaki değerlendirmeyi teknik hakem raporu olarak sunuyorum. Depoya erişmedim, kod çalıştırmadım ve dosya hash’lerini yeniden hesaplamadım. Atıf yapılan önceki değerlendirmenin tamamı da bu konuşmada bulunmadığından, kararım burada verilen kanıtlara dayanır.*

## 1. Yönetici kararı

**Yeni materyal kanıt kalitesini belirgin biçimde artırıyor; ancak koşulsuz kabulü haklı çıkarmıyor.** Özellikle artık yalnızca rapor eksikliği değil, kaynak kodla gösterilmiş bir **iddia–kanıt kimliği ihlali** var.

| Alan | Karar |
|---|---|
| Faz 0 — Deneysel altyapı | **Şartlı kabul korunabilir.** |
| Faz 0 — Güvenilir üretim bilgi kataloğu | **Kabul edilmez:** farklı ifadelerin aynı iddiaya sessiz bağlanması kapatılmalı. |
| Faz 1 — Sayısal prototip ve sınırlı regresyonlar | **Kayda değer ilerleme; kontrollü geliştirmeye devam.** |
| Faz 1 — Bağımsız denetlenmiş sertifikasyon tamamlandı | **Henüz hayır.** |
| Otomatik iddia yükseltme / kanıtların aşağı akışta kullanımı | **Kimlik açığı giderilip geçmiş kayıtlar incelenene kadar durdurulmalı.** |
| Faz 2 — İzole hipotez üretim sandboku | **İzin verilebilir; üretim kataloğuna doğrudan terfi olmadan.** |
| RH veya \(\Lambda\) hakkında yeni sonuç | **Sunulmuş değil.** |

**Önerilen Faz 1 etiketi:**

> **“Arb tabanlı yerel kök izolasyonu ve sınırlı-şerit kök sayımı prototipi; seçili örneklerde raporlanmış regresyon doğrulaması tamamlandı, bağımsız sertifika denetimi ve üretim bilgi-kataloğu entegrasyonunun sağlamlık kapanışı bekleniyor.”**

Bu etiket, gerçekleştirilen mühendisliği küçümsemeden kanıtın gerçek kapsamını ifade eder.

---

## 2. En kritik bulgu: `register()` onarımı kullanılabilirliği düzeltiyor, anlamsal bütünlüğü değil

### 2.1. Kodun gösterdiği ihlal

Sunulan akış:

1. Gelen ifadenin `text_hash` değeriyle arama yapıyor.
2. Eşleşme bulunamazsa `claim_id` ile arıyor.
3. Bu kimlik varsa **ifade eşitliğini denetlemeden** eski satırı kullanıyor.
4. Yeni denemeyi bu eski iddiaya bağlıyor.

Böylece:

\[
\text{denemenin gerçekten ele aldığı önerme}
\ne
\text{denemenin bağlandığı kanonik önerme}
\]

olabilir.

Bu, sıradan bir deduplikasyon problemi değildir. Bilgi sisteminin temel şartını ihlal eder:

> Bir doğrulama veya çürütme kaydı, hangi önerme hakkında üretildiyse tam olarak o önermeye bağlanmalıdır.

Mevcut soak koşularında statü yükseltmesi olmaması gerçekleşmiş zararı sınırlar; **yanlış deneme bağlantılarının oluşmadığını göstermez.**

### 2.2. `test_35` yanlış davranışı başarı ölçütü yapıyor

Test, farklı bir metnin mevcut Hardy iddiasına bağlanmasını bekliyor. Dolayısıyla:

- Çökme regresyonunu yakalıyor.
- Fakat aynı zamanda **anlamsal karışmayı istenen davranış olarak sabitliyor.**

Bu testin mevcut kabul koşulu korunmamalı. Yerine en az iki test konmalı:

1. **Aynı kimlik + aynı önerme kimliği:** mevcut iddia yeniden kullanılabilir.
2. **Aynı kimlik + farklı önerme kimliği:** açık çakışma; deneme eski iddiaya bağlanamaz.

### 2.3. Somut kod politikası: eşleşme yoksa kapalı davran

En az müdahaleli güvenli onarım şu şekildedir:

```python
with immediate_transaction(conn):
    old = conn.execute(
        """
        SELECT claim_id, canonical_statement, text_hash, convention_id
        FROM claims
        WHERE claim_id = ?
        """,
        (claim_id,),
    ).fetchone()

    if old is not None:
        same_identity = (
            old["text_hash"] == full_text_hash
            and old["canonical_statement"] == clean_stmt
            and old["convention_id"] == convention
        )
        if not same_identity:
            raise ClaimIdentityConflict(claim_id)

        target_claim_id = old["claim_id"]
    else:
        # Kimlikte ayrıca varsayımlar, tanım kümesi ve kapsam bulunmalı.
        target_claim_id = insert_or_resolve_exact_identity(...)

    insert_attempt_bound_to_target(...)
```

Bu bir uygulama iskeletidir; mevcut bağlantı ve işlem yönetimine uyarlanmalıdır.

**Önemli ayrıntılar:**

- Hash eşitliği yanında kanonik içeriği karşılaştırmak yararlıdır.
- Yalnızca metin değil, **konvansiyon, varsayımlar, tanım kümesi ve nicemleme** de önerme kimliğine dahildir.
- Mevcut `text_hash`-öncelikli yol da incelenmeli: aynı metnin farklı PDE konvansiyonlarında yanlış birleştirilmesine izin verilmemeli.
- Kontrol ve ekleme tek işlem içinde yapılmalı; eşzamanlı yazıcı yarışları test edilmelidir.
- Çakışma kaydı tutulacaksa, başarısız işlemle birlikte yanlışlıkla geri alınmayan ayrı bir denetim mekanizması kullanılmalıdır.

**LLM tabanlı anlamsal benzerlik, otomatik birleştirme yetkisi vermemelidir.** Benzerlik bir inceleme önerisi olabilir; mantıksal eşdeğerlik belgesi değildir.

### 2.4. Revizyon isteniyorsa yeni kimlik verin

Farklı ifade gerçekten yeni bir sürümse:

```text
claim_family_id: HARDY_INFINITY_ZEROS
claim_id:       HARDY_INFINITY_ZEROS:R2
supersedes:     HARDY_INFINITY_ZEROS:R1
status:         OPEN
```

Yeni sürüme:

- Eski doğrulamalar otomatik taşınmamalı.
- Eski statü miras bırakılmamalı.
- Eşdeğerlik veya gerektirme ilişkisi varsa ayrı bir kanıt yükümlülüğü olarak kaydedilmeli.

Ayrıca `register()` sözleşmesi netleşmelidir: `statement` hedef önermeyi mi, yoksa denemenin açıklamasını mı temsil ediyor? İkincisiyse bunlar ayrı alanlar ve ayrı API’ler olmalıdır:

```text
register_claim(canonical_statement, ...)
record_attempt(target_claim_id, expected_statement_digest, attempt_text, ...)
```

### 2.5. Şema düzeyinde bağlama

Önerilen kimlik:

\[
d = \operatorname{SHA256}(
\text{kanonik önerme}
\Vert \text{varsayımlar}
\Vert \text{konvansiyon}
\Vert \text{kapsam}
).
\]

`attempts` ve `oracle_artifacts`, hedef `claim_id` yanında bu `statement_digest` değerini taşımalıdır. Örneğin:

```sql
UNIQUE (claim_id, statement_digest)

FOREIGN KEY (claim_id, target_statement_digest)
    REFERENCES claims (claim_id, statement_digest)
```

Bu, doğru digest’in üretildiğini tek başına kanıtlamaz; ama uygulama katmanındaki yanlış hedeflemeyi şemada görünür kılar. Oracle girdisi ve ürettiği artefakt da aynı hedef kimliğini içermelidir.

### 2.6. Geçmiş kayıtların onarımı zorunlu

Yalnızca kod düzeltmesi yeterli değildir:

- Etkilenen `register()` yolundan geçmiş kayıtları belirleyin.
- Gelen önerme ile hedef kanonik önermeyi karşılaştırın.
- Uyumsuz bağlantıları karantinaya alın.
- Bu kayıtların bağlı olduğu artefaktları ve aşağı akış bağımlılıklarını inceleyin.
- Gelen özgün önerme saklanmamışsa, kaydı geriye dönük olarak güvenilir kabul etmeyin.

**Veritabanı bütünlük kontrolünün “ok” vermesi bu açığı yakalayamaz:** yabancı anahtar açısından geçerli bir bağlantı, matematiksel olarak yanlış olabilir.

---

## 3. Matematiksel kanıtların değerlendirilmesi

## 3.1. Lehmer nokta işaretleri: yöntem doğru, dışa aktarılan sınırlar eksik

Verilen işaretler iki ayrık aralıkta değişim gösteriyor:

\[
[7005.05,7005.065],\qquad [7005.10,7005.11].
\]

Hardy \(Z(t)\) sürekli ve gerçek değerlidir. Uç değerlerin işaretleri gerçekten sertifikalıysa, Ara Değer Teoremi her aralıkta en az bir kritik-doğru sıfırı verir.

Bu, R14’teki temel boşluğa **doğru çözüm yaklaşımıdır.**

Ancak JSON’da örneğin:

```json
"value_lower": "-7.0764434840e-03",
"value_upper": "-7.0764434840e-03"
```

bulunuyor. Bunlar, belirtilen sıfırdan farklı yarıçapla birlikte, tam topun dışa yuvarlanmış uçları olarak kullanılamaz. Büyük olasılıkla düşük basamaklı gösterim değerleridir.

**Gerekli düzeltme:**

- Tam, yeniden okunabilir Arb topu serileştirmesi veya
- Dışa doğru yuvarlanmış açık alt/üst sınırlar sunun.

Görüntülenen kısa orta değere \(10^{-54}\) yarıçap eklemek, gösterim yuvarlama hatasını kapsamaz.

Ayrıca bu noktalar **kesin rasyoneldir, dyadik değildir**: örneğin \(140101/20\) indirgenmiş paydasında 5 içerir. Rasyonel girdinin güvenli bir Arb kapatmasına dönüştürülmesi yeterlidir; dyadik olma şartı yoktur.

## 3.2. Boşluk hesabı: verilen kesin rasyonellerden doğrulanabiliyor

Bu bölüm artık yalnızca yaklaşık sıfır tablosuna dayanmıyor.

Verilen kök kapatmalarından:

\[
\gamma_2-\gamma_1
\in
\left[
\frac{63247582}{1677721600},
\frac{126495169}{3355443200}
\right].
\]

Bu aralık tam olarak:

\[
\left[
0.0376984965801239013671875,\;
0.037698498070240020751953125
\right]
\]

olur.

Sunulan daha geniş ondalık aralık:

\[
[0.0376984965796510,\;0.0376984980703128]
\]

bu kesin aralığı kapsıyor. Dolayısıyla **uç nokta işaret sertifikaları geçerli olmak koşuluyla**:

\[
\gamma_2-\gamma_1>0.0376
\]

sonucu sağlamdır.

**Karar:** R14’teki boşluk aritmetiği sorunu, yeni rasyonel kapatmalarla esaslı biçimde giderilmiş. Bu, eski \(10^{-56}\) yarıçap kayıtlarının tüm tarihsel tutarsızlıklarının açıklanmış olduğu anlamına gelmez; yeni kayıt onların yerine geçebilir.

## 3.3. Basitlik için \(Z'\) şart değil

Önerilen alternatif mantık doğrudur:

1. Bir dikdörtgen içinde, çokluklarıyla sayılmış tam bir \(\zeta\) sıfırı vardır.
2. O dikdörtgenin içindeki kritik-doğru aralığında IVT ile en az bir sıfır vardır.
3. O halde bu sıfır dikdörtgendeki tek sıfırdır ve çokluğu birdir.

Dolayısıyla geçerli bir sargı sertifikası, eski \(Z'\) yaprak iddiasının yerini alabilir.

Fakat sonuç **sargı motorunun sağlamlığına** bağlıdır. Sonraki bulgu bu nedenle önemlidir.

---

## 4. Sargı motoru: sonuç kayıtları var, bağımsız denetlenebilir sertifika henüz yok

### 4.1. Sunulan aralıklar beklenen tam sayıları ayırıyor

Verilen toplam argüman değişimi aralıkları sırasıyla:

- \(0\),
- \(2\pi\),
- \(2\pi\),
- \(2\pi\),
- \(4\pi\)

değerlerini kapsıyor ve başka bir \(2\pi k\) değerini kapsamayacak kadar dar.

**Bu aralıkların gerçekten toplam argüman değişimini kapattığı kabul edilirse**, bildirilen sargı sayıları çıkar.

Ancak `pieces`, derinlik ve değerlendirme sayısı bu öncülü kanıtlamaz. Bunlar çalışma istatistikleridir.

### 4.2. Gerçek sertifika yükümlülükleri

Her kontur parçası için en az şu özellikler denetlenebilmelidir:

1. Parametre aralığının bütün gerçek segmenti kapsaması.
2. Hesaplanan görüntü kapatmasının \(\zeta(\text{segment})\) kümesini içermesi.
3. Bu kapatmanın sıfırı dışlaması.
4. Yerel argüman dalının ve uç açı farkının güvenli biçimde seçilmesi.
5. Parçalar arasında argüman kaldırmasının tutarlı olması.
6. Toplama, \(\pi\) ve dışa aktarma işlemlerinin dışa yuvarlanması.
7. Son aralığın **tam olarak bir** \(2\pi k\) ile uyumlu olması.
8. Kontur içindeki kutupların hesaba katılması.

Argüman prensibi:

\[
\frac{1}{2\pi i}\oint_{\partial R}\frac{\zeta'(s)}{\zeta(s)}\,ds
=
N_R-P_R
\]

verir. Verilen yüksek dikdörtgenlerde \(\zeta\)’nın \(s=1\) kutbu içeride değildir; bu özel durumda \(P_R=0\).

Tam kaynak kod veya parçalı tanıklar ve küçük bir kontrolcü olmadan, JSON’daki toplamı **bağımsız olarak doğrulanmış sertifika** olarak kabul etmiyorum.

### 4.3. R16 hatasının kapsamı küçümsenmemeli

Negatif yarıçapın nokta topuna dönüşmesi, gerçek segmentin kapatılmaması demektir. Bu doğrudan sağlamlık ihlalidir.

> “R15 dikdörtgenleri kısa olduğu için hiç etkilenmedi.”

ifadesi fazla güçlüdür. Kısa kenarlarda yanlış sayım gözlenmemesi, hatalı kapatmanın geçerli olduğu anlamına gelmez.

Doğru ifade:

> “Eski uygulama bu kenarlarda sertifikasyon önkoşulunu ihlal ediyordu. Bildirilen R15 sayıları onarılmış uygulamada yeniden elde edildi; yeni doğrulamanın kodu ve tanıkları ayrıca denetlenmelidir.”

Öneriler:

- `_arb_ball` negatif yarıçapı sessizce kabul etmemeli; hata üretmeli.
- Geometrik kapatma yönsüz, kontur geçiş yönü ayrı temsil edilmeli.
- Önceki bozuk sürüm sabitlenerek regresyon testlerinin gerçekten başarısız olduğu gösterilmeli.
- “Onarım yapıldığı için eski hata yeniden çalıştırılamaz” açıklaması Git tabanlı bir projede yeterli değildir.
- Kontur yönünü ters çevirme, başlangıç köşesini değiştirme ve kenarları bölme testleri eklenmeli.
- Sınır üzerinde sıfır ve bütçe tükenmesi durumları kesinlikle sayı değil `UNKNOWN` üretmeli.

---

## 5. Yeni ve önemli kapsam sorunu: dar şerit sayımı, otomatik olarak \(N(T)\) değildir

Sunulan sargı sertifikaları:

\[
0.4\le \Re(s)\le0.6
\]

dikdörtgenlerine ait.

Standart \(N(T)\) ise tüm kritik şeritteki nontrivial sıfırları sayar; yalnızca bu dar şeridi değil.

Dolayısıyla geniş aralık motoru da aynı yatay sınırları kullanıyorsa, hesapladığı nesne:

\[
N_{(0.4,0.6)}(a,b)
\]

olur; doğrudan \(N(b)-N(a)\) değildir.

`r16_wide_range_counts.json` yatay sınırları belirtmiyor. Bu nedenle:

> “[14,100] → 29, dolayısıyla sertifikalı \(N(100)=29\)”

çıkarımını verilen artefakttan kabul edemem.

Bunun için:

- Tüm ilgili kritik şeridi kapsayan kontur veya
- Dışarıda kalan şeritlerin sıfırsızlığını gösteren ayrı kanıt,
- Ayrıca \(N(14)=0\) gibi başlangıç sayımı

gerekir.

`acb.zeta_zero` ile uyum yararlı çapraz kontroldür; bu geometrik kapsam boşluğunu kendiliğinden kapatmaz. Aynı kütüphanenin kullanılması nedeniyle tamamen bağımsız doğrulama da değildir.

**Öneri:** API’nin adını şimdilik `count_zeros_in_rectangle` / `count_zeros_in_strip_range` yapın; yatay sınırları her çıktı ve artefakt hash’ine dahil edin.

---

## 6. Test ve manifest kanıtları: ilerleme var, “tam çıktı” iddiası tutmuyor

### 6.1. Görünen test listesi 73 değil, 53 test içeriyor

Sunulan bölümde:

- 12 sayısal/aralık testi,
- 35 veritabanı testi,
- 2 sızıntı testi,
- 4 PDE testi

görünüyor: **toplam 53 isimli test.**

Alt satır:

```text
Ran 73 tests in 302.130s
OK
```

diyor. Bu, 73 testin çalışmadığını kanıtlamaz; fakat sunulan metnin **73 testin tam adlandırılmış çıktısı olmadığını** gösterir. Eksik 20 testin çıktısı eklenmelidir.

Ayrıca test geçmesi, özellikle `test_35` örneğinde görüldüğü gibi, şartnamenin doğru olduğunu garanti etmez.

### 6.2. Manifest yeni kanıt setini bağlamıyor

Başta verilen SHA-256 manifestosu R14 dosyalarına ait. Sonraki R15–R18 kod ve kanıtların tamamını kapsamıyor.

Yeni kapanış paketi şunları bağlamalı:

- Kaynak commit’i ve temiz/kirli çalışma ağacı durumu,
- Çalıştırma komutu,
- Python, python-flint, FLINT/Arb ve SQLite sürümleri,
- Sertifika üreticileri,
- Testlerin tam çıktısı,
- Sertifika dosyaları,
- Soak logları,
- Ayrı kod commit’i / kanıt commit’i semantiği.

Hash, dosyanın bütünlüğünü kontrol etmeye yarar; dosya içindeki matematiksel iddianın doğruluğunu kanıtlamaz.

---

## 7. Mimari değerlendirme

### Güçlü yönler

- Üretici–eleştirmen ayrımı yararlı.
- Kesin hesaplamaların LLM’den ayrılması doğru tercih.
- `UNKNOWN` sonucunun korunması olumlu.
- Konvansiyon kaydı, özellikle PDE ölçeklemelerinde gerekli.
- Değişmez artefaktlar ve kaynak takibi doğru yönde.
- Açık geri çekmeler, hataların gizlenmemesi ve regresyon eklenmesi değerli.

### Henüz kanıtlanmayan özellikler

**“Strict Proof DAG”** için ilişkisel bütünlük yeterli değildir. Şunlar ayrıca gösterilmelidir:

- Döngü engelleme,
- Varsayım ve kapsam aktarımı,
- Her kenarın hangi mantıksal bağımlılığı temsil ettiği,
- Eksik/geri çekilmiş öncüllerin aşağı akış etkisi,
- Doğru önerme–artefakt bağlaması,
- Statü yükseltmesinin tüm hedef önermeyi kapsaması.

“En az bir doğrulanmış deneme var” koşulu, tek başına bir genel iddianın doğrulanması için yeterli değildir. Doğrulanmış sonlu bir örnek, evrensel bir önermeyi yükseltemez.

### Çürütme kayıtlarının engellenmesi ayrıca gözden geçirilmeli

`test_34`, `VERIFIED_COMPUTATION` iddialarına karşı `REFUTED` kayıtlarının engellendiğini söylüyor.

Yetkisiz statü değişimini engellemek doğrudur. Fakat doğrulanmış bir kayda karşı yeni karşı-kanıtın **kaydedilmesini** engellemek epistemik olarak tehlikelidir.

Daha iyi model:

```text
immutable original record
          +
challenge / incident record
          +
review disposition
          +
downstream-use suspension
```

Yanlış karşı-kanıtlar da gerçek yazılım hataları da kaydedilebilir; hiçbiri sessizce eski kaydı silmez.

Son olarak, iki farklı motor ailesi kullanmak bağımsız doğrulama demek değildir. SymPy ve Arb’nin her biri hangi iddiayı, hangi varsayımlarla ve ne ölçüde doğruluyor, açıkça belirtilmelidir.

---

## 8. Sonnet koşulları, kalibrasyon ve soak değerlendirmesi

### Sonnet’in ana itirazları yerindeydi

- Sıfırı içeren toplardan işaret sonucu çıkarılamaz.
- Bir sıfır yakınındaki \(Z'\) sonucu bütün yaprağa taşınamaz.
- Yaklaşık kök tablosu bağımsız izolasyon kanıtının yerine geçmez.
- Sonucun doğru kalması hatalı kayıtları mazur göstermez.

Yeni nokta işareti ve rasyonel boşluk yaklaşımı doğru yönde güçlü ilerlemedir.

### Top şişmesi açıklaması hâlâ ampirik

Beş yükseklikte ölçülen oranlar, \(\sqrt t\log t\) ile yaklaşık uyum gösterebilir. Bunlar:

- Asimptotik teorem değildir.
- İç Arb algoritmasının nedenini kesin olarak belirlemez.
- Üniform bir türev sınırı sağlamaz.

“Ölçülen örneklerde gözlenen ampirik ölçekleme” etiketi korunmalıdır.

### Kalibrasyon

Sıfır hata için tek taraflı Clopper–Pearson üst sınırı:

\[
p_U=1-0.05^{1/n}
\]

olup bildirilen yaklaşık %4.504 ve %4.870 değerleri uygundur.

Ancak:

> “Havuzlanmış başka bir konfigürasyon da geçti, dolayısıyla optional stopping şüphesi kalktı.”

çıkarımı geçerli değildir. Önceden belirlenmiş örneklem planı ve değişiklik geçmişi gerekir. Ayrıca sabit, seçilmiş ve geliştirmede kullanılmış kontrol seti, saha hata oranı hakkında aynı güvenceyi vermez.

### Soak

21 turdaki sıfır kayıt hatası, gözlenen kullanılabilirlik açısından olumlu bir sonuçtur. Şunları göstermez:

- Genel güvenilirlik,
- Anlamsal doğruluk,
- Özgün araştırma başarısı,
- Bilgi sızıntısının yokluğu.

“0 karantina artışı”, “hiç sızıntı olmadı” ile aynı değildir.

Eski 30 dakikalık koşunun kaybolmuş ham logu, loglama kodunun düzeltilmesiyle geri kazanılmış olmaz. Yeni koşu yeni kanıttır.

“Sistem kendi kendini sertleştirdi” ifadesi de özerk keşif–onarım–doğrulama zinciri loglarla gösterilmedikçe, **“canlı test sırasında hata bulundu ve düzeltildi”** şeklinde daraltılmalıdır.

---

## 9. Zorunlu kapanış kapıları

### P0 — Üretim güveni için engelleyici

1. **Önerme kimliği çakışması sessizce yeniden kullanılamaz.**
2. **Geçmiş yanlış bağlantılar taranıp karantinaya alınmalı.**
3. **Oracle artefaktı, doğruladığı tam önerme ve kapsamla bağlanmalı.**
4. **Sargı motorunun onarılmış kaynak kodu ve kapatma/argüman-kaldırma mantığı denetlenmeli.**
5. **Dar şerit sayımı ile tam \(N(T)\) ayrılmalı.**

### P1 — Bağımsız kabul için gerekli

1. Tam test çıktısı ve yeni birleşik manifest.
2. Dışa yuvarlanmış, yeniden okunabilir sayısal sertifika biçimi.
3. Onarım sonrası R15 yeniden doğrulamasının tam artefaktları.
4. Negatif yarıçap, sınır sıfırı, yön tersleme ve eşzamanlı kayıt testleri.
5. Rol-simetrik oracle karar tablosu.
6. Önceden belirlenmiş, geliştirmeden ayrı kalibrasyon.
7. Lean için sabitlenmiş ortam, `lake build` ve aksiyom çıktıları — formal doğrulama iddiasında bulunulacaksa.

Lean’in kapsam dışı bırakılması mümkündür; bu durumda şart **“tamamlandı” değil, “formal doğrulama kapsamdan çıkarıldı”** diye kapatılmalıdır.

---

## 10. Faz 2 için rehberlik ve son hüküm

Faz 2 tamamen durdurulmak zorunda değildir. Ancak bağımsız bir araştırma sandboku olmalıdır:

- Hipotezler `CONJECTURE` olarak kaydedilmeli.
- Yeni aksiyomlar sonuçların varsayım listesinde açıkça taşınmalı.
- Simülasyon ve GUE uyumu ispat olarak etiketlenmemeli.
- Hilbert–Pólya adaylarında operatörün tanım kümesi, öz-eşlenikliği ve spektral eşleşmenin yönleri ayrı yükümlülükler olmalı.
- Sonlu spektral uyum, sonsuz boyutlu eşdeğerlik iddiasına dönüştürülmemeli.
- Üretim kataloğuna terfi yalnızca bağımsız kapılardan yapılmalı.

Ayrıca “makine kanıtı asla ispat değildir” ilkesi fazla kabadır. Doğru uygulanmış, denetlenebilir aralık aritmetiği sertifikası **bilgisayar destekli matematiksel ispatın bir parçası olabilir**. Buradaki eksik, makine kullanılması değil; güvenilen uygulamanın ve sertifika zincirinin henüz yeterince denetlenmemiş olmasıdır.

### Nihai hüküm

**REINMANN, ciddi ve yararlı bir araştırma altyapısı prototipi olduğunu gösteriyor; henüz güvenilirliği kapanmış otonom matematiksel doğrulama sistemi olduğunu göstermiyor.**

Yeni materyal sayesinde:

- Lehmer boşluk hesabı daha sağlam değerlendirilebiliyor.
- Nokta işaretleri için doğru yöntem görülüyor.
- Sargı onarımının gerçek bir sağlamlık meselesi olduğu anlaşılıyor.
- `register()` açığı kaynak kodla kesinleşiyor.

Bu nedenle **koşulsuz kabul reddi sürer**, fakat artık genel bir “kanıt eksikliği” gerekçesiyle değil, belirli ve kapatılabilir teknik koşullarla.

**Öncelik daha fazla başarılı örnek üretmek değil; her sonucun tam olarak hangi önermeyi, hangi bölgede, hangi uygulama ve hangi sertifikayla doğruladığını kayıpsız biçimde bağlamaktır.**