# REINMANN — SİSTEMİN DEĞİŞMEZ MİMARİ ŞARTNAMESİ (ANAYASA)

Bu otonom matematiksel araştırma sistemi; Riemann Hipotezi ve benzeri Millennium problemlerinin gerektirdiği devasa akıl yürütme uzayını otonom olarak taramak, hipotez üretmek, formal ispat inşa etmek, üretilen iddiaları sistematik karşıt saldırılarla test etmek ve kalıcı hafızasını sürekli modele geri beslemek (flywheel) üzere kurgulanmış dağıtık bir çoklu ajan mimarisidir.

Sistem, ajanların durumsuz (stateless) birer hesaplama birimi olarak çalıştığı, durumun (state) ise yönlü etiketli bir çizgede (**Research Graph**) atomik olarak korunduğu olay güdümlü (event-driven) bir altyapı üzerinde işler.

---

## 1. Temel Altyapı ve Veri Katmanı

Sistemin ana omurgası, hesaplama yapan modeller ile hafızayı tutan veri tabanını kesin sınırlarla ayırır.

```
       [ STATELESS WORKER / AJAN HAVUZU ]
(Araştırmacı, Hipotez Üretici, Şüpheci, Matematikçi, Karşıtçı, Deneyselci)
       │                                     ▲
       │ Event Emit (Aksiyon / İddia)        │ Görev Tüketimi
       ▼                                     │
 ┌───────────┐                         ┌───────────┐
 │ Event Bus │                         │Task Queue │
 │ (Kafka /  │                         │(Temporal /│
 │  Streams) │                         │  Celery)  │
 └─────┬─────┘                         └─────▲─────┘
       │                                     │
       ▼                                     │ Görev Dağıtımı & Önceliklendirme
┌───────────────────────────────┐      ┌─────┴─────┐
│ Graph Writer / StateProcessor │      │ORKESTRATÖR│
└──────────────┬────────────────┘      │(Scheduler)│
               │ Atomik Yazma          └─────▲─────┘
               ▼                             │ Metrik & Darboğaz Akışı
 ┌───────────────────────────────────────────┴─────┐
 │                 RESEARCH GRAPH                  │
 │      (Kalıcı Durum: Neo4j / PostgreSQL AGE)     │
 └─────────────────────┬───────────────────────────┘
                       │ Salt Okuma & Analiz
                       ▼
                 ┌───────────┐
                 │  RAPORCU  │
                 │ (Analist) │
                 └───────────┘
```

### Research Graph (Kalıcı Durum Katmanı)

* **Genel Topoloji:** Sistem hafızası **Directed Labeled Multi-Graph** (Yönlü Etiketli Çizge) yapısındadır. İki düğüm arasında döngüsel veya çift yönlü ilişkiler (`EQUIVALENT_TO`, `CONTRADICTS`, `REVISES`, `ATTACKS`, `RELATED_TO`) bulunabilir.
* **İspat Alt Çizgeleri (Proof Subgraphs):** Genel grafiğin aksine, belirli bir teoreme veya lemmaya giden ispat adımları zinciri **katı bir Yönlü Çevrimsiz Çizge (Strict DAG)** olmak zorundadır. Bir ispat zincirinde döngüsel mantık ($L_n \rightarrow \dots \rightarrow L_n$) oluştuğunda bu durum sistem tarafından `CIRCULAR_REASONING_ERROR` olarak işaretlenir.

### Graph Writer / State Processor

* Event Bus üzerinden akan ham olayları dinleyen, doğruluğunu şema üzerinden teyit eden ve Research Graph'a atomik yazma işlemi gerçekleştiren bağımsız bir mikroservistir.
* Raporcu'dan tamamen ayrıdır; Raporcu çökse veya yeniden başlasa bile grafiğe veri akışı ve durum kaydı kesintisiz devam eder.

### Dağıtık Görev Kuyruğu (Task Queue) & Event Bus

* Ajanlar doğrudan birbirlerinin fonksiyonlarını çağırmaz. Her eylem bir olay (`CLAIM_POSTED`, `STEP_ATTACKED`, `GAP_FOUND`) olarak Event Bus'a düşer.
* Orkestratör bu olayları değerlendirerek yeni görevleri (`Task Queue`) yazar. Mantıksal görev kuyruğu, fiziksel GPU ve worker limitlerinden bağımsız olarak binlerce görevi tamponlayabilir.

