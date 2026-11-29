# P vs NP & Boolean Circuit Complexity Deep Frontier Synthesis (2022–2026)

> **Purpose:** Authoritative research and formalization reference synthesized for **REINMANN V4** (`FrontierLean.V4Foundations`, `p_vs_np_gate_elim_lp.py`, `FrontierStrategist`, and `PvsNPKnowledgeBase`).  
> **Epistemic Discipline (`INV-01`):** Peer-reviewed theorems are marked `KNOWN_THEOREM`; 2026 preprints are explicitly flagged `UNVERIFIED_INTAKE_NOTE` pending peer review. Every entry satisfies `is_sufficient_for_p_neq_np = false`.

---

## 1. General $B_2$ & $U_2$ Gate Elimination Frontiers

### 1.1 Classical & Modern Progression Over $B_2$ and $U_2$
| Year | Authors | Result (Explicit Function in $\mathsf{P}$) | Basis | Venue / ID |
|---|---|---|---|---|
| 1974 | C. P. Schnorr | $2n - 3$ | $B_2$ | *Zwei lineare untere Schranken für die Komplexität Boolescher Funktionen*, Computing (1974) |
| 1984 | N. Blum | $3n - o(n)$ | $B_2$ | *A Boolean function requiring $3n$ network size*, TCS 1984 (`10.1016/0304-3975(83)90029-4`) |
| 2001–2008 | Lachish & Raz (2001); Iwama & Morizumi (2002); Amano & Tarui (2008) | $4.5n - o(n) \to 5n - o(n)$ (well-mixed tightness $5n \pm o(n)$) | $U_2$ | Lachish–Raz FOCS 2001; Iwama–Morizumi COCOON 2002; Amano–Tarui (`10.1007/978-3-540-79228-4_30`) |
| 2011 | E. Demenkov & A. S. Kulikov | Simplified $3n - o(n)$ via affine dispersers for sublinear dimension | $B_2$ | MFCS 2011; Ben-Sasson–Kopparty (2011) explicit affine disperser |
| 2016 / 2022–2023 | M. G. Find, A. Golovnev, E. A. Hirsch, A. S. Kulikov (**FGHK16**) | **$(3 + \frac{1}{86})n - o(n) = \frac{259}{86}n - o(n)$** ($\approx 3.0116n$) | $B_2$ | FOCS 2016 (`10.1109/focs.2016.19`), ECCC `TR15-166 Rev#2`, Computational Complexity 2023 (`10.1007/s00037-023-00246-9`) |
| 2021 / 2022 | Jiatu Li & Tianqi Yang | **$3.1n - o(n)$** | $B_2$ | STOC 2022 (`10.1145/3519935.3519976`), ECCC `TR21-023` |
| Feb 2026 | Marco Carmosino, Ngu Dang, Tim Jackman | Convergent term-graph rewriting over DeMorgan / $\{\land,\lor,\oplus\}$; **proves impossibility** of convergent rewriting over $U_2$ and $B_2$ | DeMorgan / $\{\land,\lor,\oplus\}$ vs $U_2/B_2$ | `arXiv:2602.17942` *(preprint)* |
| Oct–Nov 2026 | Om Swostik Mishra & Rahul Santhanam | **$3.5n - o(n) \to 4n - O(\log n)$** via substitutions on **independent parameters** + affine/quadratic reparameterisation | $B_2$ | ECCC `TR26-260` (Oct 19, 2026) & `TR26-260 Rev#1` (Nov 3, 2026) *(preprint pending peer review)* |
| Nov 2026 | Nikolai Chukhin, Karthik Gajulapalli, Alexander Golovnev, Ivan Mihajlin | Unconditional separation: either $\mathsf{NE} \not\subseteq \mathsf{SIZE}[2^n/(2n)]$ or $\mathsf{VP}^0_{\mathbb{Z}} \neq \mathsf{VNP}^0_{\mathbb{Z}}$ ($\Rightarrow \mathsf{NP} \not\subseteq \mathsf{SIZE}[n^k]$) via low-degree PIT over $\mathbb{Z}$ | General Boolean & Constant-free Algebraic | `arXiv:2611.07972` *(preprint)* |

