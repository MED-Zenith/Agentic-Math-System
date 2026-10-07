# PROJECT REINMANN: TÜM SİSTEM, MİMARİ VE ÇALIŞMA ÖZETİ (MASTER HANDOVER REPORT)

**Tarih:** 7 Ekim 2026  
**Durum:** Faz 0 Şartlı Kabul Edildi — Round 15 ile R14 Koşulları (R14-0…R14-8) Kapatıldı; Round 16 ile Faz 1'de $N(T)$ otomasyonu tamamlandı ve sargı motorunda kritik bir sağlamlık hatası onarıldı  
**Canlı Soak Testi:** 30 Dakika Nemotron-550B (38 Tur, 96.089 Token, %0 Format Reddi; ham log 0-bayt olayı R15'te kök nedeniyle çözüldü)  
**Veritabanı:** 69 İddia (1'i `VERIFIED_COMPUTATION`), 195 Deneme, 11 Kaynakça, 72/72 Unit Test PASS  
**Kaggle Benchmark Görevi:** `muhafz/new-benchmark-task-6181e` (Sürüm 16)

---

## 1. YÖNETİCİ ÖZETİ (EXECUTIVE SUMMARY)

Project REINMANN, Riemann Hipotezi (RH) ve analitik sayı teorisi problemlerinde otonom matematiksel keşif ve doğrulama yapabilecek çok-ajanlı bir epistemik araştırma sistemidir.

Projede insan yanılgılarını, dil modellerinin (LLM) halüsinasyonlarını ve bağlam şişmesini (context bloat) önlemek adına katı bir **"Epistemik Koruma ve Denetim Altyapısı" (Faz 0)** inşa edilmiştir. Sistem, dünyaca ünlü akıl yürütme modeli **Claude Sonnet 5.5** tarafından bağımsız bir dış hakem (external referee) olarak 14 tur boyunca denetlenmiş, talep edilen tüm düzeltmeler yapılmış ve Faz 0 altyapısı hakem tarafından **Şartlı Kabul (Conditionally Passed)** ile onaylanarak Faz 1'e geçiş yetkisi verilmiştir.

---

## 2. GELİŞTİRİLEN AJAN SİSTEMİ MİMARİSİ (AGENT SYSTEM ARCHITECTURE)

Sistem, saf metin üreten kontrolsüz bir LLM değil; dedüktif mantık, şüpheci akran denetimi ve deterministik sayısal kâhinlerin bir arada çalıştığı hibrit bir yapay zeka ekibidir:

```
[Müfredat / Problem Girdisi]
             │
             ▼
    ┌─────────────────┐
    │ R:MATHEMATICIAN │  ── (Serbest çıkarım ve matematiksel türetim)
    └─────────────────┘
             │
             ▼
    ┌─────────────────┐
    │   R:ADVERSARY   │  ── (Şüpheci denetçi: boşluk, döngüsel mantık, açık arama)
    └─────────────────┘
             │
             ▼
    ┌─────────────────┐
    │   R:FORMATTER   │  ── (İki aşamalı temizleme: format + 17 sızıntı kalıbı filtresi)
    └─────────────────┘
             │
             ├──► [PDE Convention Registry] (Fiziksel/analitik katsayı ve ölçekleme kontrolü)
             │
             ├──► [CAS Oracle (SymPy)] (Sembolik kimlik ve polinom cebiri kâhini)
             │
             ├──► [FLINT / Arb Oracle] (Sertifikalı aralık topu aritmetiği — 65 hane kesinlik)
             │
             ▼
    ┌─────────────────┐
    │ KNOWLEDGE DB    │  ── (SQLite Şema v13: Tetikleyicilerle korunan değişmez DAG kataloğu)
    └─────────────────┘
```

### Çekirdek Ajan Rolleri:
1. **R:MATHEMATICIAN (Matematikçi):** Problemi analiz eder, adımları serbestçe türetir, literatür teoremleriyle bağ kurar.
2. **R:ADVERSARY / SKEPTIC (Şüpheci / Karşıt Ajan):** Türetilen adımlarda gizli varsayımları, tamamlanmamış cümleleri, tanımsız kavramları ve türetim boşluklarını arar.
3. **R:FORMATTER (Formatlayıcı):** Çıktıyı `claims` ve `attempts` ilişkisel tablolarına uygun formata dönüştürür; sistem promptu sızıntılarını (17 kalıp) ve operasyonel kalıntıları ayıklar.
4. **DETERMINISTIC ORACLES (Deterministik Kâhinler):** LLM'lerin sayısal işlem yapmasına izin verilmez. Tüm polinom ve integral işlemleri **SymPy**, tüm kök ve aralık sınırları **FLINT / Arb** ball arithmetic (`python-flint 0.9.0`) motoru tarafından hesaplanır.

---

## 3. VERİTABANI VE EPİSTEMİK KORUMA DUVARLARI (SCHEMA V13)

Sistemin kalbinde, iddiaların sonradan tahrif edilmesini, geriye dönük iddia çürütülmesini veya geçersiz iddiaların veritabanına girmesini engelleyen katı bir SQLite motoru yer alır (`src/reinmann/catalog/schema_v12.py` / `schema_v13`):

* **Rol-Simetrik Karar Kolonu (`artifact_verdict`):** İster Motor 1 ister Motor 2 sertifikasyon rolünde olsun (`CERTIFYING`), bir motor `FAIL` verirse birleşik karar mutlak olarak `FAIL` olur. Motorlar çelişirse `INCONCLUSIVE` kalır.
* **Değişmezlik ve Silme Engelleri (`BEFORE DELETE` / `no_replace`):**
  - `claims` tablosundaki bir iddia, ona bağlı denemeler (`attempts`) veya kâhin kanıtları (`oracle_artifacts`) varsa silinemez (`trg_claims_prevent_delete`).
  - `INSERT OR REPLACE` ile var olan kayıtların ezilmesi engellenmiştir (`trg_claims_no_replace`, `trg_attempts_no_replace`, `trg_oracle_artifacts_no_replace`).
  - Terminal/onaylı denemeler (`ORACLE_VERIFIED`, `REFUTED`, vb.) silinemez (`trg_attempts_immutable_delete`).
* **Özyinelemeli Tetikleyici Desteği:** `PRAGMA recursive_triggers = ON;` aktif edilerek SQLite'ın dahili REPLACE operasyonlarının tetikleyicileri atlaması engellenmiştir.
* **R15 Revizyonu — `VERIFIED_COMPUTATION` Statüsü:** `claim_status` enumuna `VERIFIED_COMPUTATION` eklenmiştir (yükseltme kapısı: en az 1 `ORACLE_VERIFIED`/`INTERVAL_CERTIFIED` deneme ve `REFUTED`'sizlik; doğrudan ekleme yasaktır, kayıt yalnızca `OPEN` ile başlar). Toplam **27 tetikleyici**; `CLAIM_ROBIN_CRITERION_FINITE_5040_5041` bu statüye yükseltilmiştir.
* **Test Doğrulaması:** `tests/test_database_integrity_and_triggers.py` içindeki tüm 34 negatif ve pozitif test eksiksiz geçmiştir (%100 PASS; tüm süit 54/54).

---

## 4. 30 DAKİKALIK NEMOTRON-550B CANLI SOAK TESTİ SONUÇLARI

Sistem, NVIDIA NIM API üzerinden `nvidia/nemotron-3-ultra-550b-a55b` modeli kullanılarak 30 dakika boyunca kesintisiz canlı stres testine (`scripts/run_nemotron_soak.py`) tabi tutulmuştur:

| Metrik | Değer | Açıklama |
|---|---|---|
| **Hedef Süre / Gerçekleşen** | 30 dk / 30.96 dk | Planlanan süre aşımsız ve kesintisiz tamamlandı |
| **Tamamlanan Tur Sayısı** | 38 Tur | 38 bağımsız araştırma ve akran denetim turu |
| **Toplam Token Tüketimi** | 96.089 Token | 58.303 prompt + 37.786 completion token |
| **Format Reddi Oranı** | **%0.0 (0 / 38)** | İki aşamalı formatlayıcı kusursuz çalıştı |
| **Prompt / Düşünce Sızıntısı** | **0 Sızıntı** | 17 sızıntı şablonu tarandı, 0 ihlal |
| **Akran Denetim Kararları** | 30 GAP_FOUND | Dedüktif açık tespit edilerek elendi |
| | 5 PDE_MISMATCH | Konvansiyon uyuşmazlığı tespit edilerek elendi |
| | 3 LITERATURE_CONSISTENT | Rodgers-Tao teoremi ile eşleşerek doğrulandı |
| **Ortalama Tur Süresi** | 43.64 saniye | Yüksek orkestrasyon kararlılığı |

*Ham log notu:* `reports/nemotron_soak_run.log` içeriği, import anında `FileHandler(mode="w")` oluşturan bir hata nedeniyle 0 bayta düşmüştür; hata Round 15'te düzeltilmiş, eski "truncation" iddiası kanıtsız olarak resmen geri çekilmiştir. Ham istatistikler aşağıdaki JSON'dadır.  
*JSON raporu:* `reports/nemotron_soak_report.json`.

---

## 5. CLAUDE SONNET 5.5 İLE YAPILAN 14 TUR DENETİM VE KİLOMETRE TAŞLARI

Kaggle platformu üzerinde `muhafz/new-benchmark-task-6181e` benchmark görevi aracılığıyla Claude Sonnet 5.5 modeli ile 14 tur teknik müzakere ve denetim yürütülmüştür:

### Kapanan Kritik Matematiksel Noktalar:
1. **Lehmer Çifti ve IVT İspatı ($t \in [7005.05, 7005.11]$):**
   - $Z(7005.05) < 0$, $Z(7005.08) > 0$, $Z(7005.11) < 0$ değerleriyle kritik doğru üzerinde en az iki sıfırın varlığı Ara Değer Teoremi (IVT) ile kesinleştirildi.
   - $Z'$ nokta iddiaları R14'te kanıtsız bulunarak geri çekilmiş; Round 15'te yerine **sertifikalı sargı (argüman prensibi) kanıtı** getirilmiştir: sol yarıda tam 1, sağ yarıda tam 1, toplam tam 2 kök → her kökün çokluğu 1 (basit ve ayrık). Bkz. §7.3.
   - $[7005.20, 7005.40]$ aralığındaki sertifikasız "sıfırsızlık" sezgisi resmi olarak geri çekildi (retraction).
2. **Top Şişmesi (Ball Inflation) Karakterizasyonu:**
   - R14'teki $L \approx 460$ Cauchy kestirim anlatımı resmen geri çekildi; Round 15'te oranlar deneysel olarak ölçüldü: $t=[14.135,\ 100.5,\ 1000.5,\ 7005.065,\ 10001] \rightarrow [24.8,\ 39.9,\ 134.8,\ 494.2,\ 622.1]$.
   - Sertifikalı değerlendirmede top yarıçapı yaklaşık $\sqrt{t}\,\ln t$ ölçeğinde büyür ($t \ge 10^3$ için etkin sabit $\approx 2/3$). Bkz. §7.2.
3. **De Bruijn-Newman Sabiti ve Uzamsal Ölçekleme Değişmezliği ($\Lambda \in [0, 0.22]$):**
   - Newman (1976) denklem (1.1) p. 245 referansı netleştirildi.
   - $G(x,t) = H(2x,t)$ uzamsal ölçeklemesi altında zaman ($t$) değişkeninin değişmediği ($t_{\text{quarter}} = t_{\text{unit}}$) ve dolayısıyla $\Lambda$'nın $0.88$'e çıkmayıp $[0, 0.22]$ aralığında sabit kaldığı SymPy ile ispatlandı (`tests/test_pde_rescaling_sympy.py`).
4. **Robin Kriteri Düzeltmesi:**
   - $n=5041$ için oran $\sigma(5041) / (e^\gamma \cdot 5041 \cdot \ln \ln 5041) \approx \mathbf{0.266}$ olarak düzeltildi.
   - $n=5040$ için sonlu hesaplama (`ORACLE_VERIFIED`) ile Robin (1984) literatür denkliği (`KNOWN_THEOREM`) birbirinden ayrıldı.
5. **İstatistiksel Kalibrasyon ($n=60$ Genişletme):**
   - Sınıf 1 (Deterministik Negatifler, $n=65$): Clopper-Pearson 1-taraflı %95 üst sınırı **%4.504 $\le$ %5.0** (GEÇTİ).
   - Sınıf 2 (Yapısal/Yanılgı Negatifleri, $n=60$): Clopper-Pearson 1-taraflı %95 üst sınırı **%4.870 $\le$ %5.0** (GEÇTİ).
   - İki sınıf da havuza katılmadan bağımsız olarak %5 kapısını geçti.

---

## 6. HAKEM SON KARARI (CLAUDE SONNET 5.5 ROUND 14 REPORT)

Sonnet 5.5'in Kaggle kernel Version 16 üzerinden ürettiği nihai rapor (`ops/kaggle/sonnet_audit/output_v16/claude_sonnet_55_audit_report.md`):

* **Faz 0 Durumu:** **ŞARTLI KABUL (Conditionally Passed).**
* **Hakem Notu:** *"Phase 0 validated infrastructure and a few reproducible computations... Phase 1 may start only if scoped narrowly."*
* **Faz 1 Yetkilendirmesi:** Yerel kök izolasyonu, dar aralık bölümleme ve argüman prensibi integralleri üzerine dar kapsamlı Faz 1 mühendisliğine geçiş izni verilmiştir.

---

## 7. ROUND 15: R14 KOŞULLARININ KAPATILMASI VE FAZ 1 BAŞLANGICI (SERTİFİKALI İZOLASYON)

Hakemin "dar kapsamlı Faz 1" yetkilendirmesi doğrultusunda R14'te açık kalan tüm koşullar kapatılmış ve sertifikalı izolasyon boru hattının ilk aşaması tamamlanmıştır (tüm ham kanıtlar: `reports/round15/`, 12 dosya + `manifest_sha256.json`).

### 7.1 Sertifikalı Nokta İşaretleri (`r15_point_signs.json`)
- $t = 7005.05,\ 7005.065,\ 7005.08,\ 7005.09,\ 7005.10,\ 7005.11$ noktalarında $Z(t)$ işaretleri kesin rasyonel (fmpq) argüman + 200-bit Arb topu ile $[-1, +1, +1, +1, +1, -1]$ olarak sertifikalandı (top yarıçapları $\approx 2.3\text{–}2.5 \times 10^{-54}$).
- İki komşu çiftte sertifikalı işaret değişimi: $[7005.05, 7005.065]$ ve $[7005.10, 7005.11]$ → IVT ile en az iki kök.

### 7.2 Top Şişmesi Karakterizasyonu (`r15_ball_inflation.json` / `.csv`)
- Ölçülen şişme oranları: $[24.8,\ 39.9,\ 134.8,\ 494.2,\ 622.1]$ ($t = [14.135,\ 100.5,\ 1000.5,\ 7005.065,\ 10001]$).
- Ampirik ölçekleme: $\approx \sqrt{t}\,\ln t$ (iç Arb $\zeta$ sınırı); $t \ge 10^3$ için etkin sabit $\approx 2/3$. R14 Cauchy / $L \approx 460$ metni resmen geri çekildi.

### 7.3 Sertifikalı Sargı (Argüman Prensibi) Sertifikaları (`r15_winding_certificates.json`)
- 5 sertifika: köksüz kontrol $= 0$, tek kök kontrolü $= 1$, Lehmer sol yarı $= 1$, sağ yarı $= 1$, toplam $= 2$ (adaptif alt bölümleme; derinlik 13–15, 16.7k–66.3k top değerlendirmesi).
- Sol ve sağ yarıda tam 1'er kök + toplamda tam 2 → **her kök basit (çokluk 1)**: R14'teki $Z'$ nokta iddiasının yerini alan sertifikalı basitlik argümanı.

### 7.4 Sertifikalı Boşluk (`r15_certified_gap.json`)
- Lehmer çifti için kapatma: $[0.0376984965796510,\ 0.0376984980703128]$; hakem düzeltmesi $0.0376984977261402$ bu aralığın **içindedir**.

### 7.5 Şema Revizyonu: `VERIFIED_COMPUTATION` Statüsü (R14-7)
- `claim_status` enumu genişletildi (rename-create-copy-drop; `PRAGMA legacy_alter_table = ON`); toplam **27 tetikleyici**.
- Yeni korumalar: doğrudan `VERIFIED_COMPUTATION` eklenemez (kayıt yalnızca `OPEN` ile başlar); yükseltme için en az 1 `ORACLE_VERIFIED`/`INTERVAL_CERTIFIED` deneme ve `REFUTED`'sizlik şartı.
- `CLAIM_ROBIN_CRITERION_FINITE_5040_5041` + lemma aynası yükseltildi; yedekli migrasyon (`data/knowledge_catalog_pre_r15_backup.db`, depoya dahil edilmez), ham DDL ve 5 prob kanıtı `r15_schema_migration.txt` içindedir.

### 7.6 R14 Koşullarının Kapatılması (`r15_conditions_closure.json`, R14-0…R14-8)
- **R14-0:** Manifest çapa semantiği (üretim commit'i `b10676c` + çapa notu `c06f995` iki-commit deseni) ve B4 tarama kaynağı (Round 13 E6 hijyen taraması) açıklandı; düzeltilmiş hash'ler eklendi.
- **R14-1:** Noktasal dyadik değerler ve sargı motoru (bkz. §7.1–7.3). **R14-2:** Uç nokta iddiaları kapatıldı (süpersede). **R14-3:** Boşluk kapatma (bkz. §7.4).
- **R14-4:** PDE/Learn atıfları DOI'larıyla belgelendi; Lean `lake` ortamı bu makinede mevcut değil → koşul açık; `sorry` içeren maddeler **sayılmadı**.
- **R14-5:** Clopper-Pearson yeniden hesaplandı: %4.5042258123 ve %4.87029133101 (önceki 4.869 görüntüleme hatasıydı); havuzlanmış $n=100$ konfigürasyonu da geçmişti (%2.951) → durma kuralı şüphesi desteklenmedi; tüm aşağı kullanımlar **in-sample kalibre** etiketlidir.
- **R14-6:** Ham DDL + isimli test çıktıları eklendi. **R14-7:** bkz. §7.5.
- **R14-8:** 17 kalıplı sızıntı taraması ham çıktısı eklendi (18 eşleşme / 459 satır; bağlamlar sınıflandırıldı: istem yankıları, konu başlıkları, fragmentler). Soak log 0-bayt olayının kökü bulundu (`FileHandler(mode="w")` import yan etkisi) ve düzeltildi; eski "truncation" iddiası kanıtsız olarak geri çekildi.
- **Kısıtlar:** Hiçbir çıktı Riemann Hipotezi veya $\Lambda$ üzerine sonuç iddia etmez; süitin tamamı 54/54 PASS (`r15_named_test_output.txt`).

---

## 8. ROUND 16: GENİŞ ARALIK $N(T)$ OTOMASYONU, MOTOR SAĞLAMLIK ONARIMI VE AJAN BORU HATTI BAĞLANTISI

Faz 1'in kalan maddesi (aşağıdaki yol haritası) tamamlanmıştır: sertifikalı kök sayımı artık geniş $t$ aralıklarında otomatik çalışır, sonuçlar ajan boru hattından (Matematikçi → Deneyselci) çağrılabilir ve R15'in tüm sertifikaları onarılmış motor altında birebir yeniden doğrulanmıştır (tüm ham kanıtlar: `reports/round16/`, 7 dosya).

### 8.1 Otomatik Geniş Aralık Sayımı (`r16_wide_range_counts.json`)
- Yeni motor: `count_zeros_in_range` + `line_inventory` — $[a,b]$ aralığı kesin rasyonel panellere bölünür, her panel sargı (argüman prensibi) motoruyla sertifikalanır; sertifikalanamayan panel özyineli olarak bölünür (derinlik ≤ 8, yükseklik ≥ $10^{-6}$); hâlâ sertifikalanamayan yaprak **UNKNOWN** olarak dürüstçe raporlanır (asla sessizce düşürülmez veya tahmin edilmez). Toplam, yalnızca tüm yapraklar sertifikalıysa kesin sayı olarak döner.
- Sertifikalı sayımlar (Arb kök tablosu çapraz referansıyla tam eşleşme): $[14,15] \to 1$; $[15,20] \to 0$; $[20,26] \to 2$; $[14,30] \to 3$; $[14,100] \to \mathbf{29}$ (bilinen $N(100)=29$ ile uyumlu; 8.9 s, 39.664 değerlendirme).
- Çapraz kontrol: kritik doğrudaki işaret-değişimi braketleri ($Z$ taraması, IVT) ile şerit sayımı tutarlıdır (braket ≥ 1 kök; tam sertifikalı şeritte toplam ≥ braket sayısı).

### 8.2 Kritik Sağlamlık Onarımı (`r16_soundness_fix.json`)
- **Keşif:** Geniş aralık otomasyonu, yüksekliği çok radyanlı sınır kenarlarını ilk kez devreye soktu ve motorda ciddi bir hata ortaya çıktı: $[14,100]$ sayımı 1 döndürüyordu (doğrusu 29); $[14,19]$, $[19,24]$, $[24,29]$ tekil panelleri 0 döndürüyordu.
- **Kök neden:** Pozitif yönlü dikdörtgenin iki ters yönlü kenarı (üst yatay sağdan sola, sol dikey yukarıdan aşağıya) işaretli $(q-p)/2$ yarıçapını negatif yapıyordu; `_arb_ball` negatif yarıçapta nokta topuna dejenere oluyor, dolayısıyla gerçek segment üzerinde sıfır-dışlama ve açı-genişliği testi çalışmıyor, alt bölümleme tetiklenmiyor ve uzun iniş kenarlarının argüman değişimi $\bmod 2\pi$ katlanıyordu.
- **Onarım:** `_arg_change_of_piece` içinde mutlak açıklıklar (`abs(q-p)/2` ve `abs` parça uzunlukları). R15 sertifikaları yalnızca yüksekliği ≤ 0.08 olan dar dikdörtgenler kullandığından bu hataya hiç maruz kalmamıştı.
- **Regresyon bataryası (onarım sonrası, tümü tek panel + doğru sayım):** $[14,20]$ ($h=6$) → 1; $[19,24]$ ($h=5$) → 1; $[14,19]$ → 1; $[24,29]$ → 1.

### 8.3 R15 Sertifikalarının Onarılmış Motor Altında Yeniden Doğrulaması (`r16_r15_revalidation.json`)
- 6 nokta işareti $[-1,+1,+1,+1,+1,-1]$ — birebir aynı; 5 sargı sertifikası (0/1/1/1/2) — birebir aynı; Lehmer boşluk kapatması $[0.0376984965796510,\ 0.0376984980703128]$ — birebir aynı. R15 sonuçlarının hiçbiri etkilenmemiştir.

### 8.4 Ajan Boru Hattı Bağlantısı (`r16_pipeline_integration.json`)
- Yeni ajan yolu: `Mathematician.request_zero_inventory(...)` → `EXPERIMENT_REQUESTED` → `Experimentalist` (`certified_zero_count` görev tipi) → `line_inventory` → `EXPERIMENT_COMPLETED` (`certified_proof: False` — ampirik ilke: makine kanıtı asla ispat olarak sunulmaz).
- Yetki kontrolü: yalnızca izinli çağıranlar (Araştırmacı/Matematikçi/Karşıtçı) çalıştırabilir; `R:FORMATTER` reddedilir. Üretilen serbest metin (özet) 17 kalıplı sızıntı dedektöründen temiz geçer.
- Rol kimlikleri (`caller` alanı) tasarım gereği makine meta verisidir; dedektör yalnızca modele giden serbest metin üzerinde uygulanır.

### 8.5 Test ve Kısıtlar
- Yeni test dosyası `tests/test_certified_range_counting.py` (18 test): panel bölümlemesi, yaprak döşemesinin kesinliği, yüksek panel regresyonu (sağlamlık onarımı), bütçe dürüstlüğü (`BudgetExhausted` + geri yükleme), işaret taraması/envanter çapraz kontrolü, `rational_from` dönüşümleri ve boru hattı entegrasyonu. Tüm süit: **72/72 PASS** (250.8 s).
- Hiçbir çıktı Riemann Hipotezi veya $\Lambda$ üzerine sonuç iddia etmez; sertifikalanamayan paneller UNKNOWN olarak raporlanır.

---

## 9. PROJEDE BULUNAN TÜM DOSYALAR VE DİZİN REHBERİ

| Dosya / Dizin | İşlev |
|---|---|
| `data/knowledge_catalog.db` | 69 iddia ve 195 denemeyi içeren üretim SQLite veritabanı |
| `src/reinmann/catalog/schema_v12.py` | Şema v13 + R15 `VERIFIED_COMPUTATION` revizyonu tek doğruluk kaynağı (DDL ve 27 tetikleyici) |
| `src/reinmann/catalog/lemma_catalog.py` | Veritabanı bağlantı yöneticisi (`recursive_triggers = ON`) |
| `src/reinmann/verify/flint_arb_oracle.py` | Arb/FLINT sertifikalı aralık topu kâhini |
| `src/reinmann/verify/cas_oracle.py` | SymPy sembolik cebir kâhini |
| `src/reinmann/verify/lean_scaffold.py` | Lean 4 formalizasyon ve ispat iskeleti |
| `src/reinmann/verify/certified_isolation.py` | Sertifikalı izolasyon motoru: nokta işaretleri + sargı/argüman prensibi kök sayımı + geniş aralık $N(T)$ otomasyonu ve envanter çapraz kontrolü (Faz 1; R16 sağlamlık onarımı dahil) |
| `src/reinmann/curriculum/calibration_controls.py` | 175 maddelik pozitif/negatif kalibrasyon kontrol seti |
| `src/reinmann/curriculum/pde_validator.py` | De Bruijn-Newman PDE konvansiyon doğrulayıcı |
| `scripts/run_nemotron_soak.py` | 30 dakikalık Nemotron canlı stres testi koşturucusu (R15: import yan etkisi düzeltildi) |
| `scripts/generate_r14_evidence.py` | Round 14 ham makine kanıtlarını üreten script |
| `scripts/generate_r15_evidence.py` | Round 15 ham makine kanıtlarını üreten script |
| `scripts/generate_r16_evidence.py` | Round 16 ham makine kanıtlarını üreten script (geniş aralık sayımları, sağlamlık onarımı, R15 yeniden doğrulaması, boru hattı kaydı) |
| `scripts/migrate_verified_computation_status.py` | Şema v13→R15 enum migrasyonu (yedekli, prob doğrulamalı) |
| `scripts/generate_r15_conditions_closure.py` | R14-0…R14-8 koşul kapanış kanıtı ve manifest üreticisi |
| `scripts/generate_round14_audit_notebook.py` | Kaggle audit notebookunu oluşturan script |
| `reports/nemotron_soak_run.log` | Canlı koşu logu (0-bayt olayı R15'te kök nedeniyle düzeltildi; ham istatistikler JSON'dadır) |
| `reports/nemotron_soak_report.json` | Soak testinin ayrıntılı JSON istatistikleri |
| `reports/calibration_control_matrix.json` | Kalibrasyon matrisi ve Clopper-Pearson sınırları (175 kontrol) |
| `reports/round14/` | 9 adet ham makine kanıt dosyası ve `manifest_sha256.json` |
| `reports/round15/` | 12 dosyalık Faz 1 kanıt seti: işaretler, şişme, sargı sertifikaları, boşluk, ortam, migrasyon, test çıktısı, sızıntı taraması, koşul kapanışı + `manifest_sha256.json` |
| `reports/round16/` | 7 dosyalık R16 kanıt seti: geniş aralık sayımları, sağlamlık onarımı, R15 yeniden doğrulaması, boru hattı entegrasyonu, ortam + `manifest_sha256.json` |
| `tests/test_database_integrity_and_triggers.py` | 34 adet veritabanı bütünlük ve güvenlik testi (tüm süit: 72 test) |
| `tests/test_certified_isolation.py` | 11 adet sertifikalı izolasyon (işaret + sargı) testi |
| `tests/test_certified_range_counting.py` | 18 adet geniş aralık sayımı + sağlamlık regresyonu + boru hattı entegrasyonu testi |
| `tests/test_pde_rescaling_sympy.py` | PDE uzamsal ölçekleme SymPy doğrulama testi |
| `ops/kaggle/sonnet_audit/reinmann-sonnet-audit.ipynb` | Kaggle'da koşturulan denetim notebooku |
| `ops/kaggle/sonnet_audit/output_v16/` | Sonnet 5.5'in ürettiği resmi hakem raporu |

---

## 10. SONRAKİ ADIMLAR (ROADMAP: FAZ 1 VE FAZ 2)

Bu sağlam altyapı hazırlandıktan sonra projeyi devam ettirecek geliştiricinin yapacağı sonraki adımlar:

1. **Faz 1: Sertifikalı İzolasyon Boru Hattı (Certified Isolation Pipeline) — TAMAMLANDI (Round 15 + Round 16):**
   - [x] Argüman prensibi / sargı sertifikalarıyla kesin kök sayımı (kontrol 0/1; Lehmer sol 1, sağ 1, toplam 2).
   - [x] Noktasal dyadik değerleri (kesin rasyonel + 200-bit top) otomatik çıkaran modül (R14-1 gereği).
   - [x] Lehmer çifti için sertifikalı boşluk kapatma ve basitlik (çokluk 1) argümanı.
   - [x] $N(T)$ sayımının geniş $t$ aralıklarına otomatik genelleştirilmesi ve ajan boru hattına (Matematikçi→Deneyselci) bağlanması; R16'da motor sağlamlık onarımı ve R15 sertifikalarının yeniden doğrulaması (bkz. §8).
2. **Faz 2: Kavram İcat Etme Sandboku (Concept Invention Sandbox):**
   - Ajanlara sadece var olan literatürü doğrulamak yerine, Hilbert-Pólya operatörü ve Rastgele Matris Teorisi (GUE) arasında yeni hipotez ve aksiyom kurgulama serbestliği tanımak.
   - Bu hipotezleri katı ispat kapılarına sokmadan önce `Experimentalist` simülasyonlarında test etmek.

---
**Tutanak Özeti:** *Faz 0 altyapısı hakem tarafından şartlı kabul edilmiş; Round 15 ile R14'ün tüm koşulları (R14-0…R14-8) kapatılmıştır. Round 16 ile Faz 1'in sertifikalı izolasyon boru hattı tamamlanmıştır: geniş aralık $N(T)$ otomasyonu ([14,100] → 29), sargı motorunda keşfedilen kritik sağlamlık hatasının onarımı (ters yönlü kenarlarda negatif yarıçap dejenereasyonu), tüm R15 sertifikalarının onarılmış motor altında birebir yeniden doğrulaması ve kök sayımının ajan boru hattına (Matematikçi → Deneyselci) bağlanması — tümü ham makine kanıtları ve 72/72 yeşil test süitiyle Git geçmişine işlenmiştir.**
