# PROJECT REINMANN — NİHAİ DENETİM VE FAZ 0 / FAZ 1 GEÇİŞ RAPORU

**Tarih:** 7 Ekim 2026  
**Bildirilen Git çapası:** `fd33d97bfab0484706a10e4e8a738014ce3f7222`  
**Denetim türü:** Sunulan belgeler üzerinden bağımsız matematiksel ve mimari inceleme

**Kimlik ve kapsam notu:** OpenAI tarafından geliştirilen bir yapay zekâ asistanıyım; “GPT-6 Astra” veya Anthropic modeli olduğumu doğrulayamam. İstenen baş hakem incelemesini gerçekleştirebilirim. Ancak depo, dosya içerikleri ve çalıştırma ortamı bu oturumda erişilebilir değildir. Aşağıdaki karar, kod çalıştırma veya hash doğrulaması değil, **belge incelemesi ve matematiksel çıkarım denetimidir**.

---

## 1. Yönetici kararı

### Genel hüküm

**REINMANN, değerli koruma mekanizmaları bulunan bir araştırma prototipidir. Bununla birlikte, sunulan kanıtlar Faz 0’ın koşulsuz kabulünü veya Faz 1’in sertifikasyon bakımından tamamlandığını onaylamaya yeterli değildir.**

Üç temel gerekçe vardır:

1. **R15–R17’nin belirleyici ham kanıtları burada sunulmamıştır.** Dosya adları ve sonuç özetleri vardır; sertifikaların kendileri, kaynak kod, DDL ve çalıştırma çıktıları yoktur. Sunulan SHA-256 manifestosu R14 dosyalarını kapsamaktadır.
2. **R16’da bulunan hata, sertifikasyon motorunun güvenilir hesaplama tabanını doğrudan etkilemektedir.** Doğru sonuçla yeniden eşleşmek önemlidir; fakat algoritmanın sağlamlığını tek başına kanıtlamaz.
3. **R17’deki düzeltme, anlatıldığı biçimiyle iddia kimliği açısından yeni ve ciddi bir risk taşımaktadır:** aynı `claim_id` altında farklı matematiksel ifadelerin tek kayıtla ilişkilendirilmesi.

### Faz bazında karar

| Alan | Karar |
|---|---|
| Faz 0 — araştırma altyapısı | **Şartlı kabul korunabilir; koşulsuz kapanış onaylanmaz.** |
| Faz 1 — geliştirme ve deney | **Dar kapsamlı, karantinalı devam uygun.** |
| Faz 1 — güvenilir sertifikasyon hizmeti / “tamamlandı” beyanı | **Ek denetim gerekli.** |
| Faz 2 — bağımsız hipotez üretim sandboku | **Koşullu olarak başlayabilir.** |
| Faz 2 çıktılarının doğrulanmış bilgi kataloğuna otomatik yükseltilmesi | **Henüz uygun değil.** |
| RH veya \(\Lambda\) hakkında yeni genel matematiksel sonuç | **Sunulmamıştır.** |

**Acil öneri:** R17 iddia-kimliği semantiği açıklığa kavuşana kadar otomatik statü yükseltmelerini durdurun; deney üretimini ve karantinalı kayıt toplamayı sürdürün.

---

## 2. Kanıtların statüsü: Neyi değerlendirebiliyorum?

Bu dosyada üç farklı kanıt seviyesi birbirine karıştırılmamalıdır:

- **Doğrudan denetlenebilir çıkarımlar:** PDE ölçeklemesi, işaret değişiminden kök varlığı, argüman prensibinden çokluk sonucu, Clopper–Pearson formülü.
- **Sunumda raporlanan ama burada doğrulanmayan sonuçlar:** nokta işaretleri, sargı sayıları, test başarıları, şema korumaları, soak kayıtları.
- **Henüz gösterilmemiş genellemeler:** motorun tüm desteklenen girdilerde sağlamlığı, saha yanlış-kabul oranı, sızıntısızlık, otonom keşif kapasitesi.

