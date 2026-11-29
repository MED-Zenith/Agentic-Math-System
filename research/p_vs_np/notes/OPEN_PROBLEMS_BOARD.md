# REINMANN P vs NP Açık Problemler & Saldırı Panosu

Bu pano, [PvsNPKnowledgeBase](../../data/p_vs_np_knowledge_base.json) içindeki 44 kanonik literatür kaydı ile yeni [p_vs_np_workbench.py](../../src/reinmann/experiments/p_vs_np_workbench.py) çözücü motorlarını birbirine bağlar. Her hat `ComplexityBarrierGate` üzerinden **Relativization**, **Natural Proofs**, **Algebrization** ve **Locality/Magnification** bariyerlerine göre etiketlenmiştir.

---

## Hat 1 — Meta-Karmaşıklık, MCSP & Sertlik Büyütme (*Hardness Magnification*)
- **KB Dayanakları:**
  - `KB_PVSNP_KABANETS_CAI_2000_MCSP_OWF_NATURAL_PROOFS`
  - `KB_PVSNP_ILANGO_LOFF_OLIVEIRA_2020_MULTI_OUTPUT_MCSP`
  - `KB_PVSNP_HIRAHARA_2018_NON_BLACK_BOX_WC_TO_AC`
  - `KB_PVSNP_HIRAHARA_2022_META_COMPLEXITY_GAPK_PARTIAL_MCSP`
  - `KB_PVSNP_OLIVEIRA_SANTHANAM_MAGNIFICATION_2018`
  - `KB_PVSNP_CHOPRS_LOCALITY_BARRIER_2020`
- **Bariyer Profili:** Doğal ispatları kırmadan MCSP / Partial-MCSP için zayıf ($n^{1+\varepsilon}$) devre alt sınırlarını $\mathrm{NP} \not\subseteq \mathrm{P/poly}$ seviyesine büyütme yolu — ancak **Locality Barrier** (Chen–Hirahara–Oliveira–Pich–Rajgopal–Santhanam 2020) nedeniyle siyah-kutu yerel indirgemeler sıkışır.
- **Workbench Motoru:** `synthesize_min_circuit_z3()` (`z3-solver`) ile $n \le 5$ Boole fonksiyonlarının `B2` ve `NAND` bazlarında kesin minimum devre boyutu $\mathrm{SIZE}(f)$ haritasının çıkarılması ve gate-elimination/locality dar boğazlarının incelenmesi.
- **Test Edilebilir İlk Hedefler:**
  - $n=3, 4$ simetrik ve parçalı fonksiyonlarda `B2` vs `NAND` minimum devre boşluğu
  - Multi-output devrelerde (`ILANGO_LOFF_OLIVEIRA_2020`) ortak kapı paylaşım kazancı

## Hat 2 — Algorithms-to-Lower-Bounds & Yaklaşık Derece (*Approximate Degree*)
- **KB Dayanakları:**
  - `KB_PVSNP_WILLIAMS_2014_NEXP_NOT_IN_ACC0`
  - `KB_PVSNP_MURRAY_WILLIAMS_2020_NQP_NOT_IN_ACC0_THR`
  - `KB_PVSNP_LI_YANG_2022_3_1_N_LOWER_BOUND`
  - `KB_PVSNP_FGHK_2016_3_PLUS_1_86_N_LOWER_BOUND`
- **Bariyer Profili:** **Relativization, Natural Proofs ve Algebrization engellerini aşan bilinen tek ana akım devre alt sınır çerçevesi** (Easy Witness Lemma + faster-than-$2^n$ SAT/CAPP algoritmaları + diagonalizasyon).
- **Workbench Motoru:** `compute_approximate_degree_lp()` (`scipy.optimize.linprog` HiGHS) ile $\mathrm{THR}$, $\mathrm{MAJ}$, $\mathrm{AND}_k \circ \mathrm{OR}_m$ katmanlı devrelerinin $\widetilde{\deg}_\varepsilon(f)$ ve dual polinom tanıklarının kesin olarak çözülmesi.
- **Test Edilebilir İlk Hedefler:**
  - $\mathrm{PARITY}_n$, $\mathrm{OR}_n$, $\mathrm{MAJ}_n$, $\mathrm{TRIBES}_{2,2}$ ve $\mathrm{MOD3}_4$ için $(\varepsilon, \deg)$-Pareto eğrisi
  - Williams'ın $\mathrm{ACC}^0 \circ \mathrm{THR}$ sınırındaki alt-katman polinomsal yaklaşım hatası profili

