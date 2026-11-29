# REINMANN Evrim Yol Haritası (Evolution Roadmap)

Bu doküman, REINMANN otonom matematiksel araştırma sisteminin mevcut yapılandırılmış mimarisinden gelecekteki verifier-güdümlü policy eğitimine ve çoklu-model formal proof search mimarisine evrim aşamalarını tanımlar.

---

## 1. Mimari Genel Bakış (Architecture Diagram)

```mermaid
flowchart TD
    subgraph DiscoveryLayer["Keşif & Sezgi Katmanı (Speculation Graph / Free Reasoning)"]
        LLM_MATH["R:MATHEMATICIAN (MathProbe / Scratchpad)"]
        JOURNAL["Discovery Journal (Negative Memory & Obstacles)"]
        LLM_MATH -->|Self-Check & Claims| SCH_VAL["Schema Validator Middleware"]
        JOURNAL -.->|Negative Context / Prompt Enjection| LLM_MATH
    end

    subgraph FormalLayer["Biçimselleştirme Katmanı (Decoupled Formal Proving)"]
        SCH_VAL -->|Extract Valid Claims| LLM_FORM["R:FORMALIZER (Lean 4 Code Gen)"]
        LLM_FORM --> LEAN_GATE["Formal Verification Gate (Lean 4 Kernel Check)"]
    end

    subgraph DefenseMatrix["Doğrulama ve Epistemik Filtreleme (Verification Firewall)"]
        SCH_VAL -->|Propositions / Certificates| FW["Verification Firewall (NC-1 .. NC-16)"]
        LEAN_GATE -->|Kernel Checked AST| FW
        ORACLE["CAS / Arb Oracle (Certified Intervals & Exact Identities)"] --> FW

        NC_CHECK{"16 Negatif Kontrol Matrisi<br/>(NC-9 .. NC-16 Active)"}
        FW --> NC_CHECK
        NC_CHECK -- "İhlal / Safsata" --> LOG_FAIL["Discovery Journal Log<br/>(OBSTACLE / FAILED_ROUTE)"]
    end

    subgraph GroundTruthDAG["Kesin Kanıt Katmanı (Strict Proof DAG)"]
        NC_CHECK -- "Sertifikalı Geçiş" --> PROOF_DAG["Research Graph (Proof DAG: VERIFIED)"]
        PROOF_DAG --> CATALOG[("Knowledge Catalog (SQLite + FTS5)")]
    end
```

---

## 2. Evrim Aşamaları (Evolution Stages)

### 1. Aşama: Mevcut Sistem (In-Context Search & Deterministic Defense)
- **Tanım:** LLM modelleri hazır ağırlıklarla (in-context / prompt-based) kullanılır. Serbest akıl yürütme `MathProbe` şeması ile toplanır; 16 negatif kontrol matrisi (NC-1 .. NC-16), Lean 4 kapısı ve CAS/Arb oracel'ı ile filtrelenir. Başarısızlıklar `DiscoveryJournal` bileşeninde kalıcı hale getirilir.
- **Gereksinimler:**
  - *Veri:* Mevcut analitik bilgi kataloğu (`data/knowledge_catalog.db`).
  - *Donanım:* Standart CPU / yerel vLLM veya bulut API (Ollama / OpenRouter / NIM).
  - *Süre:* Tamamlandı.
- **Başarı Metriği:** Negatif kontrol testlerinde 16/16 sıfır sızıntı; Proof DAG'a sıfır false-positive terfisi.
- **REINMANN Uyumu:** Epistemik izolasyon ve tek yönlü filtre anayasası %100 korunur.

---

### 2. Aşama: Process Reward Model (PRM) Entegrasyonu
- **Tanım:** Her ispat adımını (`step_i`) yerel olarak puanlayan ve ölü rotaları erken aşamada budayan adım-adım ödül modeli.
- **Gereksinimler:**
  - *Veri:* Math-Step / PRM800K veri setleri + REINMANN negatif kontrol adım etiketleri (~50K adım).
  - *Donanım:* 1x A100/H100 (veya 2x L40S) 48-72 saat eğitim.
  - *Süre:* 2-3 hafta veri kürasyonu ve fine-tuning.
- **Başarı Metriği:** Yanılgılı ispat dallarının Lean/CAS aşamasına gelmeden %80'inin erken tespiti.
- **REINMANN Uyumu:** Firewall yükünü hafifletir; serbest keşif alanında arama ağacını daraltır.