---

## 2. Sistemin 9 Temel Ajan Rolü

### 2.1. Orkestratör (Central Orchestrator & Resource Manager)
Sistemin operasyonel, donanımsal ve mantıksal koordinatörüdür. Matematiksel doğruluğa kendisi karar vermez; araştırma operasyonunu optimize eder.
* **Kaynak Yönetimi:** GPU (6x T4 VRAM havuzu), CPU, RAM ve model bağlam (context window) kapasitelerini anlık izler.
* **Dinamik Ölçeklendirme:** GPU yükü düşükken kuyruktan yeni worker'lar başlatır; VRAM kritik seviyeye (%95+) ulaştığında kuyruğu dondurur.
* **Darboğaz Çözümü:** Birçok ispat dalının beklediği kilit bir lemmayı (`CRITICAL_BOTTLENECK`) tespit ettiğinde hesaplama kaynaklarını bu noktaya odaklar.
* **Duplicate Ajan Yönetimi:** Raporcu'nun duplicate uyarısı verdiği durumlarda, kapatılacak ajanın birikimini içeren `Merge Package` devralan ajana aktarılmadan kapatma işlemi yapmaz.
* **Kilitlenme Müdahalesi:** Matematikçi ile Karşıtçı arasındaki sonsuz döngüleri tespit eder, tıkanan hattın önceliğini düşürür ve alternatif yollara kaynak açar.
* **Source Access Gate:** Araştırmacı ve Şüpheci'nin internet erişim taleplerini teknik ve güvenlik süzgecinden geçirerek yönetir (`ONAYLI`, `SINIRLI`, `BEKLEMEDE`, `REDDEDİLDİ`).

### 2.2. Raporcu (Research Progress Analyst)
Research Graph üzerinde salt okuma (read-only) yetkisiyle çalışan analitik ajandır.
* **İlerleme Analizi:** Hangi lemmaların çözüldüğünü, hangi adımların açık kaldığını ve genel hedefe olan mesafeyi haritalandırır.
* **Durum Etiketleme:** Matematiksel iddiaların güncel statüsünü yönetir: `VERIFIED`, `STRONGLY_SUPPORTED`, `UNVERIFIED`, `QUESTIONABLE`, `FAILED`, `DISPROVED`.
* **Kök Hata Analizi:** İspatta kırılma yaşandığında ($A \rightarrow B \rightarrow C \rightarrow \text{Hata}$), hatanın hangi varsayımdan kaynaklandığını ve bu hatadan etkilenen tüm yan dalları çıkarır.
* **Duplicate Tespiti:** Aynı problem üzerinde aynı veya çok benzer yöntemle çalışan ajanları tespit eder.
* **Merge Package Hazırlığı:** Kapatılacak ajanın ara adımlarını, başarısız denemelerini, kaynaklarını ve açık sorularını paketler.
* **Doğrulayıcı Entegrasyonu:** Doğrulayıcı'dan gelen kısmi sonuçları (`PARTIAL_RESULT`) ve yeni lemmaları alarak sistemin yeni çalışma odağını belirler.

### 2.3. Araştırmacı (Researcher)
Sistemin keşif motorudur; doğrudan formal ispat üretmez, Hipotez Üretici için ham matematiksel malzeme toplar ve geliştirir.
* **Literatür Taraması:** Orkestratör onaylı kapı üzerinden makaleleri, preprintleri ve akademik veri tabanlarını inceler.
* **Disiplinlerarası Bağlantılar:** Problemi çözebilecek farklı matematik alanlarındaki gizli bağıntıları araştırır.
* **Başarısızlık Madenciliği:** Daha önce elenmiş yaklaşımların hangi eksik varsayım yüzünden çöktüğünü analiz ederek alternatif patikalar önerir.
* **Deneyselci Kullanımı:** Bir fonksiyon ailesinde sezdiği örüntülerin doğrulanması için Deneyselci'ye parametrik test talebi iletir.
* **İletişim Sınırı:** Bulgularını doğrudan Matematikçi'ye iletemez; çıktısını Hipotez Üretici'ye, Şüpheci'ye ve Raporcu'ya sunar.