## Hat 3 — Cebirsel Karmaşıklık, GCT & Sonlu Cisim Polinom Yöntemi ($\mathrm{VP}$ vs $\mathrm{VNP}$)
- **KB Dayanakları:**
  - `KB_PVSNP_VALIANT_1979_VNP_PERMANENT`
  - `KB_PVSNP_MIGNON_RESSAYRE_2004_QUADRATIC_DC`
  - `KB_PVSNP_CAI_CHEN_LI_2010_CHAR_NEQ_2_DC`
  - `KB_PVSNP_MULMULEY_SOHONI_2001_2008_GCT`
  - `KB_PVSNP_BURGISSER_IKENMEYER_PANOVA_2019_NO_OCCURRENCE`
  - `KB_PVSNP_DORFLER_IKENMEYER_PANOVA_GESMUNDO_MULTIPLICITY_GCT`
  - `KB_PVSNP_LIMAYE_SRINIVASAN_TAVENAS_2021_LOW_DEPTH`
- **Bariyer Profili:** Saf *occurrence obstruction* başarısız olmuştur (`BIP_2019`); *multiplicity obstruction* ve *shifted partial derivatives* / sabit derinlik cebirsel devre alt sınırları (`LST_2021`, $\mathrm{char} \neq 2$ Hessian) aktiftir.
- **Workbench Motoru:** `analyze_gf_polynomial_rank()` (`galois` $\mathbb{F}_p$) + `PvsNPComplexityOracle.certify_permanent_vs_determinant_hessian()`.
- **Test Edilebilir İlk Hedefler:**
  - $\mathbb{F}_2$, $\mathbb{F}_3$, $\mathbb{F}_5$, $\mathbb{F}_7$ üzerinde Mignon–Ressayre Hessian rank düşüşü (özellikle $\mathrm{char}=2$ dejenerasyonu vs $\mathrm{char}\neq 2$ dayanıklılığı)
  - $\mathrm{DISJ}_k$ ve KW matrislerinin mod-$p$ rank davranışları

## Hat 4 — İspat Karmaşıklığı, DRAT İzleri & İdeal İspat Sistemi ($\mathrm{NP}$ vs $\mathrm{coNP}$)
- **KB Dayanakları:**
  - `KB_PVSNP_COOK_RECKHOW_1979_PROOF_SYSTEMS`
  - `KB_PVSNP_HAKEN_1985_RESOLUTION_PHP`
  - `KB_PVSNP_BEN_SASSON_WIGDERSON_2001_WIDTH_SIZE`
  - `KB_PVSNP_RAZBOROV_1998_PC_DEGREE_LOWER_BOUND`
  - `KB_PVSNP_GRIGORIEV_2001_POSITIVSTELLENSATZ_PARITY`
  - `KB_PVSNP_GROCHOW_PITASSI_2018_IDEAL_PROOF_SYSTEM`
- **Bariyer Profili:** `NC-21` gereği sonlu CDCL/DRAT koşuları yalnızca sonlu UNSAT/SAT tanıklarıdır; ancak Resolution/DRAT genişliği, Polynomial Calculus (PC) derecesi ve IPS cebirsel devre alt sınırları $\mathrm{NP} \neq \mathrm{coNP}$ (ve dolayısıyla $\mathrm{P} \neq \mathrm{NP}$) ile doğrudan bağlantılıdır.
- **Workbench Motoru:** `benchmark_sat_drat_pysat()` (`Cadical195` + DRAT) ve `PvsNPComplexityOracle.certify_sat_and_resolution()` (yapıcı Resolution DAG).
- **Test Edilebilir İlk Hedefler:**
  - $\mathrm{PHP}_n^{n+1}$ ölçeklenmesinde ($n=2,3,4,5$) DRAT ispat satırı ve çatışma büyüme profili
  - Tseitin ve parity-tabanlı CNF'lerde Resolution vs PC derece karşılaştırması

## Hat 5 — Formal Lean 4 Çekirdek Doğrulaması & Otonom LLM + Oracle Döngüsü
- **KB Dayanakları:** Tüm `44` çekirdek + `34` otonom soak keşfi (`78` kayıt).
- **Motorlar:**
  - `Lean 4.34.1` (`proofs/lean/PvsNP.lean`, `F:\elan\bin\lean.exe`, `F:\mathlib4`)
  - `scripts/run_p_vs_np_soak.py --free-openrouter-only` (7 ücretsiz OpenRouter slotu, 0 TL)
- **Notlar:**
  - Eski `data/dynamic_conjectures.json` içinde `Q_27`/`DISJ_26`/`n=28` boyutunda kalıntı tohumlar vardır; yeni dinamik sentezler `<= 64x64` (`step_m <= 4`) olarak sınırlandırılmıştır.
  - `roles.yaml` varsayılanı NVIDIA NIM olduğu için ücretsiz OpenRouter akışında `--free-openrouter-only` veya `REINMANN_DEFAULT_SLOT=or-ernie-5.5-flash-free` kullanılmalıdır.