---

### 3. Aşama: SFT Fine-Tuning (`Qwen2.5-Math-7B-Base`)
- **Tanım:** Taban matematik modelinin Analitik Sayılar Teorisi, de Bruijn-Newman sabiti, Dirichlet L-fonksiyonları ve zorunlu JSON şemaları (`math_probe_v1`) ile SFT ile eğitilmesi.
- **Gereksinimler:**
  - *Veri:* ~20.000 yüksek kaliteli, adım adım analitik ispat örneği; 5.000 negatif kontrol karşıt-örneği.
  - *Donanım:* 4x A100 80GB (LoRA veya full fine-tune), ~24 saat.
  - *Süre:* 1 hafta.
- **Başarı Metriği:** `math_probe_v1` şema uyumunda %99.5 başarı; `sorry` ve örtük RH ifadelerini üretmeme oranında %95+ düşüş.
- **REINMANN Uyumu:** Model çıktısı doğrudan sisteme güven vermez; ancak Firewall'a giren aday kalitesi artar.

---

### 4. Aşama: GRPO / RL ile Verifier-Güdümlü Policy Eğitimi
- **Tanım:** Modeli sohbet veya insan beğenisi ile değil; yalnızca Lean 4 kernel doğrulaması, SymPy/Arb aralık sertifikası ve Firewall geçişi ile ödüllendiren Reinforcement Learning (GRPO) eğitimi.
  ```text
  Ödül Fonksiyonu:
    + 1.0 : Lean 4 kernel-check passed
    + 0.8 : Certified CAS interval / identity
    - 1.0 : sorry / sorryAx kullanımı
    - 2.0 : Firewall Negative Control ihlali (NC-9..NC-16)
    - 0.5 : Şema hatası (FORMAT_REJECTION)
  ```
- **Gereksinimler:**
  - *Veri:* 5.000 formalize edilebilir analitik lemmanın problem ortamı.
  - *Donanım:* 8x H100 80GB kümesi, Ray/vLLM RL altyapısı, 5-7 gün.
  - *Süre:* 3-4 hafta.
- **Başarı Metriği:** Sertifikalı teorem düğümü üretim oranında 5 kat artış.
- **REINMANN Uyumu:** En saf haliyle "Verifier-First" felsefesi: Model insanı ikna etmeye değil, matematiksel çekirdeği tatmin etmeye optimize olur.

---

### 5. Aşama: İki-Model Mimarisi (`REINMANN-MATHΩ` 7B + `REINMANN-FORMALIZER` 7B)
- **Tanım:** Matematikçi ile formalizasyon mühendisinin ağırlık seviyesinde ayrılması:
  1. `R:MATHEMATICIAN (7B)`: Doğal dil + LaTeX analitik sezgi, strateji, lemmalaştırma.
  2. `R:FORMALIZER (7B)`: DeepSeek-Prover veya Qwen-Coder tabanlı katı Lean 4 AST çeviricisi.
- **Gereksinimler:**
  - *Veri:* FormaliseMath / MiniF2F / Mathlib4 hizalama veri setleri.
  - *Donanım:* 2x RTX 4090 veya 2x A100 (çıkarım için), T4x2 dağıtımı.
  - *Süre:* 2 hafta sistem entegrasyonu.
- **Başarı Metriği:** Matematiksel fikirlerin Lean 4 koduna hatasız derlenme oranında %75+ başarı.
- **REINMANN Uyumu:** Görev ayrımı ilkesini model seviyesinde güvenceye alır.

---

### 6. Aşama: Ölçekleme (32B / 70B Modeller)
- **Tanım:** Uzun bağlamlı karmaşık integral dönüşümleri, mollifier optimizasyonları ve çok adımlı operatör teorisi kanıtları için 32B/70B sınıfı prover modellerinin devreye alınması.
- **Gereksinimler:**
  - *Veri:* Geniş ölçekli Lean 4 Mathlib repository corpus'u.
  - *Donanım:* Çoklu GPU sunucu kümesi (4x-8x H100 veya A100).
  - *Süre:* 1-2 ay.
- **Başarı Metriği:** Hardy $Z(t)$ kritik doğru sıfır oranları ve de Bruijn-Newman üst sınırlarında yeni doğrulanmış analitik lemmalar.
- **REINMANN Uyumu:** Model büyüse dahi Firewall kuralları ve epistemik duvarlar asla gevşetilmez.
