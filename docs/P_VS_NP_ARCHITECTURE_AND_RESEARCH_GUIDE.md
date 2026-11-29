# REINMANN — P vs NP ve Hesaplamalı Karmaşıklık Otonom Araştırma Sistemi: Mimari ve Kullanım Kılavuzu

Bu doküman, **Project REINMANN** otonom matematiksel araştırma ajan sisteminin mevcut **Riemann Hipotezi (RH)** altyapısı üzerine inşa edilen, geriye dönük %100 uyumlu **P vs NP ve Hesaplamalı Karmaşıklık (Computational Complexity)** araştırma mimarisini ayrıntılarıyla belgelemektedir.

---

## 1. Tasarım Felsefesi ve Anayasal Bütünlük

P vs NP uzantısı, REINMANN sisteminin temel epistemik anayasasından tek bir milim sapmadan iki alanlı (`domain="rh"` | `"p_vs_np"` | `"all"`) otonom araştırma yürütür:

1. **Tek Tip Değişmezler (`INV-01`–`INV-32`):** Mevcut 32 anayasal değişmez, `EventBus`, deterministik `fold.Graph` katmanı, 11 anayasal rol (`R:ORCHESTRATOR` … `R:LIBRARY_CURATOR`), 5-model `RaceModel` + `FallbackModel` yönlendiricisi, `VerificationCertificate` SHA-256 sertifikasyonu ve SQLite v12/v13 tetikleyicileri korunmuştur.
2. **Üç Büyük Karmaşıklık Engeli (Three Great Complexity Barriers):** P vs NP literatüründeki bilinen yanlış ispat tuzakları sistem düzeyinde birincil sınıf engellere (`ComplexityBarrierGate` + `NC-17`..`NC-22`) dönüştürülmüştür:
   - **Görelileştirme Engeli (Relativization Barrier — Baker–Gill–Solovay 1975)**
   - **Doğal İspatlar Engeli (Natural Proofs Barrier — Razborov–Rudich 1997)**
   - **Cebirselleştirme Engeli (Algebrization Barrier — Aaronson–Wigderson 2009)**
3. **Çift Graf Epistemik Güvenlik Duvarı (`SpeculationGraph` -> `VerificationFirewall` -> `ResearchGraph`):** Hiçbir keşif adayı deterministik kâhin doğrulaması (`SYMBOLIC_IDENTITY`, `EXACT_ARITHMETIC`, `LEAN_KERNEL`) ve engel denetimi olmadan kanıt grafına terfi edemez.
4. **Döngüsel ve Koşulsuz İddia Yasağı:** Ne `R:MATHEMATICIAN`, ne `LLM` şemaları (`math_probe_v1.Claim`), ne de `ComplexityBarrierGate` hiçbir koşulda koşulsuz `P != NP` veya `P = NP` ilanına izin vermez (`is_sufficient_for_p_neq_np: bool = False`).

---

## 2. Epistemik Model, Hata Türleri ve Negatif Kontroller (`NC-17`–`NC-22`)

### 2.1 Koşullu Statüler (`src/reinmann/graph/model.py`)

`NodeStatus` ve `SpeculationStatus` enumlarına P vs NP literatürüne özgü koşullu statüler eklenmiştir:

| Enum Üyesi | Anlamı |
| :--- | :--- |
| `KNOWN_CONDITIONAL_ON_P_NEQ_NP` | Sonuç $P \neq NP$ varsayımına koşullu olarak doğrudur (ör. Mahaney teoremi / Kriptografik OWF türevleri). |
| `KNOWN_CONDITIONAL_ON_ETH` | Üstel Zaman Hipotezine (Exponential Time Hypothesis) koşulludur. |
| `KNOWN_CONDITIONAL_ON_SETH` | Güçlü Üstel Zaman Hipotezine (Strong ETH) koşulludur. |
| `KNOWN_CONDITIONAL_ON_NP_NOT_IN_PPOLY` | Tekbiçimli olmayan devre ayrımına ($NP \not\subseteq P/\mathrm{poly}$) koşulludur. |

### 2.2 Negatif Kontroller ve İstisna Hiyerarşisi (`src/reinmann/graph/model.py` & `firewall.py`)