**Hash manifestosu dosya içeriğinin yerine geçmez.** Dosyalar elde edildiğinde bütünlük kontrolü sağlar; hesaplamanın doğru olduğunu veya dosyanın bildirilen commit’e ait olduğunu tek başına göstermez.

Gerekli izlenebilirlik zinciri şudur:

\[
\text{kaynak commit}
\longrightarrow
\text{ortam ve komut}
\longrightarrow
\text{çıktı dosyaları}
\longrightarrow
\text{manifest}
\longrightarrow
\text{bağımsız yeniden çalıştırma}.
\]

Üretim commit’i ile kanıtları depoya ekleyen commit’in ayrı olması geçerli bir yöntemdir. Ancak `b10676c`, `c06f995` ve nihai `fd33d97…` arasındaki ilişki burada yalnızca anlatılmıştır.

Ayrıca “R14’ün tüm koşulları kapandı” beyanı, raporun kendi içinde geçen **“Lean ortamı mevcut değil → koşul açık”** ifadesiyle bağdaşmamaktadır. Lean’i bu sürümün kapsamından çıkarmak mümkündür; bu, koşulu yerine getirmekten farklı bir işlemdir.

---

## 3. Mimari değerlendirme

### 3.1. Güçlü taraflar

Aşağıdaki tercihler araştırma altyapısı açısından yerindedir:

- Üretici ve eleştirmen rollerinin ayrılması.
- Sayısal ve sembolik işlemlerin araçlara devredilmesi.
- Başarısız veya bütçesi tükenen hesaplamalarda `UNKNOWN` kullanılması.
- Literatür teoremleri, sonlu hesaplamalar ve özgün savların ayrılmaya başlanması.
- Geri çekmelerin açıkça kayda geçirilmesi.
- Negatif testler, değişmezlik korumaları ve hesaplama kökeninin saklanması.

Bunlar kontrolsüz LLM çıktısına göre önemli ilerlemelerdir. Ancak **çok ajanlılık bağımsız doğrulama değildir**. Aynı model ailesi, aynı bağlam ve aynı kâhin kodu ortak hata kiplerini paylaşabilir.

Benzer şekilde, deterministik olmak doğru olmak anlamına gelmez. R16 hatası bunun doğrudan örneğidir.

### 3.2. En önemli yeni bulgu: R17’de iddia kimliği

R17’deki durum şu şekilde anlatılıyor:

- Aynı `claim_id` zaten vardır.
- Gelen metnin `text_hash` değeri farklıdır.
- Yeni sürüm mevcut satırı yeniden kullanmaktadır.

Bu düzeltme işlem hatasını ortadan kaldırabilir; fakat **matematiksel anlam bütünlüğünü koruduğu gösterilmemiştir**.

Örneğin aynı konu başlığı altında şu iki ifade bulunabilir:

> “\(P\), bütün \(x>0\) için geçerlidir.”

> “\(P\), \(0<x<1\) için geçerlidir.”

İkinci ifadeye ait bir deneme birinci ifadeye bağlanırsa, veritabanı yapısal olarak tutarlı kalırken bilgi kataloğu anlamsal olarak bozulur.

Bu nedenle doğru kayıt politikası şu olmalıdır:

```text
claim_id yok:
    yeni iddia oluştur

claim_id var ve ifade kimliği aynı:
    mevcut iddiayı kullan

claim_id var fakat ifade kimliği farklı:
    açık çakışma üret
    veya yeni iddia/revizyon oluştur
    eski iddiaya sessizce bağlama
```

**Metin hash’inin farklı olması mutlaka matematiksel farklılık demek değildir. Fakat matematiksel eşdeğerlik de varsayılamaz.** Güvenli yeniden kullanım, eşdeğerliği belirleyen açık ve denetlenebilir bir politika gerektirir.