### 2.4. Hipotez Üretici (Hypothesis Generator)
Araştırmacının keşiflerini kesin, test edilebilir matematiksel araştırma nesnelerine dönüştürür.
* **Formülasyon:** Muğlak fikirleri açık önermelere, ara lemmalara, genellemelere veya eşdeğer ifadelere dönüştürür.
* **Girdi Ayrıştırma:** Tanımları, koşulları ($A_1, A_2, \dots$) ve hedeflenen iddiayı matematiksel kesinlikle yazar.
* **Şüpheci Kapısı:** Ürettiği her hipotezi önce Şüpheci'ye gönderir. `ACCEPTED` onayı almayan hiçbir hipotezi Matematikçi'ye aktarmaz.
* **Revizyon:** Şüpheci'den gelen `REVISION_REQUIRED` uyarılarına göre koşulları daraltır veya hipotezi geri çeker.

### 2.5. Şüpheci (Skeptic / Epistemic Auditor)
Sistemin epistemik ve metodolojik kalite kontrol mekanizmasıdır. İspat çürütmez; bilginin kaynağını, dayanaklarını ve varsayımlarını sorgular.
* **Temel Soru:** *"Bu iddia, kaynak veya deney gerçekten söylendiği kadar sağlam mı?"*
* **Örtük Varsayım Avı:** Metinlerdeki *"açıkça görülür"*, *"genellikle"*, *"kolayca çıkarılabilir"* gibi gerekçelendirilmemiş mantıksal atlamaları yakalar.
* **Kaynak Denetimi:** Araştırmacı'nın getirdiği bir sonucun orijinal kaynakta gerçekten ispatlanıp ispatlanmadığını ve geçerlilik koşullarını kontrol eder.
* **Deneysel Sonuç Sınırı:** Deneyselci'nin karşı örnek bulamamasını "ispat" sanma yanılgısını engeller; ampirik verinin genelleştirilmesini sınırlar.
* **Durum Bildirimi:** İkili yerine çoklu durum bildirir: `YANLIŞ`, `YETERSİZ DESTEKLENMİŞ`, `BELİRSİZ`, `ARAŞTIRILMAYA DEĞER`, `GÜÇLÜ ŞEKİLDE DESTEKLENMİŞ`.

### 2.6. Matematikçi (Mathematician / Theoretical Core)
Sistemin teorik çekirdeği ve ispat inşacısıdır.
* **İspat Ağacı Kurgulama:** Büyük problemleri alt problemlere ve bağımlı lemmalara böler ($T \rightarrow L_1, L_2, L_3$).
* **Formal Geliştirme:** Tanımları kesinleştirir; tümevarım, çelişki, değişken dönüşümü, eşdeğer formülasyon veya bilinen teoremlere indirgeme tekniklerini uygular.
* **Deneyselci İletişimi:** Bir lemmanın sınır şartlarından emin olamadığında Deneyselci'ye özel durum hesaplama görevi verir.
* **Karşıtçı ile Çekişme:** Tamamladığı ispat taslaklarını (`PROOF V1`) doğrudan Karşıtçı'nın saldırısına açar.
* **Zorunlu Ayrım:** Raporlarında **KANITLANAN**, **KANITLANMAYAN** ve **ARAŞTIRMA FİKRİ** katmanlarını kesinlikle birbirinden ayırır.

### 2.7. Karşıtçı (Adversarial / Red Team)
Matematikçinin ürettiği her adımı kırmak için çalışan aktif saldırı ajanıdır.
* **Kırılma Noktası Arama:** İspatın sonucuna değil, her çıkarım adımına ($A \implies B$) ayrı ayrı saldırır.
* **Sınır Durum ve Karşı Örnek:** Sınır değerleri (0, negatifler, sonsuz, dejenerik durumlar, ekstrem simetriler) test eder. Karşı örnek bulmak için Deneyselci'ye doğrudan hedefli tarama görevi verir.
* **Açık Bildirimi (`GAP_FOUND`):** Matematikçi'ye açık, yapılandırılmış bir saldırı raporu gönderir. Hatanın nerede olduğunu, hangi koşulun ihlal edildiğini ve varsa karşı örneği belirtir.
* **Hata Bulunamama Prensibi:** Hata bulamadığında *"İspat doğrudur"* demez; *"Mevcut saldırı kapsamında açık tespit edilemedi"* der (`VERIFIED` veremez).