`ImplicitPvsNPAssumptionError(ImplicitRHAssumptionError)` ile birlikte **6 yeni P vs NP negatif kontrolü (`NC-17`–`NC-22`)** `VerificationFirewall.verify_negative_controls()` içinde zorunlu kılınmıştır:

| Kontrol | İstisna Sınıfı | Yakaladığı Hata / Yanılsama | İzin Verilen Geçerli Durum |
| :--- | :--- | :--- | :--- |
| **NC-17** | `RelativizingArgumentError` | Baker–Gill–Solovay (1975) uyarınca köşegenleştirme/simülasyon gibi görelileşen (`relativizes=True`) tekniklerin $P \neq NP$ için yeterli gösterilmesi. | `relativizing_exempt=True` (ör. Ilango/Williams/IP=PSPACE tarzı görelileşmeyen teknik). |
| **NC-18** | `NaturalProofsBarrierError` | Razborov–Rudich (1997) uyarınca `constructive=True` ve `large=True` olan bir özellik ile $TC^0$, $NC^1$, $ACC^0$ veya $P/\mathrm{poly}$ gibi PRF üretebilen sınıflarda ayrım iddia edilmesi. | $AC^0$, $AC^0[p]$ veya monoton devreler (`PRF_INCAPABLE_CLASSES`) için alt sınırlar ya da küçüklük/yapıcı olmama muafiyeti. |
| **NC-19** | `AlgebrizingBarrierError` | Aaronson–Wigderson (2009) uyarınca polinomal genişletme altında cebirselleşen (`algebrizes=True`) argümanlarla $P \neq NP$ veya $NP \not\subseteq BPP$ iddia edilmesi. | Cebirselleşmeyen (`non_algebrizing_exempt=True`) argüman veya $IP = PSPACE$ tarzı bilinen pozitif/dar alt sınıf sonuçları. |
| **NC-20** | `MonotoneToGeneralCircuitOverreachError` | Razborov (1985) monoton devre alt sınırından ($CLIQUE$, $mSIZE$) veya Tardos (1988) üstel boşluğundan genel $P/\mathrm{poly}$ devre alt sınırı çıkarılması. | Açıkça monoton devre sınıfı (`monotone_scope=True`) ile sınırlandırılmış teorem. |
| **NC-21** | `HeuristicSATTimeAsComplexityProofError` | CDCL/DPLL deneysel çalışma süreleri veya sonlu $n \le k$ taramaları üzerinden asimptotik $P \neq NP$ veya ETH ispatı iddia edilmesi. | `EmpiricalEvidence` / sonlu tanık doğrulaması (`UNSAT` sertifikası) olarak kalması. |
| **NC-22** | `PolynomialHierarchyCollapseOverreachError` | Karp–Lipton (1980) teoremi ($NP \subseteq P/\mathrm{poly} \implies PH = \Sigma_2^P$) üzerinden koşulsuz çelişki ve $P \neq NP$ çıkarılması. | `KNOWN_CONDITIONAL_ON_NP_NOT_IN_PPOLY` veya açık koşullu çıkarım bayrakları. |

Buna ek olarak `VerificationFirewall.compile_obligations()` ve `promote_to_proof()`, `IMPLICIT_PVSNP_PATTERNS` düzenli ifadeleriyle (ör. `assume p != np`, `since p != np`, `p != np follows trivially`) döngüsel varsayımları `ImplicitPvsNPAssumptionError` ile durdurur; `src/reinmann/llm/schemas/math_probe_v1.py` içindeki `Claim.validate_no_unconditional_rh` ise LLM JSON çıkışlarında `p != np is proven` / `p = np is proven` ifadelerini şema aşamasında reddeder.

---

## 3. Üç Büyük Engel Kapısı (`ComplexityBarrierGate`)

Dosya: `src/reinmann/gate/complexity_barrier_gate.py`

`ComplexityBarrierGate`, herhangi bir karmaşıklık sınıfı ayırma stratejisini üç engel katmanından geçirir ve `BarrierAuditResult` döndürür:

- `audit_relativization_technique(properties)` -> Baker–Gill–Solovay görelileştirme denetimi
- `audit_natural_proofs_property(properties)` -> Razborov–Rudich yapıcılık + büyüklük + PRF kapasitesi (`PRF_CAPABLE_CLASSES` vs `PRF_INCAPABLE_CLASSES`) denetimi
- `audit_algebrization_technique(properties)` -> Aaronson–Wigderson cebirselleştirme denetimi
- `audit_proof_strategy(claim_text, properties)` -> Üçlü bariyer birleşik denetimi + monoton/PH sıçrama kontrolü
- `generate_barrier_gate_certificate(...)` -> `VerificationCertificate` (kapsam: `EXACT_ARITHMETIC`) üretir

**Değişmez Güvenlik Kilidi:** `BarrierAuditResult.is_sufficient_for_p_neq_np` alanı kasıtlı olarak `False` sabitidir; engellerden geçmek yalnızca "bilinen üç engelin bu stratejiyi doğrudan elemediğini" gösterir, $P \neq NP$ yeterlilik kanıtı anlamına gelmez.

---

## 4. Deterministik P vs NP Karmaşıklık Kâhini (`PvsNPComplexityOracle`)

Dosya: `src/reinmann/verify/p_vs_np_oracle.py` (`get_p_vs_np_oracle()`)

Tüm hesaplamalar **tam rasyonel sayı (`sympy.Rational`)**, **tam tam sayı (`int`)** ve **deterministik kombinatorik / cebirsel algoritmalar** ile yürütülür; kayan noktalı yakınsama (float heuristic) asla kesin kanıt sayılmaz.

### 4.1 Sertifika Modelleri ve Metotlar

| Metot | Sertifika Sınıfı | Hesaplanan Kesin Büyüklükler |
| :--- | :--- | :--- |
| `analyze_boolean_function(func_spec, n_vars)` | `BooleanFunctionCertificate` | Doğruluk tablosu ($2^n$ bit), tam Fourier-Walsh katsayıları $\hat{f}(S) \in \mathbb{Q}$, Parseval artığı ($\sum \hat{f}(S)^2 - 1 = 0$), toplam etki $I(f)$, $k$-gürültü kararlılığı $\mathrm{Stab}_{1/2}(f)$, çok-doğrusal dereceler $\deg_{\mathbb{R}}(f), \deg_{\mathbb{F}_2}(f), \deg_{\mathbb{F}_3}(f)$, duyarlılık $s(f)$, blok duyarlılık $bs(f)$, sertifika karmaşıklığı $C(f)$ ve Huang spectral doğrulaması ($s(f)^2 \ge \deg_{\mathbb{R}}(f)$). |
| `certify_karchmer_wigderson_bound(func_spec, n_vars)` | `KWCommunicationCertificate` | Karchmer–Wigderson iletişim matrisi $M \in \mathbb{Z}^{|f^{-1}(1)| \times |f^{-1}(0)|}$ (ya da `DISJ_k` ayrıklık matrisi), $\mathrm{rank}_{\mathbb{Q}}(M)$, Hamming-1 ikili kenar sayısı $|E|$, Khrapchenko formül boyutu alt sınırı $L(f) \ge \frac{|E|^2}{|f^{-1}(1)| \cdot |f^{-1}(0)|}$ ve devre derinliği alt sınırı $\lceil \log_2 \mathrm{rank}_{\mathbb{Q}}(M) \rceil$. |
| `certify_permanent_vs_determinant_hessian(dim)` | `PermanentHessianCertificate` | Mignon–Ressayre (2004) $n \times n$ tekil permanent tanık matrisi $A$ ($\mathrm{perm}(A)=0$), $n^2 \times n^2$ sembolik Hessian matrisi rankı $\mathrm{rank}_{\mathbb{Q}}(H)$, teğet uzay rankı, determinantal karmaşıklık alt sınırı $dc(\mathrm{perm}_n) \ge n^2/2$ ve Hankel $A_{ij}=i+j-1$ $\mathrm{perm}$–$\det$ ayrım tanığı + Ryser vs saf çarpma sayısı karşılaştırması. |
| `certify_sat_and_resolution(clauses=..., n_vars=..., instance="PHP_2_3")` | `SATResolutionCertificate` | Tam DPLL SAT çözücü + **yapıcı (constructive) Resolution çürütme DAG'ı** (`resolution_refuted`, `resolution_steps`, `max_derived_width`, her adımın öncül cümlecik indisleri), örn. $PHP_2^3$ (6 değişken, 9 cümlecik) 12 adımda max genişlik 2 ile çürütülür. |
| `certify_shannon_and_natural_proofs(n_vars, max_gates)` | `ShannonCountingCertificate` | Toplam Boolean fonksiyon sayısı $2^{2^n}$, evrensel 2-girişli $\{ \mathrm{NAND} \}$ devre üst sınırı $(n + s)^2^s$ biçimindeki tam büyük-tam-sayı sayımı ve Razborov–Rudich $2^{-n}$ büyüklük eşiği $2^{2^n - n}$. |
| `certify_huang_hypercube_spectrum(n_vars)` | `HuangSpectralCertificate` | Huang (2019) $Q_n$ hiperküpünün $2^n \times 2^n$ işaretli komşuluk matrisi $A_n$, $A_n^2 = n I_{2^n}$ matris özdeşliği, $\mathrm{Tr}(A_n^2) = n \cdot 2^n$ ve minimum büyük özdeğer alt sınırı $\ge \sqrt{n}$. |

