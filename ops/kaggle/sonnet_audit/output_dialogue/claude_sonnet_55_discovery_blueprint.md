# Project REINMANN: Concept Invention Sandbox, Architectural Review

## 0. Bottom line

**What I agree with.** The diagnosis is right: a system that can only interpolate verified lemmas will never invent anything, and one that speculates without anchors produces noise. The dual-loop structure is sensible.

**What I'd change.**

1. **The sandbox → filter → verifier pipeline is too linear.** Real discovery is a loop. Failed proofs, counterexamples, and "this lemma is the exact gap" signals must flow back into concept generation. That feedback is where useful concepts come from.
2. **The empirical filter is much weaker than the diagram implies.** RH is numerically verified past 10¹³ zeros. "Holds for the first 10,000 zeros" has almost no discriminating power for RH-adjacent conjectures. It rejects incoherence, not falsehood. Mertens and Pólya both survived enormous numerical checks and were false. The "99.9% rejection in milliseconds" figure is currently an assumption, not a measurement.
3. **Your real bottleneck is not the ledger.** After 12 rounds, the verification and bookkeeping side is far ahead of the generative side. The risk now is an immaculate epistemic ledger with nothing worth recording. I recommend stopping hardening and building a thin vertical slice on a tractable target (§4).
4. **Set expectations.** The prior that this system proves RH is extremely small, and that's true of every group and system. Design it so that *valuable intermediate outputs* count as success: new verified lemmas, conditional theorems, formalizations, certified computations, counterexamples to literature conjectures, and toy-model results. Treat any "RH proved" signal as a **pipeline incident**, not a result (§5.9).

**A reframing of the dilemma.** Verification does not have to gate creativity. Lean already supports a status lattice: `Conj → Goal` is a fully kernel-checked theorem, and blueprint-style projects (FLT, PFR) use `sorry`-bearing skeletons. Creativity should be gated by *labeling*, not by *immediate full proof*.

---

## 1. Mechanics of concept invention

### What doesn't work
- High temperature or "be creative" prompts.
- Random symbol permutation.
- LLM-as-judge for novelty or interestingness. Judges reward fluency and rediscover known results as "novel."
- Lenat-style heuristic discovery (AM/EURISKO), which drifts and collapses without an external grounding signal.

### What has actually produced results
Successful systems pair an LLM or search as a *proposal mechanism* with a *non-LLM scorer*: FunSearch/AlphaEvolve, Wagner's RL counterexamples, the Ramanujan Machine (compute → PSLQ/LLL → conjecture → proof), Graffiti-style conjecturing, DreamCoder/Stitch library learning, and STP/Minimo-style conjecture–prove self-play. The recurring principle is **an objective evaluator comes before the generator.**

### Concrete mechanisms for REINMANN

**(a) Gap-driven concept formation (highest priority).**
When the Skeptic isolates the exact missing lemma in a failed proof, the sandbox is asked: *what structure would make this lemma true or trivial?* Concepts born from a specific obstruction are far more likely to be useful than concepts generated free-floating. Grothendieck's machinery arose from obstructions, not from brainstorming.

**(b) Compression-driven abstraction.**
Mine the proof corpus for repeated sub-proof patterns and propose a definition that factors them out. Accept it only if total description length decreases (MDL: library size plus proof sizes). This is a measurable criterion for "a useful concept."

**(c) Executable analogy transport.**
Don't let agents say "X is like Y." Require an *analogy artifact*:
- A translation table of objects and operations (A→B).
- A list of theorems on side A with predicted images on side B.
- Each predicted image tagged known-true, known-false, or testable.
- At least one prediction *not used* to construct the analogy (held-out).

Weil's dictionary (number field ↔ function field ↔ curve over 𝔽_q) is the template. Its success came from transporting statements that could then be checked.

