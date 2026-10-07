# Post-Remediation Audit of Project REINMANN (v5)

I have no access to the text of the v4 audit in this conversation, so I am grading against the directives as you describe them and against the data you supplied. The direction is right, but the data contradicts several of your "completed" claims. The pipeline is not yet trustworthy enough to produce verified output.

---

## 1. Remediation scorecard

| Directive | Verdict | Evidence |
|---|---|---|
| Bounded milestones | **Substantially done** | The tiering is sensible, and the Tier 0–2 facts are correctly stated (Hardy, Rodgers–Tao Λ≥0, Polymath15 Λ≤0.22, Montgomery under RH, the mollifier θ<1/2 barrier). The Tier 0 items are not yet working as controls (see below). |
| Reasoning-leak purge | **Not done** | A KNOWN_THEOREM entry (`M2_01_..._R30`) begins "I need to follow the R:MATHEMATICIAN persona…". The Robin entry begins "We are asked to analyze…". Leaks persist, and one sits in the most trusted class. |
| Flaw extractor | **Not working** | The Rodgers–Tao and Robin refutations carry the identical string "Deductive gap: missing analytic hypotheses, unproven limit interchange…". That is a fallback template, not a diagnosis. The R13 refutation has an empty `MECHANISM: )`, and an empty-reason refutation should not be a valid state. |
| Taxonomy | **Right design, wrong semantics** | Claim status and proof-attempt status are conflated (see below). |
| CAS oracle | **Correct but toy-scale, and not authoritative** | The sympy check is right: ∂ₜH = −½ and ¼∂ₓₓH = +½, so the residual is 0, and the roots are ±√((a−t)/2)·i for t<a. But it certifies a quadratic, not Ξₜ, and the LLM adversary was allowed to refute R13 anyway. |
| Davenport–Heilbronn gate | **Conceptually sound, misapplied** | It fired on the Levinson–Conrey mollifier entry (R14), which is built from arithmetic Dirichlet-polynomial input, and on the DH milestone itself (R32), which is a known theorem about the absence of an Euler product. |

### Taxonomy contradictions
- Rodgers–Tao is KNOWN_THEOREM at R10 and R18 and REFUTED at `ROUND_137`. The REFUTED label presumably attaches to an LLM "deconstruction" attempt, but the catalog doesn't say so.
- The DH milestone is KNOWN_THEOREM at R08 and REFUTED at R32.
- Status needs two fields: `claim_status` (is the statement true or known, according to a curated registry) and `attempt_status` (did this particular LLM argument hold up).

### Control failures
- Tier 0 is meant to be a calibration suite. A true theorem being refuted, and the DH gate rejecting the DH theorem, are false-negative failures on positive controls.
- No negative controls are reported at all, such as known-false claims or known-flawed RH "proofs" that must be refuted.
- Until you publish a confusion matrix over both control types, the pipeline is uncalibrated.

### Encoding corruption
- LaTeX backslashes are being replaced by `/` (`/Xi`, `/xi`, `/sum`, `/frac`, `/the`), and non-ASCII characters become `?` (`?(n) < e^? n log log n`).
- This is a serialization bug. It will break any downstream parse, autoformalization, or hashing, and it likely also affects the format-rejection rate.

### Normalization hazard
- The toy uses ∂ₜH = −¼∂ₓₓH. Rodgers–Tao and Polymath15 use H_t(z) = ∫ e^{tu²}Φ(u)cos(zu)du, with ∂ₜH = −∂_zz H.
- Pin one normalization in code and tests. Otherwise the Λ-bounds will silently be off by a factor of 4 in the time scale.

### Provenance
- KNOWN_THEOREM appears to be assigned by milestone seeding, not by verification. The text stored is the LLM's restatement, not a canonical statement. That makes the label an assertion.
- The GORZ entry claims "effective bounds". As I recall, the published result is for fixed d and all sufficiently large n. Check this against the paper before accepting the label.

---

## 2. Behavior across the 41-round soak

- **Stability** is real: no crashes, and 86.5 s × 41 ≈ 59 min is consistent with the reported elapsed time.
- **"Fresh run" is questionable.** The catalog has 234 entries over 41 rounds, and an entry named `ROUND_137` exists. Either the DB carries legacy rows or the round counter differs. Report only rows with the run's `run_id`.
- **Composition** (of 234 entries):
  - FORMAT_REJECTED: 39.3%
  - REFUTED and REFUTED_COUNTEREXAMPLE: 33.8%
  - ADVERSARY_PASSED: 22.2%
  - KNOWN: 4.7%
  - **Formally or oracle-verified: 0**
- **Yield:** roughly 55 of the 142 non-format entries are refuted, 52 are adversary-passed, and 11 are known. The known ones are dominated by duplicates (Rodgers–Tao appears at least twice). Novel, non-duplicate, checked content is close to zero.
- **ADVERSARY_PASSED is weak evidence.** The proposer and the adversary come from the same model family, so their errors are correlated. Rename it `UNVERIFIED_SURVIVED_REVIEW` and exclude it from any headline counts.
- **Token accounting looks off.** 56,671 tokens over ~3,630 s is about 15.6 tok/s, or about 1,380 tokens per round, or about 240 per catalog entry. That is implausibly low for the reasoning text that leaked, so reasoning tokens are probably excluded. Log prompt, reasoning, and completion tokens separately.
- **The loop re-asks known theorems about five times each.** That is useful once as a calibration check and wasteful after that.