### 2.8. Deneyselci (Experimentalist / Computational Lab)
Sistemin hesaplamalı matematik laboratuvarıdır.
* **Tetiklenme Şartı:** Kendi inisiyatifiyle bağımsız deney başlatamaz. Sadece üç ajanın çağrısıyla çalışır (Araştırmacı, Matematikçi, Karşıtçı).
* **Yöntem Havuzu:** Exhaustive search, sembolik cebirsel hesaplama, Monte Carlo / rastgele örnekleme, parametre taraması ve uç durum simülasyonları (SymPy, mpmath, Arb, C++).
* **Ampirik İlke:** Elde ettiği sonuç ne kadar kusursuz olursa olsun bunu matematiksel kanıt olarak sunamaz; *"Belirtilen aralıkta karşı örnek bulunamadı"* şeklinde nesnel veri üretir.

### 2.9. Doğrulayıcı (Verifier / Deep Refutation & Discovery)
Sistemin en ağır, bağımsız ve kapsamlı denetim aşamasıdır. Sürekli çalışmaz; özel doğrulama fazlarında tetiklenir.
* **Preemptive Kaynak:** Devreye girdiğinde Orkestratör rutin araştırmaları dondurur; GPU ve model kaynaklarının en büyük kısmını Doğrulayıcı'ya tahsis eder.
* **Bütünsel Çizge Taraması:** Yalnızca son ispatı değil; Research Graph'taki tüm başarısız denemeleri, ara lemmaları, çürütmeleri ve bağımlılıkları inceler.
* **Çürütme Odaklılık:** *"Doğrulamak için önce mümkün olan en güçlü şekilde çürütmeye çalış"*. Karşıtçı'nın hiç denemediği teorik saldırı yollarını kurgular.
* **Kısmi Sonuç Kurtarma (`PARTIAL_RESULT`):** Ana problem çözülemese dahi kesinleşen bir ara lemma veya eşdeğerliği Raporcu'ya teslim eder; araştırma bu yeni sağlam noktadan devam eder.
* **Akıllı Rollback:** İspatta hata bulursa araştırmayı sıfırlamaz; hatanın türediği kök düğüme sistemi geri çeker, hatalı daldan türeyen düğümleri budar.

---

## 3. İletişim Protokolü, İzin Matrisi ve Model İzolasyonu

### 3.1. İletişim Matrisi
| Rol | Doğrudan Talep Gönderdiği Roller | Okuma Yaptığı Kaynaklar | Ağ / İnternet Erişimi |
| --- | --- | --- | --- |
| **Orkestratör** | Tüm Ajanlar (Yönetim, Görev, Kaynak) | Task Queue, Event Bus, Raporcu | Gatekeeper / Yönetici |
| **Raporcu** | Orkestratör, Araştırmacı, Matematikçi, Karşıtçı | Event Bus, Research Graph, Doğrulayıcı | Yok |
| **Araştırmacı** | Hipotez Üretici, Şüpheci, Deneyselci | Research Graph (Raporcu ile), Gate | **Var** (Onaylı) |
| **Hipotez Üretici** | Şüpheci | Araştırmacı, Research Graph | Yok |
| **Şüpheci** | Hipotez Üretici, Araştırmacı | Araştırmacı, Hipotez Üretici, Deneyselci, Gate | **Var** (Onaylı) |
| **Matematikçi** | Karşıtçı, Deneyselci | Research Graph, Şüpheci (Onaylı Hipotezler) | Yok |
| **Karşıtçı** | Matematikçi, Deneyselci | Matematikçi, Research Graph | Yok |
| **Deneyselci** | Yalnızca talep açan ajana döner | Talep açan ajanın parametreleri | Yok |
| **Doğrulayıcı** | Raporcu, Orkestratör (Teorik okuma: Mat./Karşıtçı) | Research Graph'ın Tamamı | Yok |