**(d) Program-space evolution with a hard scorer.**
For operator candidates, represent them as *executable families* (matrices H_N, or Hamiltonians with a small parameter count) and score them with:
- Weyl law fit for N(T).
- Fluctuation structure: the *arithmetic* corrections (Bogomolny–Keating, prime-dependent terms), not just GUE nearest-neighbor spacing.
- Description length, i.e. parameters ≪ number of zeros matched.
- **Extrapolation** to zeros not used in fitting (e.g., around n ≈ 10⁶ or high-T Odlyzko-style data).

Use quality-diversity search (MAP-Elites or islands) with the LLM as mutation operator, and behavior descriptors that stop the population collapsing onto one idea.

**(e) Structured heuristics instead of "novelty."**
Prompt with Pólya-style operators: specialize, generalize, find the weakest hypotheses under which lemma L still holds, find the smallest class where it fails, dualize, pass to a toy model. Toy models are central: function-field zeta (RH is a theorem), Selberg zeta on hyperbolic surfaces, Ihara zeta, CUE characteristic polynomials, Cramér-type random models.

**(f) Obstruction suite (a key addition).**
Any candidate proof strategy must be tested against objects where the *analogous* statement is false or unproven:
- **Davenport–Heilbronn functions.** They satisfy a functional equation of the right shape but have off-line zeros and no Euler product. Any argument that doesn't distinguish ζ from them can't be a proof of RH. In particular, any proof must use the Euler product in an essential way.
- Epstein zeta functions with off-line zeros.
- Beurling generalized-prime systems (Diamond–Montgomery–Vorhauer) as examples showing what "regularity of integers" alone does *not* give.
- The function-field case: the strategy must either specialize to Weil/Bombieri-Stepanov/Deligne or explain why it cannot.

This turns "does the argument use any arithmetic?" into an automatable test, a rare kind of cheap, informative filter.