---

## 3. Remaining limitations

1. **No formal verification.** Nothing is checked in Lean 4, and no statement is even typechecked. I am inferring this from the absence of any report.
2. **The oracle covers a toy only.** There is no rigorous evaluation of ξ, Ξₜ, or zeta zeros.
3. **Format rejection is 39% of the catalog.** Storing these rows is itself a design flaw.
4. **There is no arbitration rule** when the oracle and the LLM disagree. R13 is the live example.
5. **Silent fallbacks** in the flaw extractor and mechanism labelling.
6. **The DH gate is a necessary-condition screen,** and a keyword check would be trivially gamed by mentioning "Euler product".
7. **Single-model dependence** with no independent second family.

---

## 4. Prescribed next steps (ordered, each with an acceptance gate)

**Step 1: Fix data integrity (days, not weeks).**
- Fix the backslash and Unicode serialization (use UTF-8 and JSON, with no custom escaping).
- Forbid empty or default `MECHANISM` values. A refutation without a specific cited step becomes `INCONCLUSIVE`.
- Strip reasoning at the API level, using separate reasoning and content channels with a hard parse, not regex.
- Stop persisting FORMAT_REJECTED rows. Count them as per-round telemetry instead.
- Dedupe by a hash of the normalized statement.
- *Gate:* zero leaked-persona strings in a regex audit of the whole DB, and format-rejection under 5% per round.

**Step 2: Split the status model.**
- `claim_status ∈ {KNOWN_THEOREM, KNOWN_CONDITIONAL(hyp), OPEN, FALSE_KNOWN}`, sourced from a human-curated registry with citations (arXiv/DOI) and a canonical statement. The LLM never assigns this field.
- `attempt_status ∈ {ORACLE_VERIFIED, FORMALLY_VERIFIED, REFUTED(step, evidence), INCONCLUSIVE, UNVERIFIED_SURVIVED_REVIEW}`.
- Add a `restatement_fidelity` check, comparing the LLM text against the canonical statement.

**Step 3: Build a real control suite with a confusion matrix.**
- Positive controls: the Tier 0 and Tier 1 theorems, which must be passed.
- Negative controls (at least 20):
  - "Λ < 0".
  - "All zeros of the Davenport–Heilbronn function lie on the line".
  - Planted-flaw RH "proofs", such as an invalid limit swap or circular use of the functional equation.
  - False Robin-type claims.
- *Gate:* ≥95% on both control sets before any open-problem round runs. Report it every soak.

**Step 4: Make the oracle authoritative and rigorous.**
- Add ball arithmetic (python-flint/Arb) and mpmath for ζ and Ξ evaluation and zero isolation. Rigorous intervals matter more than float checks.
- Fix a single H_t normalization with unit tests against the published conventions.
- Arbitration rule: for any claim the oracle can decide, the oracle verdict is final and the LLM adversary cannot override it. A disagreement is logged as a pipeline-bug candidate.
- Turn the DH gate into a discriminating test. Any proposed argument must name the lemma that uses the Euler product, and that lemma must fail on a DH-type function. Numerically locate its known off-line zeros, near Re ≈ 0.8 and Im ≈ 85.7 (recompute these, don't trust my memory). Scope the gate to full-strength RH or GRH claims only, not to mollifier or zero-density results.
- Tier 3 checks that can actually be verified: compute Jensen polynomial coefficients rigorously for small d and n, and certify real-rootedness with Sturm sequences or interval root isolation.

**Step 5: Start Lean 4 with a low-risk ladder.**
- (a) Formalize the toy heat identity and root bifurcation, as a smoke test of the pipeline.
- (b) Formalize Tier 0–1 statements only, with the proofs left as `sorry`. This tests statement fidelity and typechecking, and a human reviews the statements for vacuity or mis-formalization.
- (c) Build certificate-checking lemmas, so that numeric certificates from Step 4 are checked in Lean.
- Do not attempt Rodgers–Tao, Polymath15, or Levinson–Conrey proofs. As far as I know, the required analytic infrastructure is not in Mathlib.
- `FORMALLY_VERIFIED` requires no `sorry`, an audited `#print axioms`, and a statement matching the registry.

**Step 6: Add a second model family as an adversary,** and log the cross-model disagreement rate.

**Step 7: Fix reporting.**
- Report per-round yield (valid, novel, non-duplicate, oracle-checked).
- Report the separated token counts.
- Report control-suite metrics.
- Present the milestone loop as running once per milestone, plus periodic regression, not as repeated re-derivation.

**Recommended re-soak criteria** for the next run:
- Zero leaks and ≥95% control accuracy.
- Format rejection under 5%.
- Every REFUTED entry has a specific, non-template mechanism.
- At least some entries reach `ORACLE_VERIFIED` or `FORMALLY_VERIFIED`.
- The `run_id` isolates the run from legacy data.

**Bottom line:** the scoping has become honest, but the evidence layer is not yet credible. Close the integrity and control-calibration gaps first, then widen the oracle and Lean coverage.