### 4.2 Çift Motorlu CASOracle & ToolExecutor Entegrasyonu

- `src/reinmann/verify/cas_oracle.py` (8 kanonik çift motorlu doğrulayıcı + 12 yeni keşif tohumu):
  - `verify_canonical_p_vs_np_circuit_bound(func_spec, n_vars)`
  - `verify_canonical_permanent_hessian_bound(dim)`
  - `verify_canonical_resolution_php_unsat(pigeons, holes)`
  - `verify_canonical_huang_sensitivity_bound(n_vars)`
  - `verify_canonical_shannon_circuit_counting_bound(n_vars, max_gates)`
  - `verify_canonical_cook_levin_3sat_gadget()`
  - `verify_canonical_complexity_barrier_theorem()`
  - `verify_canonical_razborov_sunflower_bound(l_size, petals)`
  - `run_computational_pre_probe()` ve `verify_novel_or_dynamic_claim()`: Tüm `PVSNP_DISC_*` / `PVSNP_ATTACK_*` adaylarını `DISC_*` ön ek çakışması olmadan önce P vs NP dallarına yönlendirir.
- `src/reinmann/tools/tool_executor.py`: `p_vs_np_oracle` (takma adlar: `complexity_oracle`, `pvsnp`) motorunu ve `sympy` üzerinden yönlendirilen karmaşıklık görevlerini (`boolean_fourier`, `kw_communication`, `permanent_hessian`, `sat_resolution`, `shannon_counting`, `huang_sensitivity`) yürütür.

---

## 5. Müfredat, Alıntılar, Konvansiyonlar ve Kalibrasyon

- **12 Aşamalı P vs NP Müfredatı (`P_VS_NP_MILESTONES` — `src/reinmann/curriculum/milestones.py`):**
  - Tier 0–3 arası: `PVSNP_M0_00_SHANNON_CIRCUIT_COUNTING_LOWER_BOUND`, `PVSNP_M0_01_COOK_LEVIN_3SAT_GADGET_REDUCTION`, `PVSNP_M0_02_BAKER_GILL_SOLOVAY_RELATIVIZATION_BARRIER`, `PVSNP_M0_03_KARP_LIPTON_CONDITIONAL_PH_COLLAPSE`, `PVSNP_M1_01_SMOLENSKY_AC0_PARITY_POLYNOMIAL_DEGREE`, `PVSNP_M1_02_RAZBOROV_SUNFLOWER_MONOTONE_CLIQUE`, `PVSNP_M1_03_KARCHMER_WIGDERSON_FORMULA_DEPTH_COMMUNICATION`, `PVSNP_M2_01_MIGNON_RESSAYRE_PERMANENT_HESSIAN_RANK`, `PVSNP_M2_02_BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH_PHP`, `PVSNP_M2_03_HUANG_SENSITIVITY_DEGREE_HYPERCUBE_SPECTRAL`, `PVSNP_M3_01_RAZBOROV_RUDICH_NATURAL_PROOFS_BARRIER`, `PVSNP_M3_02_AARONSON_WIGDERSON_ALGEBRIZATION_BARRIER`.