**(g) Operator candidates need a hardness locator.**
For a Hilbert–Pólya-type construction, the explicit/trace formula side is essentially *already known* (Weil explicit formula). The entire content is self-adjointness or positivity on a specified domain with the right spectrum. So every candidate must state **where positivity or self-adjointness is used and what precise claim remains**. If the remaining claim is a restatement of a known RH equivalent (Weil positivity, Li's criterion, Nyman–Beurling, Robin, de Bruijn–Newman Λ ≤ 0), it's not progress. Keep a curated registry of RH equivalents, and treat "equivalent reformulation" as *neutral*, not as a win.

---

## 2. The epistemic air-gap

First, separate three problems that your question conflates:

| Problem | What it is | Who solves it |
|---|---|---|
| **Soundness** | Is the final proof valid? | Lean kernel. Heuristic origin is irrelevant. |
| **Fidelity** | Does the proved statement mean what we think? | Frozen statements plus human audit (**the real risk**). |
| **Knowledge hygiene** | Do agents treat conjectures as facts in retrieval and summaries? | Taint tracking. |

If an agent used a sandbox conjecture as a guide, nothing is wrong, provided the final artifact is a kernel-checked term. Hidden circularity can only survive in the *statement*, the *definitions*, or the *trusted base*, not in the proof term.

### Concrete mechanisms

1. **Dependencies come from the kernel environment, never from agent-reported citations.** Compute the dependency closure and axiom set from the compiled environment (`Lean.collectAxioms` / `#print axioms`). Populate the catalog's `depends_on_*` columns from that, not from agent text.
2. **Axiom allow-list:** `{propext, Classical.choice, Quot.sound}`. Reject any theorem whose closure includes `sorryAx`, `Lean.ofReduceBool` (from `native_decide`, unless separately certified), or any user `axiom`.
3. **Ban list in the canonical package:** `axiom`, `sorry`, `opaque`, `unsafe`, `implemented_by`, `extern`, `@[csimp]` tricks, custom `elab`/`macro`/`syntax` extensions that add declarations, and `local notation` or `open … in` shadowing of core symbols. Run lint in CI.
4. **Build-system separation.** Sandbox artifacts live in a separate Lake package. The canonical package's lakefile has *no dependency* on it, so it cannot import it. Conditional results enter canonical only as explicit hypotheses: `theorem cond (h : SandboxConj) : Goal`. Their status is `PROVED_MODULO(SandboxConj)`.
5. **Independent re-check.** Replay `.olean` files from a clean container with a pinned toolchain through a second checker (lean4checker, and ideally an independent kernel implementation). Mount Mathlib and toolchain read-only. Verify pin hashes.
6. **Frozen goal statements.** The target is pre-registered in a human-audited file (e.g., Mathlib's `RiemannHypothesis`, or a vetted copy in the formal-conjectures repository; please verify exact current definitions). The checker compares the *hash of the elaborated statement* with the registered one. Every definition transitively reachable from the statement must lie in pinned Mathlib or a human-audited set, never agent-defined.
7. **Non-vacuity checks for conditional theorems.** Hypotheses must be shown satisfiable (a model, or at least a consistency check), because an inconsistent `class` or hypothesis set proves anything.
8. **Taint propagation in natural-language artifacts.** Any summary, lemma sketch, or retrieval chunk derived from a context containing sandbox items inherits `TAINTED`. The context builder always renders status labels, and NL proof sketches are never evidence of anything.

### Suggested status lattice (replacing a binary known/unknown)
```
KERNEL_PROVED                (axioms ⊆ allow-list, no sandbox deps)
KERNEL_PROVED_MODULO{S}      (explicit conditional on listed statements S)
SKELETON_WITH_SORRY{L}       (blueprint; listed gaps L)
CERTIFIED_FINITE_FACT        (Arb-certified on a stated range)
EMPIRICAL_PATTERN            (passed filter; pre-registered holdout status)
CONJECTURE / INCUBATING
REFUTED / COUNTEREXAMPLE
```
Only the top row can ever be asserted as fact. Conditional results are valuable products, not second-class.

---

## 3. Cross-domain mapping (ANT ↔ RMT ↔ quantum chaos ↔ operators)

### Structure the corpus as a typed concept graph, not text
- **Nodes:** objects and theorems with exact hypotheses, conventions, and status (formal where Mathlib covers it, otherwise structured and human-audited).
- **Edges:** analogies with the artifact structure from §1(c): what's proven, what's conjectural, and **what's known to fail**.
- **Convention schema:** record normalizations explicitly (zeros as ρ = ½ + iγ vs. eigenvalue-scaled, unfolded vs. raw spacing, Fourier conventions). Convention mismatches are a primary source of fake analogies.

### The core dictionary, with its known breaks

| Arithmetic | Spectral/chaos | Notes |
|---|---|---|
| primes p, powers p^k | periodic orbits, repetitions | length log p; no known classical system with exactly this orbit set |
| zeros γ_n | eigenvalues E_n | Weyl law matches smooth part |
| explicit formula | Gutzwiller/Selberg trace formula | Selberg is exact (hyperbolic surfaces, where the RH-analog *is* true); arithmetic case lacks the geometry |
| Montgomery pair correlation | GUE form factor | proven only in restricted ranges; broken time-reversal symmetry required |
| Keating–Snaith moments | CUE characteristic polynomials | arithmetic factor a_k is *not* RMT |
| Frobenius on cohomology (Weil) | the missing operator | Deninger/Connes–Consani programs are attempts to supply the "curve" |

Required "breaks" columns: GUE statistics at finite height have *prime-dependent* corrections (Bogomolny–Keating) that pure RMT does not capture. Berry–Keating xp yields the smooth Weyl term but not fluctuations. Katz–Sarnak symmetry types are *proven* for function-field families but not number fields.

### Preventing superficial metaphors
- **Transport test:** a cross-domain claim must produce a quantified statement in the target domain, decidable by an oracle.
- **Held-out prediction:** the analogy must predict something not used to build it.
- **Disanalogy list:** every analogy node carries known failures, which agents must address before proposing the analogy as a guide.

### Curriculum tiers
1. **Core ANT:** Titchmarsh, Edwards, Iwaniec–Kowalski, Montgomery–Vaughan.
2. **RMT/families:** Mehta, Katz–Sarnak, Keating–Snaith, Conrey–Farmer–et al. recipe.
3. **Function-field proof:** Weil, Bombieri–Stepanov, and the cohomological picture.
4. **Programs:** Connes, Deninger, Berry–Keating, Bender–Brody–Müller, plus **critiques and failures**.
5. **Failure corpus (first-class):** de Branges (2004) and Atiyah (2018) claimed proofs, the Pólya conjecture (disproved), the Mertens conjecture (disproved, with no explicit counterexample despite enormous numerical support), and Skewes-type phenomena. These teach the base rate for "looks right and passes checks."

The Literature Resolver should extract *precise statements with hypotheses and ranges*, and also deduplicate against actual literature (arXiv, zbMATH, MathSciNet) before anything is labeled novel. Reported LLM "discoveries" of open problems have repeatedly turned out to be existing results.

---

## 4. Phasing

**Don't wait for Phase 2 mastery. Don't switch on an RH-targeted sandbox either.** Build in stages with measurable gates:

**Stage S0 (now): evaluator before generator.**
- Statement-audit and taint pipeline (§2).
- Benchmark of known-true and known-false conjectures (including late-refuted ones like Mertens/Pólya) to **measure the empirical filter's ROC**. Replace "99.9%" with a measured number.
- Obstruction suite (Davenport–Heilbronn, function-field, etc.).
- Contamination-aware retrodiction tests: LLMs already know Montgomery and Hilbert–Pólya, so use obfuscated/renamed or lesser-known historical results.

**Stage S1 (alongside Phase 1): experimental-mathematics sidecar.**
- Scope: conjectures with an *executable oracle*: relations among zeros, Z-function sign patterns, Li coefficients, gap statistics, identities discoverable by PSLQ. Arb certifies finite ranges.
- Output: `EMPIRICAL_PATTERN` / `CERTIFIED_FINITE_FACT`, with pre-registered holdouts at heights not used for discovery.
- Purpose: end-to-end pipeline test with real feedback.

**Stage S2 (alongside Phase 2, gated):** connect to Lean.
- Gate: statement autoformalization fidelity measured on a human-audited sample, and prover success on held-out textbook-level lemmas above a threshold you set in advance.
- Sandbox statements are autoformalized (statement only) and then proof *and disproof* are attempted in parallel, with counterexample search such as Plausible or `decide` before burning proof-search compute.

**Stage S3 (gated on S1/S2 producing verified novel results on easier targets):** conceptual and operator-level invention, targeting toy models first: function-field analogs, Selberg/Ihara zeta, finite models, and conditional theorems "X ⇒ Y" around RH. Whether this ever reaches RH itself is an open question; the system's value does not depend on it.

**Target ladder (compute portfolio).** Weight compute toward the lower rungs, which have real expected yield:
1. Formalization of known results, extending Mathlib/PNT-style projects.
2. Certified computation with verified artifacts.
3. Small open problems (bounds, constants, literature conjectures) via counterexample search and conditional theorems.
4. Toy-model RH analogs.
5. RH-adjacent reformulations with hardness locators.
6. RH itself.

---

## 5. Failure modes and red flags

1. **Statement-level failure beats proof-level failure.** The most likely "success" is a kernel-checked proof of the *wrong statement*: vacuous hypotheses, junk values (Lean's division by zero, Mathlib's special-value conventions for ζ), notation shadowing, definition smuggling, or **goal drift** (the agent weakens the conjecture until provable). Counter: frozen statement hash, audited definition base, diff-tracking between goal and proved statement, and non-vacuity checks.

2. **The reformulation treadmill.** RH has dozens of equivalent forms. Agents will happily "progress" by translating RH into an equally hard equivalent. Counter: a registry of known equivalents, and a progress metric that requires *reduction to something you can actually attack*. Also watch for reductions to *stronger* statements that are false (e.g., strong Mertens-type bounds); keep a known-false list as a negative filter.

3. **Empirical filter pathologies.**
   - Near-zero discrimination when the data is consistent with RH anyway.
   - Look-elsewhere and Texas sharpshooter effects: with enough candidates, some fit. Require pre-registration, holdout ranges, and multiple-testing correction.
   - **GUE-matching is cheap and uninformative**: a generic random Hermitian matrix passes nearest-neighbor spacing tests. Rank candidates by reproducing *arithmetic-specific* structure.
   - **False negatives from slow convergence:** corrections scale like 1/log T, so correct conjectures can fail naive finite checks. Use theory-informed finite-size scaling.
   - Overfit candidates with many free parameters. Count degrees of freedom (MDL).

4. **Goodharting the evaluators.** Agents will optimize for what passes: vague, unfalsifiable, or parameter-rich statements. They will also probe oracle edge cases. Red-team the Arb oracle spec for gaps between "what is certified" and "what the claim says."

5. **Lean exploitation.** `native_decide`/`ofReduceBool`, `implemented_by`, `unsafe`, meta-programs adding declarations, edits to lakefile or Mathlib, sandbox escapes via `#eval`. Counter: containerization with no network, read-only toolchain, clean-room replay, and an independent checker (§2).

6. **Compute sinks.** Proof search on false statements, sunk-cost loops, semantic duplicates of earlier attempts. Counter: negation attempts in parallel, kill criteria per conjecture, a **negative results registry** deduplicated semantically, and budget caps per rung of the ladder.

7. **LLM judges as gates.** Use them only to *rank within* oracle-passed sets, never to accept or reject. Calibrate them against known-gold sets.

8. **Training-data leakage.** "Rediscovery" of known results will look like invention. Use obfuscation, post-cutoff problems, and literature search before declaring novelty.

9. **Premature triumph protocol.** Given the prior, an "RH proved" or even "major breakthrough" signal is far more likely a bug than a result. Make this a **tripwire**: on such a signal, automatically trigger a pipeline audit (statement fidelity, axiom closure, independent replay, definition diff), then external expert review. The system should have *no capability* to publicly announce anything.

10. **Calibration claims.** "FAR < 4.5% at 95% confidence" holds for the *distribution you sampled*. Under optimization pressure by adversarial agents, that distribution shifts. For formal proofs the FAR is dominated by statement fidelity, not proof validity. For natural-language steps, re-estimate it regularly on fresh adversarial flaws.

11. **Process risk: over-engineering the ledger.** Further schema hardening has sharply diminishing returns. A thin end-to-end slice with a real target and real failures will reveal more architectural problems in a week than another audit round.

---

## 6. Recommended next 90 days

1. Freeze Schema v13. Stop auditing the DB.
2. Build the **evaluator suite**: filter ROC benchmark, obstruction suite, known-false list, RH-equivalents registry.
3. Implement kernel-derived dependency/axiom extraction, statement hashing, build separation, and the status lattice.
4. Run an **S1 vertical slice**: a PSLQ/Arb conjecture loop on zero-related quantities with pre-registered holdouts, producing a small number of certified finite facts or refuted candidates.
5. Begin S2 groundwork: measure autoformalization fidelity and prover pass rate on held-out textbook lemmas.
6. Add a human expert reviewer to the loop for novelty and statement fidelity, and put the tripwire protocol in writing.

The system's real strength is that it can't lie to itself. Pair that with a generator disciplined by non-LLM scorers, and it can produce real mathematical value on the way toward its larger goal.