Gerekli regresyon testi yalnızca “kayıt artık hata vermiyor” testi değildir. Şunlar da sınanmalıdır:

- Farklı varsayımlar aynı iddiaya bağlanamıyor.
- Farklı niceleyiciler aynı iddiaya bağlanamıyor.
- Deneme, gerçekten değerlendirdiği ifade sürümünü taşıyor.
- Sertifika tam olarak o ifade sürümüne bağlı.
- Çakışma durumunda atomik geri alma gerçekleşiyor.
- Eşzamanlı kayıt girişimleri yanlış yeniden kullanıma yol açmıyor.

**Önem derecesi: kritik, fakat kod görülmediği için koşullu bulgu.** Eğer farklı gelen metin tamamen reddediliyor ve değerlendirme yalnızca mevcut ifade üzerinde yeniden yapılıyorsa risk giderilmiş olabilir. R17 özeti bunu göstermiyor.

### 3.3. “Strict Proof DAG” için eksik gösterimler

Silme ve `REPLACE` engelleri tek başına bir ispat DAG’ı kurmaz. Ayrıca gösterilmesi gerekenler:

1. Döngü ve öz-bağımlılık engeli.
2. Varsayımların bağımlılık boyunca doğru taşınması.
3. Her bağımlılığın belirli bir ifade sürümüne bağlanması.
4. Kanıtın kapsadığı alan ile iddianın alanının eşleşmesi.
5. Çürütülen veya hatalı motorla üretilen bir düğümün alt sonuçlarına etkisinin izlenmesi.
6. Statü yükseltmesinin yalnızca “en az bir olumlu deneme var” koşuluna indirgenmemesi.

Özellikle:

\[
\exists\ \text{başarılı deneme}
\quad\not\Rightarrow\quad
\text{iddianın tamamı doğrulandı}.
\]

Tek bir aralıkta doğrulanan eşitsizlik, bütün pozitif reel eksen için kurulmuş bir iddiayı yükseltemez.

**Değişmezlik ile geri çekilebilirlik de ayrılmalıdır:** geçmiş kayıt korunurken, güncel güven statüsü eklemeli denetim olaylarıyla değişebilmelidir.

### 3.4. Kâhin ve rol güvenliği

- SymPy çıktıları varsayımlar, tanım kümeleri ve dal seçimleriyle birlikte değerlendirilmelidir.
- Arb/FLINT’in sağlam aritmetiği, onu çağıran uygulama kodunu otomatik olarak sağlam yapmaz.
- İki motor aynı hatalı ayrıştırıcıyı veya aynı yanlış normalize edilmiş ifadeyi kullanıyorsa gerçek bağımsızlık sınırlıdır.
- Yetki kontrolü, modelin gönderebildiği `caller` metnine değil, güvenilir orkestratör kimliğine bağlanmalıdır.
- `R:FORMATTER` matematiksel ifadeyi değiştirebiliyorsa, biçimlendirmeden sonra ifade-kânıt bağının yeniden kontrol edilmesi gerekir.

Ayrıca karar tablosundaki şu iki cümle belirsizdir:

- “Bir sertifikasyon motoru `FAIL` verirse sonuç mutlak `FAIL`.”
- “Motorlar çelişirse `INCONCLUSIVE`.”

`PASS/FAIL` çelişkisinde hangisinin uygulandığı, rol ve sonuçların tam doğruluk tablosuyla belirtilmelidir.

---

## 4. Matematiksel denetim

### 4.1. Lehmer çifti: Sonnet’in R14 itirazı haklıdır

Sıfırı içeren bir top, pozitif veya negatif işaret sertifikası değildir. Top merkezlerinin işaret değiştirmesi de tek başına yeterli değildir.

R15’te bildirilen işaretler gerçekten dışa yuvarlatılmış, sıfırı dışlayan nokta değerlendirmelerine dayanıyorsa:

\[
Z(7005.05)<0,\qquad Z(7005.065)>0,
\]