### 3.2. Epistemik Çeşitlilik (Model Kör Noktası İzolasyonu)
* **Matematikçi (Model Ailesi A - Formal/Math Odaklı):** Düşük sıcaklık ($T = 0.2$), katı adım türetimi, lemma parçalama.
* **Karşıtçı (Model Ailesi B - Genel Muhakeme/Red-Team):** Yüksek varyans ($T = 0.7$), yaratıcı açık arama, boundary-case kurgusu.
* **Deneyselci (Ayrık Python / C++ Runtime):** Deterministik motorlar (SymPy, mpmath, Arb, C++ brute-force).
* **Doğrulayıcı (Model Ailesi C - En Yüksek Parametreli Model):** Monte Carlo Tree Search (MCTS) veya Beam Search tabanlı derin arama, küresel çürütme ve bağımsız yeniden inşa.

---

## 4. Araştırma ve Çekişmeli Doğrulama Akışı & Tetikleme Skoru

### Dinamik Verifier Tetikleme Skoru
Doğrulayıcı körü körüne yalnızca bir zaman eşiğiyle tetiklenmez. Orkestratör çok değişkenli bir tetikleme skoru hesaplar:

$$\text{TriggerScore} = w_1 \cdot \text{Coverage} + w_2 \cdot \text{Diversity} + w_3 \cdot \text{Criticality} + w_4 \cdot \text{Stagnation} - w_5 \cdot \text{OpenAssumptions}$$

* **Coverage:** İncelenen ispat adımlarının yüzdesi.
* **Diversity:** Gerçekleştirilen saldırı türlerinin entropisi.
* **Criticality:** Lemmanın grafikteki merkeziliği (kaç alt dalın bağlı olduğu).
* **Stagnation:** Karşıtçı'nın son $N$ döngü boyunca yeni bir açık üretememesi.
* **Open Assumptions:** İspatın henüz doğrulanmamış dış kabullere olan bağımlılık sayısı.

---

## 5. Doğrulayıcı Çıktıları, Rollback ve Formal Katman

### 5.1. Akıllı Rollback Mekanizması
$$L_1 \longrightarrow L_2 \longrightarrow L_3 \longrightarrow L_4 \longrightarrow L_5$$
Eğer Doğrulayıcı $L_3 \rightarrow L_4$ adımında ölümcül bir mantık hatası bulursa:
1. $L_1$ ve $L_2$ düğümleri geçerliliğini korur.
2. Sistem $L_2$ düğümüne geri çekilir (rollback).
3. $L_3, L_4, L_5$ düğümleri `REFUTED` olarak etiketlenir, gerekçe yazılır ve bu dal budanır.
4. Matematikçi, $L_2$'den dallanacak alternatif bir ispat patikası üretmeye yönlendirilir.

### 5.2. Kısmi Sonuç Kurtarma (`PARTIAL_RESULT`)
Ana teorem çözülemese dahi kesinleşen bir ara lemma veya eşdeğerlik Raporcu'ya teslim edilir; bağımsız bir teorem düğümü olarak tescil edilip araştırma buradan devam eder.

### 5.3. Formal Doğrulama Katmanı (Lean 4 / Isabelle)
`FULL_SOLUTION_CANDIDATE` statüsüne gelen bir ispat:
1. Formal ispat asistanlarının (Lean 4, Isabelle veya Coq) anlayacağı sözdizimine dönüştürülür.
2. Formal sistemin çekirdeği (kernel) ispatı doğrular (`kernel-check`).
3. Formal kontrolden başarıyla geçen paket, insan matematikçilerin inceleyebileceği nihai aday raporuna dönüştürülür.

---

## 6. Sürekli Öğrenme (Model Flywheel) ve Terfi Kapısı

Research Graph üzerinde biriken başarılı (`Chosen`) ve başarısız (`Rejected`) süreçler sentetik bir eğitim fabrikasına dönüştürülür:
* Multi-Turn Hata Düzeltme Formatı: (Problem → Hatalı Adım → Karşıtçı Saldırısı → Düzeltilmiş İspat).
* DPO / KTO / SFT eğitimi.
* **Benchmark Promotion Gate:** Model terfi ettiğinde Research Graph sıfırlanmaz; yeni model önceki grafiği ve açık lemmaları devralır.
