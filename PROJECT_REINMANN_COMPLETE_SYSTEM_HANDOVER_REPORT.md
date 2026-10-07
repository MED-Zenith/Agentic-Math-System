# PROJECT REINMANN: TÜM SİSTEM, MİMARİ VE ÇALIŞMA ÖZETİ (MASTER HANDOVER REPORT)

**Tarih:** 7 Ekim 2026  
**Durum:** Faz 0 Altyapısı Tamamlandı — Claude Sonnet 5.5 Tarafından Şartlı Kabul Edildi (Conditionally Passed)  
**Canlı Soak Testi:** 30 Dakika Nemotron-550B (38 Tur, 96.089 Token, %0 Format Reddi, %0 Sızıntı)  
**Veritabanı:** 69 İddia, 195 Deneme, 11 Kaynakça, 30/30 Unit Test PASS  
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
* **Test Doğrulaması:** `tests/test_database_integrity_and_triggers.py` içindeki tüm 30 negatif ve pozitif test eksiksiz geçmiştir (%100 PASS).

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

*Ham log dosyası:* `reports/nemotron_soak_run.log` (315 satır).  
*JSON raporu:* `reports/nemotron_soak_report.json`.

---

## 5. CLAUDE SONNET 5.5 İLE YAPILAN 14 TUR DENETİM VE KİLOMETRE TAŞLARI

Kaggle platformu üzerinde `muhafz/new-benchmark-task-6181e` benchmark görevi aracılığıyla Claude Sonnet 5.5 modeli ile 14 tur teknik müzakere ve denetim yürütülmüştür:

### Kapanan Kritik Matematiksel Noktalar:
1. **Lehmer Çifti ve IVT İspatı ($t \in [7005.05, 7005.11]$):**
   - $Z(7005.05) < 0$, $Z(7005.08) > 0$, $Z(7005.11) < 0$ değerleriyle kritik doğru üzerinde en az iki sıfırın varlığı Ara Değer Teoremi (IVT) ile kesinleştirildi.
   - Sıfır 6709 için $Z'(\gamma_1) = +0.4145... > 0$ ve Sıfır 6710 için $Z'(\gamma_2) = -0.4270... < 0$ hesaplanarak sıfırların basit (simple) ve ayrık olduğu kanıtlandı.
   - $[7005.20, 7005.40]$ aralığındaki sertifikasız "sıfırsızlık" sezgisi resmi olarak geri çekildi (retraction).
2. **Top Genişlemesi ve Efektif Lipschitz Katsayısı ($L \approx 460$):**
   - FLINT'in aralık topu değerlendirmesinde karmaşık düzlem diskindeki Cauchy kestirimlerinden kaynaklanan $L \approx 460$ büyümesi analitik olarak modellendi.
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

## 7. PROJEDE BULUNAN TÜM DOSYALAR VE DİZİN REHBERİ

| Dosya / Dizin | İşlev |
|---|---|
| `data/knowledge_catalog.db` | 69 iddia ve 195 denemeyi içeren üretim SQLite veritabanı |
| `src/reinmann/catalog/schema_v12.py` | Şema v13 tek doğruluk kaynağı (DDL ve tetikleyiciler) |
| `src/reinmann/catalog/lemma_catalog.py` | Veritabanı bağlantı yöneticisi (`recursive_triggers = ON`) |
| `src/reinmann/verify/flint_arb_oracle.py` | Arb/FLINT sertifikalı aralık topu kâhini |
| `src/reinmann/verify/cas_oracle.py` | SymPy sembolik cebir kâhini |
| `src/reinmann/verify/lean_scaffold.py` | Lean 4 formalizasyon ve ispat iskeleti |
| `src/reinmann/curriculum/calibration_controls.py` | 150 maddelik pozitif/negatif kalibrasyon kontrol seti |
| `src/reinmann/curriculum/pde_validator.py` | De Bruijn-Newman PDE konvansiyon doğrulayıcı |
| `scripts/run_nemotron_soak.py` | 30 dakikalık Nemotron canlı stres testi koşturucusu |
| `scripts/generate_r14_evidence.py` | Round 14 ham makine kanıtlarını üreten script |
| `scripts/generate_round14_audit_notebook.py` | Kaggle audit notebookunu oluşturan script |
| `reports/nemotron_soak_run.log` | 30 dakikalık canlı koşunun ham çalışma logu |
| `reports/nemotron_soak_report.json` | Soak testinin ayrıntılı JSON istatistikleri |
| `reports/calibration_control_matrix.json` | Kalibrasyon matrisi ve Clopper-Pearson sınırları |
| `reports/round14/` | 9 adet ham makine kanıt dosyası ve `manifest_sha256.json` |
| `tests/test_database_integrity_and_triggers.py` | 30 adet veritabanı bütünlük ve güvenlik testi |
| `tests/test_pde_rescaling_sympy.py` | PDE uzamsal ölçekleme SymPy doğrulama testi |
| `ops/kaggle/sonnet_audit/reinmann-sonnet-audit.ipynb` | Kaggle'da koşturulan denetim notebooku |
| `ops/kaggle/sonnet_audit/output_v16/` | Sonnet 5.5'in ürettiği resmi hakem raporu |

---

## 8. SONRAKİ ADIMLAR (ROADMAP: FAZ 1 VE FAZ 2)

Bu sağlam altyapı hazırlandıktan sonra projeyi devam ettirecek geliştiricinin yapacağı sonraki adımlar:

1. **Faz 1: Sertifikalı İzolasyon Boru Hattı (Certified Isolation Pipeline):**
   - Hardy Z fonksiyonunun köklerini sadece Ara Değer Teoremi ile değil, kontur integrali / Argüman Prensibi ($N(T)$ sayımı) ile aralıktaki kesin kök sayısını vererek izole etmek.
   - Sonnet'in R14-1'de belirttiği noktasal dyadik değerleri otomatik çıkaran modülü yazmak.
2. **Faz 2: Kavram İcat Etme Sandboku (Concept Invention Sandbox):**
   - Ajanlara sadece var olan literatürü doğrulamak yerine, Hilbert-Pólya operatörü ve Rastgele Matris Teorisi (GUE) arasında yeni hipotez ve aksiyom kurgulama serbestliği tanımak.
   - Bu hipotezleri katı ispat kapılarına sokmadan önce `Experimentalist` simülasyonlarında test etmek.

---
**Tutanak Özeti:** *Projenin tüm motoru, fren sistemi, veritabanı kilitleri, hakem müzakereleri ve canlı testleri başarıyla tamamlanmış, belgelenmiş ve dondurulmuştur.*