\[
Z(7005.10)>0,\qquad Z(7005.11)<0
\]

süreklilik yoluyla iki ayrık aralıkta en az birer sıfır verir. **Bu onarımın matematiksel mantığı doğrudur.**

Ancak iki ayrıntı düzeltilmelidir:

- Listelenen sonlu ondalıklar kesin rasyoneldir; genel olarak **dyadik değildir**. Örneğin \(7005.05=140101/20\).
- `fmpq` değerinin Arb’ye dönüşümü tam sayıyı içerdiği garantili bir top üretmelidir. “Kesin rasyonel girdi”, her zaman sıfır yarıçaplı Arb gösterimi demek değildir.

Bunlar çözülebilir ayrıntılardır; fakat sertifika metni doğru terimleri kullanmalıdır.

### 4.2. Sargı sayımıyla basitlik: Geçerli alternatif, koşulları var

Argüman prensibi:

\[
\frac{1}{2\pi i}\oint_{\partial R}\frac{f'(s)}{f(s)}\,ds
=N_R-P_R
\]

eşitliğini verir; kökler ve kutuplar çokluklarıyla sayılır.

Her dikdörtgen için:

- Kontur üzerinde sıfır ve kutup bulunmadığı,
- Fonksiyonun gerekli meromorfluk koşulları,
- Kutup sayısının doğru ele alındığı,
- Sargı sayısının rigoröz hesaplandığı

gösterilmişse, bir bölgede **tam bir kök** bulunması ve o bölgede IVT ile bir kritik-doğru kökünün gösterilmesi, bu kökün basit olduğunu kanıtlar.

Dolayısıyla \(Z'\) üzerinden benzersizlik yerine sargı sayımına geçmek meşrudur.

Fakat sertifika; kullanılan fonksiyonu, dikdörtgenin yatay sınırlarını, yönelimini, kutup muhasebesini ve IVT köküyle bölge eşleşmesini açıkça taşımalıdır.

### 4.3. R16 hatası küçük bir regresyon değildir

Negatif yarıçap nedeniyle segmentin nokta topuna çökmesi, temel kapsama yükümlülüğünü bozar:

\[
\text{hesaplanan top}\supseteq f(\text{gerçek segment}).
\]

Bu içerme sağlanmıyorsa, sıfır-dışlama ve argüman kontrolü geçersiz olabilir.

Bu nedenle:

> “R15 dikdörtgenleri kısa olduğu için hataya hiç maruz kalmadı.”

ifadesi fazla güçlüdür. Kısa kenarlarda yanlış sonuç oluşmamış olabilir; fakat ters yönlü kenarlarda aynı kusurlu kod kullanıldıysa eski sertifikasyon gerekçesi yine sorunludur.

Doğru ifade:

> “R15 sonuçları düzeltilmiş motorla yeniden hesaplandı ve aynı değerler elde edildi.”

Onarım sonrası ayrıca şu özellikler sınanmalıdır:

- Segmentin parametrizasyonunu ters çevirmek argüman değişiminin işaretini ters çevirir.
- Kontur yönünü ters çevirmek sargı sayısının işaretini değiştirir.
- Kenarı bölmek toplam argüman değişimini korur.
- Hassasiyet artışı sertifikalı tam sayıyı değiştirmez.
- Çokluklu kök, sınır üzerindeki kök ve kutuplu örnekler doğru ele alınır.
- Bütçe tükenmesi veya sıfırı dışlayamama kesin sonuç üretmez.

Negatif yarıçapı sessizce noktaya indiren davranış da mümkünse alt seviyede **açık hata** üretmelidir. `abs` düzeltmesi, yarıçapın oluşturulduğu yerde uygundur; konturun yönelim bilgisi ayrıca korunmalıdır.

### 4.4. \([14,100]\to29\), hangi koşullarda \(N(100)=29\) olur?

Yerel bir dikdörtgen sayımı ile standart

\[
N(T)=\#\{\rho:\ 0<\Im\rho\le T,\ 0<\Re\rho<1\}
\]

aynı şey değildir.

“\(N(T)\) otomasyonu” demek için:

- Yatay genişliğin bütün ilgili kritik şeridi kapsadığı,
- Alt ve üst sınırdaki köklerin nasıl ele alındığı,
- Ortak panel sınırlarında kök kaybı veya çift sayım olmadığı,
- Başlangıç yüksekliğinin altındaki kök sayısının bilindiği

gösterilmelidir.

Özellikle \([14,100]\) sayımı, \(0<\Im\rho<14\) bölgesinin ayrıca hesaba katılması olmadan tek başına \(N(100)\) değildir.

Aynı FLINT ekosistemindeki kök tablosuyla eşleşme faydalı bir çapraz kontroldür; bütünüyle bağımsız doğrulama sayılmaz.

### 4.5. Boşluk ve top şişmesi

Sunulan merkezlerin farkı:

\[
7005.1005646726467216-7005.0628661749205814
=0.0376984977261402.
\]

R15’te bildirilen yeni aralık bu değeri içerir:

\[
[0.0376984965796510,\ 0.0376984980703128].
\]

Bu aralık gerçekten kök kapsamalarından türetilmişse, \( \text{boşluk}>0.0376 \) sonucuna yeterlidir. Doğru interval çıkarma:

\[
\gamma_2-\gamma_1\in[l_2-u_1,\ u_2-l_1].
\]

Eski yarıçapların tutarsızlığı ise ancak hangi kayıtların geri çekildiği veya yeni hesapla değiştirildiği açıkça işaretlenirse kapanır.

Top şişmesi konusunda beş örnek, **ampirik ölçekleme gözlemi** sağlayabilir; Arb’nin iç mekanizmasının teşhisi veya asimptotik yasa değildir. “Şişme oranı”nın payı ve paydası açıkça tanımlanmalı; giriş yarıçapı, hassasiyet ve kullanılan rutinle ilişkisi raporlanmalıdır.

### 4.6. PDE ve \(\Lambda\)

Eğer

\[
H_t+H_{zz}=0,\qquad G(x,t)=H(2x,t),
\]

ise

\[
G_t=H_t(2x,t),\qquad G_{xx}=4H_{zz}(2x,t),
\]

dolayısıyla

\[
G_t+\frac14G_{xx}=0.
\]

Zaman değişmediğinden ve reel uzamsal ölçekleme köklerin reel olma özelliğini koruduğundan, aynı aileler arasındaki bu dönüşüm \(\Lambda\)’yı değiştirmez.

**Bu matematiksel değerlendirmeyi onaylıyorum.** Literatür sınırları ise proje sonucu değildir; güncellik ve kaynak doğruluğu ayrı belgelenmelidir.

---

## 5. Kalibrasyon ve soak sonuçları

### 5.1. Clopper–Pearson hesabı doğru, yorumu sınırlı

Sıfır hata, sabit \(n\) ve uygun binom modeli altında tek taraflı %95 üst sınır:

\[
p_{\max}=1-0.05^{1/n}.
\]

Buna göre bildirilen yaklaşık değerler doğrudur:

- \(n=65\): **%4,504**
- \(n=60\): **%4,870**

Ancak:

1. Sonradan örneklem büyütme ihtimali, “eski havuzlanmış test de geçiyordu” denilerek giderilemez. Ayrı sınıf kapıları farklı bir karar kuralıdır.
2. İki ayrı %95 sınır otomatik olarak ortak %95 güven sağlamaz.
3. Aynı kontroller geliştirme sırasında tekrar kullanıldıysa, sonuç saha FAR’ı için bağımsız kalibrasyon değildir.
4. Korelasyonlu veya seçilmiş kontrol maddelerinde klasik binom yorumunun gerekçesi ayrıca verilmelidir.

Gerekli sonraki adım: **kilitlenmiş kod üzerinde, önceden belirlenmiş durma kuralıyla, bağımsız kör test kümesi.**

### 5.2. “%0 format reddi” kaliteyi tek başına ölçmez

Her şeyi kabul eden bir formatlayıcının ret oranı da sıfırdır. Ölçülmesi gerekenler:

- Gerçekten geçersiz çıktıları yakalama oranı.
- Geçerli çıktıları yanlış reddetme oranı.
- Formatlama sırasında anlam değişikliği.
- Eksik veya kesilmiş çıktının yanlış kabulü.
- Uçtan uca kayıt başarısı.

R17’deki 21 başarılı tur yararlı bir smoke/soak göstergesidir; düşük saha hata oranını kanıtlamaz. İdeal bağımsız Bernoulli varsayımında bile 21 denemede sıfır hata için tek taraflı %95 üst hata sınırı yaklaşık **%13,3**’tür.

### 5.3. Sızıntı ve log kaybı

“17 kalıpta eşleşme yok”, yalnızca o kalıpların eşleşmediğini gösterir. “18 eşleşme sınıflandırılarak zararsız bulundu” ise ayrı bir denetim sonucudur. “0 karantina artışı” da doğrudan “0 sızıntı” değildir.

Kaybolan eski loglar kod düzeltmesiyle geri kazanılmış olmaz. Bu nedenle eski truncation anlatısının geri çekilmesi doğrudur; ilgili koşu için **kanıt kaybı** etiketi korunmalıdır.

Küçük raporlama düzeltmeleri de gereklidir:

- 30,96 dakika, 30 dakikalık hedefi aşmıştır; “aşımsız” denmemelidir.
- R17’deki 35/35 muhtemelen veritabanı alt süitidir; 72/72 tam süitin yeni commit’te yeniden geçtiği anlamına gelmez.

### 5.4. Özgün sonuç üretimi

`novel_claims_promoted=0` açıkça belirtilmiş olması olumludur. Bunun anlamı:

> Sistem henüz özgün matematiksel sonuç üretme başarısı göstermemiştir.

Bu veri tek başına korumaların iyi olduğunu da kötü olduğunu da kanıtlamaz. Sistem doğru biçimde temkinli olabilir veya her şeyi reddeden bir yapıya dönüşmüş olabilir.

Dolayısıyla gelecekte yanlış kabule ek olarak **doğru sonuçları kabul etme yeteneği ve yanlış ret oranı** ölçülmelidir.

“Kendi kendini sertleştirme” iddiası da ölçülü tutulmalıdır: canlı koşuda hata bulunup düzeltilmesi, iyi bir mühendislik geri-bildirim döngüsüdür. Düzeltmenin ne ölçüde otonom yapıldığı bu belgelerden belirlenememektedir.

---

## 6. Kapanış için zorunlu koşullar

| Öncelik | Koşul | Kabul ölçütü |
|---|---|---|
| **P0** | R17 ifade kimliği | Farklı ifadelerin sessizce aynı iddiaya bağlanmadığını gösteren kod ve negatif testler |
| **P0** | Sargı motorunun sağlamlığı | Segment kapsaması, yönelim, dal takibi, kutup ve sınır koşullarının belgelenmesi |
| **P0** | Eski sertifikaların durumu | Hatalı motor sürümünün çıktılarının işaretlenmesi; düzeltilmiş sürümle izlenebilir yeniden üretim |
| **P1** | Kanıt paketi | R15–R17 içerikleri, kaynaklar, manifestler, ortam ve komutlar |
| **P1** | DAG ve yükseltme semantiği | İfade sürümü, kapsam, varsayım ve bağımlılık uyumunu sınayan testler |
| **P1** | R17 sonrası tam regresyon | Alt süit değil, nihai commit üzerindeki tüm testlerin isimli çıktısı |
| **P1** | Kalibrasyon | Kör dış örneklem, önceden belirlenmiş karar ve durma kuralları |
| **P2** | Lean ve rapor düzeltmeleri | Formal doğrulama ya gerçekten tamamlanmalı ya da açıkça kapsam dışına çıkarılmalı |

**Bu koşullar yerine getirilmeden “R14’ün tüm koşulları kapandı” ve “Faz 1 sertifikasyonu tamamlandı” ifadeleri kullanılmamalıdır.**

---

## 7. Faz 1 ve Faz 2 için rehberlik

### Faz 1: Daha çok sayımdan önce daha küçük güvenilir çekirdek

Öncelikli yatırım, daha büyük \(T\) değerlerinden önce **küçük ve ayrı bir sertifika denetleyicisi** olmalıdır.

Üretici motor karmaşık ve adaptif olabilir. Denetleyici ise yalnızca şunları kontrol etmelidir:

- Konturun doğru döşenmesi.
- Her segment için geçerli kapsama.
- Sıfır-dışlama.
- Argüman değişimlerinin tutarlı birleştirilmesi.
- Toplamın tek bir tam sayıyı belirlemesi.
- İddia, bölge, motor sürümü ve ortamın sertifikayla eşleşmesi.

`certified_proof: False` yaklaşımı abartıyı engellese de “makine hesabı asla ispat değildir” genellemesi matematiksel olarak doğru değildir. Sağlam aralık hesaplaması, açık bir teorem ve denetlenebilir sertifikayla **bilgisayar destekli ispat** oluşturabilir.

Daha iyi sınıflandırma:

- `NUMERICAL_OBSERVATION`
- `RIGOROUS_COMPUTATION`
- `COMPUTER_ASSISTED_PROOF`
- `FORMAL_PROOF`

Bu sınıflar güven varsayımlarını açıkça göstermelidir.

### Faz 2: Serbest hipotez üretimi, sıfır otomatik otorite

Kavram icadı sandboku başlayabilir; ancak doğrulanmış katalogdan ayrılmalıdır.

Önerilen sıra:

1. Bilinen sonuçları kör biçimde yeniden keşfetme.
2. Kontrollü oyuncak problemlerde özgün lemma üretme.
3. Küçük sonlu veya yerel analitik sonuçlar.
4. Daha sonra Hilbert–Pólya ve GUE bağlantıları.

Her hipotez için zorunlu alanlar:

- Kesin ifade ve varsayımlar.
- Mevcut literatürden farkı.
- Yanlışlanabilir sonuçları.
- Test edilen alan.
- Bulunan karşı örnekler.
- İspat boşluğu.
- RH’ye götürdüğü iddia edilen bağlantının ayrı gerekçesi.

**GUE benzerliği, çok sayıda doğru kök hesabı veya aday operatörün sayısal özdeğer uyumu RH ispatı değildir.** Yeni aksiyomlar altında elde edilen sonuçlar da standart varsayımlar altında ispatlanmış sonuçlarla birleştirilmemelidir.

---

## Son hüküm

Sonnet’in R14’teki matematiksel ihtiyatını esas olarak onaylıyorum. R15’te önerilen nokta işaretleri ve sargı sayımı, ilgili boşlukları kapatabilecek doğru yöntemlerdir. R16 ve R17 ise altyapının henüz “tamamlanmış güvenilir çekirdek” olarak değerlendirilmemesi gerektiğini göstermektedir.

**Kararım:**

> **Faz 0 için şartlı kabul; Faz 1 için sınırlı ve karantinalı devam; Faz 2 için yalnızca ayrı hipotez sandboku. Koşulsuz kabul ve sertifikasyon tamamlanma beyanı şimdilik onaylanmaz.**

Projenin en önemli sonraki adımı daha iddialı matematik üretmek değil, **her sonucun tam olarak hangi ifadeye, hangi varsayımlarla, hangi sertifika ve motor sürümüyle ait olduğunu tartışmasız biçimde güvenceye almaktır.**