### 1.2 Anatomy of FGHK16 $(3+1/86)n$ and Li–Yang (STOC 2022) $3.1n$ Potential Functions
1. **Why $3n$ Stalled for 32 Years:** In Blum (1984) and Demenkov–Kulikov (2011), an input variable $x_i$ of out-degree $\ge 2$ feeding non-trivial gates drops $\ge 3$ gates directly; trouble occurs when a variable $x_i$ feeds fan-out-1 or XOR gates where fixing $x_i$ only drops $2$ gates unless replaced by an **affine substitution** $x_i \gets \bigoplus_{j \in S} x_j \oplus c$ inside an affine disperser invariant.
2. **FGHK16 (`TR15-166 Rev#2`) Mechanism:**
   - Operates on **cyclic circuits** so eliminating an internal XOR/linear gate via $x_i = g(\dots)$ cannot create illegal topological cycles in the invariant (wait: cyclic evaluation must remain well-defined on the disperser's surviving affine subspace).
   - Tracks a potential measure $\mu(C) = g + \alpha \cdot T(C) + \dots$ where **"troubled gates"** (e.g., an AND-type quadratic gate of fan-out $1$ fed by two input variables each of fan-out $2$) receive explicit fractional amortized credit.
   - Introduces **quadratic substitutions** (fixing/substituting degree-2 polynomials as "delayed affine substitutions") combined with read-once depth-2 quadratic sources, yielding net drop $259/86 \approx 3.0116$ gates per variable.
3. **Li & Yang (`TR21-023`, STOC 2022) Mechanism & $3.1n$ Bottlenecks:**
   - Extends affine dispersers to handle **read-once depth-2 quadratic sources (rdq-sources)** cleanly under normalized circuits (excluding trivial/constant/redundant gates and tracking quadratic bottlenecks).
   - Crucial structural discovery: **adjacent bottleneck structures become "less troubled"** under strategic local substitutions, blocking cascading creation of troubled structures and pushing the worst-case tight LP cases to **$3.1n - o(n) = \frac{31}{10}n - o(n)$**.
   - **Exact $3.1n$ Bottlenecks Relevant to LP Potential Search:**
     1. Fan-out-2 input variables feeding symmetric/AND-type quadratic gates of out-degree 1 where killing one input leaves residual topological slack without forcing $\ge 4$ gate cascades.
     2. Low-outdegree XOR chains adjoining quadratic bottlenecks that resist immediate 1-step affine collapse without accruing delayed quadratic debt.
     3. The local non-confluence of $B_2$ rewriting rules — later formalized by Carmosino–Dang–Jackman (`arXiv:2602.17942`, Feb 2026), proving why **global normal-form rewriting fails over $U_2$ and $B_2$** even though DeMorgan / $\{\land,\lor,\oplus\}$ admit convergent rewriting.
4. **2026 Frontier Leap — Parameter Reparameterisation (`ECCC TR26-260 Rev#1`, Nov 2026):**
   - Mishra & Santhanam abstract away direct substitution $x_i := p(\dots)$ on raw Boolean inputs; instead, inputs are parameterized by an injective quadratic/affine map $x = \Phi(y)$ over **independent parameters** $y_1,\dots,y_m$.
   - When standard gate elimination hits a troubled bottleneck configuration, they perform **affine or quadratic reparameterisation** on $y$ rather than destructive variable fixing. **For REINMANN V4**, this motivates parameterized potential features tracking *deferred quadratic parameter couplings* alongside tight $31/10$ Charnes–Cooper dual bottlenecks.

---

## 2. Barrier-Bypassing Super-Polynomial & P vs NP Fronts (2020–2026)

### 2.1 Ryan Williams's Algorithms-to-Lower-Bounds Program & Time–Space Tradeoffs
- **Core Paradigm (`CCC 2011` / `JACM 2014`):** Faster-than-$2^n$ $\mathsf{CAPP}$ or `#SAT` algorithms for a circuit class $\mathcal{C}$ yield superpolynomial $\mathsf{NEXP}$ / $\mathsf{E}^{\mathsf{NP}}$ lower bounds against $\mathcal{C}$ ($\mathsf{ACC}^0$, and via Murray–Williams 2018 / `STOC 2020`, $\mathsf{NQP} \not\subseteq \mathsf{ACC}^0 \circ \mathsf{THR}$), **evading Natural Proofs** via non-constructive diagonalization over the succinctness of uniform witness/PCP protocols.
- **Derandomization & Almost-Everywhere Bounds:**
  - **Chen, Lyu, Williams (FOCS 2020, DOI `10.1109/focs46700.2020.00009`, ECCC `TR20-109`):** Almost-everywhere circuit lower bounds derived from non-trivial derandomization.
  - **Chen, Tell, Williams (FOCS 2023, DOI `10.1109/focs57990.2023.00062`, ECCC `TR23-105`):** *Derandomization vs Refutation* proves equivalence between deterministic derandomization ($\mathsf{prBPP} = \mathsf{prP}$) and deterministic refutation of probabilistic/low-depth algorithms ($\mathsf{TC}^0$, streaming) trying to compute $\mathsf{FP}$ functions.
- **2025–2026 Breakthroughs:**
  - **Williams (`arXiv:2502.17779`, STOC 2025):** Every time-$t(n)$ multitape Turing machine can be simulated in space **$O(\sqrt{t(n)\log t(n)})$** via reduction to Cook–Mertz (STOC 2024) Tree Evaluation — strictly improving Hopcroft–Paul–Valiant's 50-year-old $O(t/\log t)$ bound and showing explicit $O(n)$-space problems require $\Omega(n^{2-\varepsilon})$ multitape time ($\mathsf{P}$ vs $\mathsf{PSPACE}$ progress).
  - **Chukhin, Gajulapalli, Golovnev, Mihajlin (`arXiv:2611.07972`, Nov 2026):** Fine-grained Kabanets–Impagliazzo PIT-to-lower-bound theorem without derandomization assumptions over $\mathbb{Z}$: unconditionally either $\mathsf{NE}$ requires $\ge 2^n/(2n)$ Boolean circuits or $\mathsf{VP}^0_{\mathbb{Z}} \neq \mathsf{VNP}^0_{\mathbb{Z}}$ ($\mathsf{NP} \not\subseteq \mathsf{SIZE}[n^k]$).

### 2.2 Meta-Complexity, MCSP / $K^t$, and One-Way Functions
- **Liu & Pass (FOCS 2020, `arXiv:2009.11514`):** OWFs exist $\iff$ $t$-time bounded Kolmogorov complexity $K^t$ is mildly hard-on-average over the uniform distribution.
- **Ilango, Ren, Santhanam (STOC 2022, DOI `10.1145/3519935.3520051`):** Extends robustness of average-case meta-complexity via pseudorandomness to MCSP and samplable distributions.
- **Hirahara (FOCS 2022, DOI `10.1109/focs54457.2022.00095`):** Worst-case NP-hardness of learning programs and Partial MCSP (closing major meta-complexity reductions without bypassing relativization/algebrization).
- **Ren & Santhanam (STACS 2022, DOI `10.4230/lipics.stacs.2022.54`):** Demonstrates relativized barriers constraining search-to-decision and size-robustness questions for MCSP.
- **Ilango, Li, Williams (STOC 2023, DOI `10.1145/3564246.3585187`):** Links Range Avoidance, Indistinguishability Obfuscation, and Bounded Arithmetic unprovability.

### 2.3 Bounded Arithmetic, Proof Complexity, Algebraic Bounds, and Lifting
- **Three Classical Barriers + Magnifications:** Relativization (Baker–Gill–Solovay 1975), Natural Proofs (Razborov–Rudich 1997 — blocks dense + efficient constructive $B_2$ properties assuming OWFs), Algebrization (Aaronson–Wigderson 2009). **Crucial scope check (`NC-17..NC-22`):** gate-elimination bounds ($2n..4n$) live strictly below polynomial/superpolynomial size; hardness magnification bridges only *conditional/sparse* weak bounds under oracle-locality caveats (`Oliveira–Santhanam 2018`, `CHOPRS 2020`).
- **Feasible Unprovability in Bounded Arithmetic:**
  - **Pich & Santhanam (STOC 2021, DOI `10.1145/3406325.3451117`):** Weak bounded arithmetic theories like $\mathsf{PV}_1$ / $\mathsf{APC}_1$ cannot feasibly prove strong co-nondeterministic circuit lower bounds for $\mathsf{NP}$.
  - **Garlík, Gryaznov, Lu, Santhanam, Tzameret (`arXiv:2610.33938`, Oct 2026):** Formalizes contemporary algebraic lower bounds (LST) inside $\mathsf{VNC}^2$ and quasipolynomial Frege proofs, while showing weaker algebraic proof systems such as Polynomial Calculus Resolution ($\mathsf{PCR}$) require exponential size!
- **Algebraic & Query-to-Communication Lifting:**
  - **Limaye, Srinivasan, Tavenas (FOCS 2021, DOI `10.1109/focs52979.2021.00083`; ECCC `TR21-081`; JACM 2025):** First superpolynomial lower bounds against general constant-depth algebraic circuits ($\text{char}(\mathbb{F}) = 0$ or large characteristic) via set-multilinearization and rank methods (distinct from Boolean $B_2$ because syntactic cancellation behaves rigidly).
  - **Göös, Pitassi, Watson (`arXiv:1703.07666`) & Lovett, Meka, Mertz, Pitassi, Zhang (`ITCS 2022`):** Sunflower-based query-to-communication lifting shrinks index gadgets to near-linear size, translating decision-tree lower bounds cleanly into communication/formula bounds (though general DAG lifting over $B_2$ remains open).

---

## 3. Open-Source Lean 4 Complexity Repositories (Evaluated on 2026-11-25)

| Repository | Toolchain / Deps | Circuit / Complexity Representation | Key Assets & Limitations vs REINMANN V4 |
|---|---|---|---|
| `Shilun-Allan-Li/tcslib` (`leanprover/lean4:v4.25.0`, Mathlib) | Mathlib `Vector`, `MvPolynomial`, `Finset` | `inductive Circuit (n : ℕ)` tree (`input \| not \| and \| or`), formal Switching Lemma (`Switching.lean`, 94KB), Razborov–Smolensky / BLR / coding bounds | Tree formulas duplicate subcircuits and **cannot express DAG fan-out / `outDegree` sharing** required for $B_2$ gate elimination; proves Switching Lemma pattern & recursive mutual eval style. |
| `roos-j/lean-booleanfun` (Mathlib `PiL2`, inner product space) | Mathlib `InnerProductSpace` | `BooleanFunc n := (Fin n → Fin 2) → ℝ`, Walsh–Fourier characters `χ S`, Plancherel & Poincaré `variance_le_totalInfluence` | Ideal reference for Fourier/spectral bounds; heavier real-analysis Mathlib dependency than needed for discrete $B_2$ gate combinatorics. |
| `lean-dojo/LeanMillenniumPrizeProblems` (`leanprover/lean4:v4.31.0`, Mathlib) | Mathlib `StackTuringMachine`, `Primrec` | `Problems/PVersusNP/Millennium.lean` + **anti-vacancy tests** (`Tests/PVersusNP/Sanity.lean`) | Validates our pattern of pairing locked theorem specifications with explicit anti-vacancy regression tests (`REJECT_VACUOUS_GOAL_THEOREM`). |
| `anthropic/formal-math` (local audit `data/literature_2026/anthropic_vp_vnp/`, 324 Lean files) | Lean 4 + Mathlib algebraic geometry | Algebraic arithmetic circuits $\mathsf{VP} \neq \mathsf{VNP}$ over all fields (spectral CAT0 / Poincaré accelerator / Boolean ideal) | Strictly arithmetic/bilinear geometry; cannot bypass Razborov–Rudich Natural Proofs for Boolean $B_2$ directly, but inspires pre-verified base theorem catalogs. |
| **REINMANN `FrontierLean` (`leanprover/lean4:v4.34.1`, Mathlib-free)** | Pure Lean 4 core + `lake build` + `#print axioms` | `B2Gate` (`Fin 16` truth-table op, `lhs`, `rhs`), `B2Circuit n` acyclic wire-index DAG (`evalGates`, `outDegree`, `ValidCircuit`), `V4Semantics`, `V4Foundations` | **Zero external build bloat (~1s incremental `lake build`)**, faithful DAG fan-out semantics (`outDegree`, `remapGate`), zero `sorry`, standard axioms only. |

---

## 4. Direct Integration Plan Executed in REINMANN V4

1. **Zero Token Waste on Known Stones (`FrontierLean.V4Foundations`):** Pre-compile and verify all 18 zero-sorry Lean 4.34.1 foundation theorems (`v4_evalGates_append`, `v4_evalGates_prefix_getD`, `v4_evalGates_unused_wire`, `v4_fixWireInGate_eval`, `v4_b2_gate_trichotomy`, `v4_quad_killing_lhs_const`, `v4_quad_killing_rhs_const`, `v4_fixWireInGate_quad_kill`, `v4_essential_var_outdegree_pos`, `v4_restrict_circuit_computes`, `v4_restrict_circuit_compose`, `v4_elim_const_gate_valid_shrink`, `v4_drop_unused_tail_gates`, `v4_inductive_gate_drop_to_rational_bound`, `v4_potential_charnes_cooper_lift`, `v4_schnorr_2n_step_bridge`, `v4_dk_3n_step_bridge`, `v4_li_yang_31_10_step_bridge`) cleanly with `[propext, Classical.choice, Quot.sound]` only, and mark all 8 `GoalTree` foundation nodes `VERIFIED` at startup so NIM attacks **Phase 2 unknown frontier 100% from Minute 1**.
2. **Literature-Calibrated LP Floor (`p_vs_np_gate_elim_lp.py` & `FrontierStrategist`):** Anchor `canonical_reference_case_systems()` with exact rational certifications of Schnorr (`2/1`), Demenkov–Kulikov (`3/1`), FGHK16 (`259/86`), and Li–Yang (`31/10`), and set `FrontierStrategist` baseline to **`31/10`** (`active_bottleneck_cases` populated with Li–Yang's `dual > 0` tight bottlenecks) while surfacing Mishra–Santhanam (`TR26-260`) parameter-reparameterisation insights and non-confluent $B_2$ rewriting (`arXiv:2602.17942`) warnings.
3. **Operational Resilience:** Remove `glm-5.3-flash` timeout bottlenecks from `R:FORMATTER` / `R:PROOF_ENGINEER` / `R:FORMALIZER`, pulse `heartbeat_frontier.txt` continuously inside Phase A/B worker progress, checkpoint `runner_state.json` incrementally, and enforce explicit `gate_elim_lp` schema examples in prompts.