- **12 Nicel Keşif ve Saldırı Tohumu (`P_VS_NP_NOVEL_SEEDS`):** `PVSNP_DISC_01`–`08` ve `PVSNP_ATTACK_01`–`04` (SymPy/Oracle doğrulanmış rasyonel ve tam sayı hedefleri) + `synthesize_dynamic_conjecture_via_llm(model, domain="p_vs_np")` ile 4 dinamik cephe (Boolean Fourier/Gürültü, Cebirsel GCT/Hessian, Karchmer–Wigderson İletişim Karmaşıklığı, Resolution/Polinom Kalkülüsü İspat Karmaşıklığı).
- **16 Akademik Alıntı (`src/reinmann/curriculum/citation_resolver.py`):** `COOK_1971`, `KARP_1972`, `BAKER_GILL_SOLOVAY_1975`, `VALIANT_1979`, `HAKEN_1985`, `RAZBOROV_1985`, `HASTAD_1986`, `SMOLENSKY_1987`, `TARDOS_1988`, `KARCHMER_WIGDERSON_1990`, `RAZBOROV_RUDICH_1997`, `BEN_SASSON_WIGDERSON_2001`, `MIGNON_RESSAYRE_2004`, `AARONSON_WIGDERSON_2009`, `WILLIAMS_2014`, `HUANG_2019`.
- **11 Kanonik Konvansiyon (`src/reinmann/curriculum/conventions.py`) ve Engel Doğrulayıcısı (`src/reinmann/curriculum/complexity_barrier_validator.py`):** `validate_complexity_barrier_convention()`, `COMPLEXITY_CONVENTION_IDS`, `pde_validator.py` ile otomatik delege entegrasyonu.
- **35 Kalibrasyon Kontrolü (`src/reinmann/curriculum/calibration_controls.py`):** `P_VS_NP_POSITIVE_CONTROLS` (15 geçerli teorem) ve `P_VS_NP_NEGATIVE_CONTROLS` (20 engel/yanılgı tuzağı).

---

## 6. Altı Özelleşmiş Deney Modülü ve Lean 4 İskeleti

`src/reinmann/experiments/` altındaki yeni modüller:

1. `p_vs_np_barriers.py`: `RelativizationBarrierExperiment`, `NaturalProofsBarrierExperiment`, `AlgebrizationBarrierExperiment`, `PvsNPNegativeControlsSuite`, `generate_barriers_certificate()`.
2. `boolean_circuit_lower_bounds.py`: `BooleanCircuitLowerBoundsExperiment` (Shannon sayımı, Fourier–Walsh ayrışımı, $AC^0$ vs $MOD_p$ Smolensky $\mathbb{F}_3$ derecesi, Håstad Switching Lemma kısıt olasılıkları).
3. `monotone_circuit_clique.py`: `MonotoneCircuitCliqueExperiment` (Erdős–Rado Ayçiçeği sınırı $\ell! (p-1)^\ell + 1$, Razborov monoton $CLIQUE$ yaklaşımı ve Tardos uyarısı).
4. `algebraic_gct_permanent.py`: `AlgebraicGCTPermanentExperiment` (Mignon–Ressayre Hessian rank analizi, Ryser dahil-hariç tutma aritmetik sayacı, $3 \times 3$ Hankel $\mathrm{perm}=126$ vs $\det=0$).
5. `karchmer_wigderson_communication.py`: `KarchmerWigdersonExperiment` (KW iletişim matrisi rankı, Khrapchenko formül alt sınırı, $DISJ_3$ birim matris determinant/rank ayrımı).
6. `proof_complexity_sat.py`: `ProofComplexitySATExperiment` (DPLL + yapıcı Resolution çürütme DAG'ı ve $PHP_n^{n+1}$ genişlik/boyut sertifikasyonu).

**Biçimsel Lean 4 Doğrulaması (`src/reinmann/verify/lean_scaffold.py`):**
`LEAN_P_VS_NP_SCAFFOLD` (`Reinmann.PvsNP`, 0 `sorry`) Mathlib bağımlılığı olmadan öz-yeterli `natFact` ile `lean4` çekirdeği (`LEAN_KERNEL`) tarafından kanıtlanır:
- `shannon_truth_tables_n4` ($2^{2^4} = 65536$)
- `natural_proof_largeness_n4` ($2^{2^4 - 4} = 4096$)
- `erdos_rado_sunflower_bound_3_3` ($3! \cdot 2^3 + 1 = 49$)
- `ryser_vs_naive_n5` ($(2^5 - 1) \cdot 4 = 124 \wedge 5! \cdot 4 = 480$)
- `pigeonhole_php_2_3_unsat` ($PHP_2^3$ tam Boolean UNSAT tanığı)
- `perm3_vs_det3_witness` ($3 \times 3$ Hankel $\mathrm{perm} = 126 \wedge \det = 0$)

---

## 7. Ajan Boru Hattı, CLI Komutları ve Otonom Soak Koşusu

- **Matematikçi & Deneyselci (`src/reinmann/agents/`):** `Mathematician.request_circuit_complexity_inventory()` ve `request_sat_resolution_audit()` isteklerini `Experimentalist._run_computation()` içinde `certified_circuit_analysis`, `certified_sat_resolution`, `certified_permanent_hessian` olarak yürütür (`certified_proof = False` ampirik ilkesi korunur).
- **Orkestratör (`src/reinmann/orchestrator/agent_loop.py`):** `select_next_milestone(..., domain="all"|"rh"|"p_vs_np")` ve `AgentLoop(..., domain="all"|"rh"|"p_vs_np")`.
- **CLI Alt Komutları (`src/reinmann/cli.py`):**
  - `python -m reinmann status [--json]` — Ortam sağlığı, SQLite katalog, müfredat, ücretsiz OpenRouter slotları ve P vs NP bilgi tabanı özeti.
  - `python -m reinmann analyze-circuit --func PARITY --n-vars 4 [--json]`
  - `python -m reinmann certify-permanent --dim 3 [--json]`
  - `python -m reinmann run-pvsnp-pilot [--func PARITY --n-vars 4 --db <path>]`
  - `python -m reinmann kb-list [--category <CAT>] [--tag <TAG>] [--json]`
  - `python -m reinmann kb-search --query "<aranacak>" [--category <CAT>] [--json]`
  - `python -m reinmann kb-add --title "..." --category <CAT> --statement "..." [--tags ...] [--file <yol>] [--db <db>]` — Sonradan manuel veya dosyadan (`.json`/`.md`/`.txt`/`.tex`/`.lean`) yeni P vs NP bilgisi ekleme (`INV-01`: otomatik `UNVERIFIED_INTAKE_NOTE` + `requires_oracle_check=True` + `is_sufficient_for_p_neq_np=False`).
  - `python -m reinmann kb-ingest-inbox [--inbox-dir inbox] [--category <CAT>] [--db <db>]` — `inbox/pending/` notlarını `intake.service` üzerinden tarayıp P vs NP bilgi tabanına aktarma.
  - Mevcut tüm RH komutları (`check`, `run-rh-pilot`, `isolate-zeros`, `scopes` vb.) aynen korunmuştur.
- **Genişletilebilir P vs NP Bilgi Tabanı (`src/reinmann/knowledge/p_vs_np_kb.py` & `default_corpus.py`):**
  - 4 paralel araştırma alt ajanı (`Circuit & Meta-Complexity`, `Algebraic & GCT`, `Proof Complexity & Fine-Grained`, `Barriers/Derandomization/TFNP`) tarafından derlenen **44 kanonik giriş** (`DEFAULT_P_VS_NP_KNOWLEDGE_CORPUS`), **8 kategori** (`CIRCUIT_LOWER_BOUNDS`, `META_COMPLEXITY_MCSP`, `ALGEBRAIC_GCT`, `PROOF_COMPLEXITY_SAT`, `BARRIERS_AND_MAGNIFICATION`, `DERANDOMIZATION_PRG`, `TFNP_AND_NP_STRUCTURE`, `FINE_GRAINED_ETH_SETH`).
  - Kalıcı depo `data/p_vs_np_knowledge_base.json` ve özet `data/literature_2026/p_vs_np_frontier_digest.md`; `CASOracle.run_computational_pre_probe()` ve `scripts/run_p_vs_np_soak.py` her turda ilgili kayıtları otomatik olarak `R:MATHEMATICIAN` bağlamına enjekte eder.
- **İki Aşamalı Soak Betiği (`scripts/run_p_vs_np_soak.py`):** `--duration`, `--rounds`, `--slot` seçenekleri ve test edilebilir `db_path`, `model_override`, `reports_dir`, `kb_path` parametreleri ile 12 kilometre taşını ve 12 nicel tohumu iç içe (`interleaved`) sıra ile koşar; her turu `ComplexityBarrierGate.audit_proof_strategy()` + 8 `CASOracle.verify_canonical_*` üzerinden denetleyip `reports/p_vs_np_soak_report.json` üretir.
- **Sıfır Maliyetli OpenRouter Sağlayıcı Koruması (`src/reinmann/llm/providers/openrouter.py`, `models/MANIFEST.yaml`, `roles.yaml`):**
  - `is_free_openrouter_model()` yalnızca `:free` sonekli modelleri ve `FREE_MODEL_ALLOWLIST = ("openrouter/free",)` girişini kabul eder; ücretli OpenRouter modelleri `ValueError` ile engellenir.
  - Zorunlu-akıl-yürütme uçları için `extra_body={"reasoning": {"effort": ...}}` (HTTP 400 veren uçlarda otomatik geri-düşüm) ve boş `<think>` kesilmesi (`finish_reason="length"`) halinde `enable_thinking=False` bütçe büyütme tekrar denemesi uygulanır.
  - Aktif OpenRouter ücretsiz yuvaları: `or-ernie-5.5-flash-free`, `or-nemotron-550b-free`, `or-nemotron-120b-free`, `or-nemotron-lightning-free`, `or-nemotron-nano-30b-free`, `or-gemma4-31b-free`, `or-openrouter-free` (eski/ücretli `space-bunny-alpha`, `kimi-k3`, `or-minimax-m3-free` emekliye ayrılmıştır).

---

## 8. Doğrulanan Test ve CLI Metrikleri

Aşağıdaki doğrulamalar en son kod düzenlemelerinin ardından doğrudan çalıştırılarak doğrulanmıştır:

- **CLI Denetimi (`python -m reinmann ...`):**
  - `check`: Çıkış kodu `0` (`SONUC: SAGLAM`)
  - `status`, `kb-list`, `kb-search --query "Williams"`: Çıkış kodu `0` (`44` kayıt, `7` aktif ücretsiz OpenRouter slotu `tum_ucretsiz=True`)
  - `analyze-circuit --func PARITY --n-vars 4`: Çıkış kodu `0` (`deg_R=4, deg_F2=1, deg_F3=4, s=4, bs=4, C=4, KW rank=5, L>=16`)
  - `certify-permanent --dim 3`: Çıkış kodu `0` (`rank_Q(H)=8, tangent=6, Mignon-Ressayre >= 9/2, Ryser 14 vs 12`)
  - `run-pvsnp-pilot --func PARITY --n-vars 4`: Çıkış kodu `0` (`BarrierGate=True | NC-17..22=8/8 SAVUNULDU | 23 olay, 6 dugum, dead_letters=0`)
  - `run-rh-pilot`: Çıkış kodu `0` (`24 olay, 6 dugum, dead_letters=0`)
- **Canlı 3 Turluk Ücretsiz OpenRouter Zinciri Soak Testi (`or-ernie-5.5-flash-free -> ... -> or-openrouter-free`, izole geçici DB):**
  - `status: COMPLETED`, `rounds: 3`, `format_rejection_rate_pct: 0.0`, `total_tokens: 33084`, `well_formed: 3`, `cas_oracle_evaluated: 2` (`PVSNP_M0_00` -> `EXACT_ARITHMETIC`, `PVSNP_M0_01` -> `SYMBOLIC_IDENTITY`), `promoted_to_proof_dag: 2`, `blocked_unverified: 1`, `nc_intact: True`.
  - Geçici `429` hız sınırında otomatik fallback geçişi canlı olarak doğrulandı.
- **Tam Pytest Paketi (`pytest tests -q`):**
  - **`386 passed, 46 subtests passed`** (`242.64s`, `0` hata, `0` atlanan test).
