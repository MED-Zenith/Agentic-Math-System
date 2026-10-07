# Round 6 Audit: Post-Remediation Review

**Verdict: gates not passed.** The remediation is real in structure, but the report contradicts itself in several places, and the 10 promoted rows show that two of the gates are not met in substance. I am auditing your summary, not the database, so every finding below is inferred from the report's internal consistency and the row previews. I am also taking your description of my v5 prescriptions as given.

---

## 1. Gate scoreboard

| Gate | Status | Evidence |
|---|---|---|
| FORMAT_REJECTED out of DB, telemetry only | **Met** | Please confirm there is a separate telemetry table and no re-insertion path. |
| Zero reasoning/persona leaks | **Failed** | Two of the 10 new rows visibly leak (details below). |
| Two-tier status model | **Partial, with a schema violation** | `REFUTED_COUNTEREXAMPLE` appears as a `claim_status`, but your own enum has four values and it is not one of them. |
| Refutation without a mechanism becomes INCONCLUSIVE | **Unproven** | The DB holds 0 INCONCLUSIVE rows and 77 REFUTED rows (details below). |
| Control suite ≥95% | **Nominally met, statistically uninformative** | n = 10 (details below). |

**Leaks.** Two rows contain text such as "Step 1… Step 4, and conclude with a boxed threshold condition. I" and "I must act as , dir". That is the model restating its prompt in first person, with a persona name deleted from the middle. Either the leak audit ran before the soak (stale), or its regexes match persona names but not planning language. The "act as , dir" artifact also shows you are scrubbing by deletion, which hides contamination instead of rejecting it. A leak audit that reports 0 while the newest rows leak is a failed audit.

**Refutations.** A system that has just been told to stop recording unmechanized refutations should not have 77 REFUTED rows and zero INCONCLUSIVE. Either legacy rows were reclassified upward, or INCONCLUSIVE outcomes are not persisted, which discards negative information. Also, for OPEN claims, "REFUTED" is ambiguous. It could mean the claim was refuted or that the LLM's argument was rejected, and those are very different statements.

**Controls.** The sample is far too small:
- Five negatives with zero false positives is consistent with a true false-accept rate of up to about 45% (95% bound).
- The "≥95% accuracy" gate cannot be falsified at n = 10, since one error would give 90%.
- The controls are crude and visible to the developer, so overfitting is a risk.
- The "false Robin violation at n=5040" control needs checking. σ(5040) = 19344, while e^γ·n·ln ln n ≈ 19237, so the inequality literally fails at 5040. That is a true statement. It is false only as "5040 disproves RH", since Robin's criterion applies for n > 5040. If the control encodes the first reading, it is mislabeled. If it encodes the second, it tests the claim's logic, which a numeric oracle cannot judge.

**Other schema problems:**
- The tiers are not cleanly decoupled. `REFUTED_COUNTEREXAMPLE | UNVERIFIED_SURVIVED_REVIEW` is self-contradictory.
- `KNOWN_THEOREM | REFUTED` is presumably possible, and nothing guards against it.
- There are no illegal-combination constraints. Add DB CHECK constraints plus a legal-combination matrix.

---

## 2. Oracle sovereignty and the soak

**Sovereignty is asserted, not demonstrated.**

1. **Scope.** Sympy and mpmath cannot certify Rodgers–Tao (Λ ≥ 0) or the Polymath15 upper bound. Those results rest on deep analysis and large rigorous computations. So `ORACLE_VERIFIED` on those rows means the oracle checked some surrogate, such as a numeric comparison or a constant. That is status inflation.
2. **Same claim, different verdict.** Rodgers–Tao is ORACLE_VERIFIED in R10 and R18 but UNVERIFIED in R42. For a fixed claim, the verdict should not depend on the LLM's phrasing. This suggests the oracle input is derived from LLM output, which breaks statement binding.
3. **Rigor.** mpmath floats are not certified enclosures. A numeric "counterexample" is rigorous only when the computation is exact (integers, rationals) or uses interval or ball arithmetic. Sovereignty should be veto-only for heuristic numerics: they can refute, but they can never certify.
4. **No override evidence.** The report gives no count of cases where the adversary disagreed with the oracle, and none where sovereignty was actually exercised.
5. **Toy claims.** The M1_02 toy is a one-line symbolic check, yet it is stored as `UNVERIFIED_SURVIVED_REVIEW` instead of `ORACLE_VERIFIED`. So the oracle is not even firing where it should.
6. **Convention.** You say you enforced ∂ₜH + ¼∂ₓₓH = 0. The toy H = x² − (t−a)/2 satisfies this. But Polymath15 and Rodgers–Tao use ∂ₜHₜ = −∂ₓₓHₜ, as I recall them (please verify against the papers). Under a ¼ convention, t is rescaled by a factor of 4, so a bound like Λ ≤ 0.22 would become 0.88. Every stored bound needs an explicit `convention_id`, and the registry must carry the mapping. Otherwise you may have a silent factor-of-4 error between your toy and your cited constants.

**The soak is stable but mostly wasted.**
- 34 of 44 rounds (77%) were format-rejected. Only 10 rounds were productive, and exactly 10 rows were promoted. So every well-formed round was promoted, and nothing downstream filtered anything.
- Zero crashes is not meaningful when 77% of outputs are handled rejections.
- 57,800 tokens over 44 rounds is about 1,300 per round. That is very low for a 550B reasoning model over about 82 s per round. Please split the count into prompt, completion and reasoning tokens, and say whether rejected rounds are included.
- The likely root cause of both the rejections and the leaks is the same: chain-of-thought is entering the content channel, and the extractor grabs the first "Step 1" it sees, even when that is the model's planning text. This would also explain the fragment-like previews ("1. f(s) satisfies a functional equation f(s) = \", a leading "**").

---

## 3. The 10 promoted entries

None of these is a discovery. All are reproductions of known results or toy examples, which is fine for regression, but the labels must not suggest otherwise.

| Rows | Assessment |
|---|---|
| M0_02 R10, R18 (Rodgers–Tao, ORACLE_VERIFIED) | **Reject and quarantine.** They contain prompt-echo leaks, and the oracle label is unjustified (see §2). |
| M0_02 R42 | The cleanest of the three, but UNVERIFIED. Relabel it as literature-consistent after a full-text read. |
| M1_01 R20, R36 (Polymath15, ORACLE_VERIFIED) | **Hold.** The oracle label is inflated, R36 starts with a stray "**" (a slicing artifact), and there is a convention risk (see §2). Check the stored bound against 0.22. Platt–Trudgian later improved it to about 0.2, so attribution matters. |
| M1_02 R13, R21, R29 | **Dedupe to one.** The three share an identical opening. The claim_status is an invalid enum value. The toy is a trivially true illustration of a root collision under backward flow, not a refutation of anything about ζ. It should be FALSE_KNOWN if it refutes a strawman, or just a unit-test artifact. |
| M3_01 R07 (GORZ) | `KNOWN_THEOREM \| UNVERIFIED_SURVIVED_REVIEW` is meaningless for a literature result. The scope is also critical: GORZ proves hyperbolicity of Jensen polynomials for each fixed degree d for all sufficiently large shifts, plus small-degree cases. All shifts for all d is the Pólya-equivalent of RH. Check that the text does not overclaim. |
| M3_02 R32 (Davenport–Heilbronn) | The stored text is a mid-enumeration fragment truncated inside a formula. It is not self-contained. Check the functional-equation statement (it relates f(s) to the conjugate series at 1−s) against the full text. |

Previews are clipped at about 140 characters. The leak audit must run on full text, not previews.

---

## 4. Directions for the next phase

Do not expand into Arb or Lean until **Phase 0** passes. Building a rigorous layer on a leaky and ambiguous pipeline will contaminate it.

### Phase 0 (blocking)

1. **Extraction.** Consume only the final-answer channel, or disable or separate reasoning output at the API or parser level. Prefer schema-constrained output (`claim_id`, `statement`, `argument`, `conclusion`). Reject, never scrub, any text matching first-person planning language ("I must", "I need to", "the user", "act as") or any ≥8-gram overlap with the system prompt.
2. **Cleanup.** Quarantine R10 and R18 and dedupe M1_02. Re-run the leak audit on full text of all 152 rows and print the matching rule for each hit.
3. **Schema.** Enforce the four-value `claim_status` enum with a CHECK constraint, and migrate the 3 `REFUTED_COUNTEREXAMPLE` rows. Add these columns:
   - `claim_registry_id`
   - `convention_id`
   - `is_control`
   - `full_text_hash`
   - `oracle_artifact_hash`
   - `verification_scope` ∈ {EXACT_ARITHMETIC, SYMBOLIC_IDENTITY, INTERVAL_CERTIFIED, FLOAT_HEURISTIC, LITERATURE_MATCH, NONE}
   - `refutation_kind`
   
   Allow `ORACLE_VERIFIED` only for the first three scopes. Literature claims get a separate `LITERATURE_CONSISTENT` status. Every REFUTED row needs a replayable artifact. Persist INCONCLUSIVE rows.
4. **Statement binding.** The oracle's input must come from the registry's canonical claim spec, never from LLM-authored code or text.
5. **Dual-implementation rule.** `ORACLE_VERIFIED` requires two independent computations to agree (for example sympy plus mpmath/PARI/Arb). Disagreement gives INCONCLUSIVE.
6. **Sovereignty tests:**
   - Conflict injection: an adversary that wrongly attacks oracle-true claims and wrongly endorses oracle-false claims must never change a verdict.
   - Mutation testing: small perturbations of true identities must flip the oracle.
   - Log all override events.
7. **Controls.** Expand to at least 100 items, stratified, including near-miss pairs (the Robin case, convention-shifted constants, GORZ overreach to "all n"). Add a blind held-out set and use three-valued scoring (TRUE, FALSE, INCONCLUSIVE). Gate on the false-accept rate: by the rule of three, zero false accepts in at least 60 negatives bounds the rate near 5% at 95% confidence. Report Clopper–Pearson intervals, not point accuracy.
8. **Soak re-run.** Gates:
   - Format rejection ≤10%.
   - Full-text leaks = 0.
   - Enum violations = 0 (enforced by the DB).
   - Duplicate rate <10%.
   - 100% independent replay of ORACLE_VERIFIED rows and a 20% sample of REFUTED rows.
   - A yield funnel in the report: rounds → well-formed → oracle-eligible → verified → novel.

### Phase 1: Arb/FLINT zero isolation (after Phase 0)

- Use python-flint, or direct bindings to FLINT 3 (which now contains Arb). Confirm your build exposes `acb_dirichlet_hardy_z`, `acb_dirichlet_isolate_hardy_z_zero` and `acb_calc_integrate`.
- The harness chooses intervals, precision and the precision ladder (for example 64 → 128 → 256 → cap). The LLM may only propose claims, which are evaluated as certified predicates.
- Use three-valued logic. Sign change with enclosures excluding 0 at the endpoints gives a certified zero. An enclosure containing 0 gives INCONCLUSIVE after the precision ladder, never an inferred "no zero".
- Counting on the critical line requires a rigorous N(T) via the argument principle or Turing's method. "N sign changes found" proves existence of zeros, not that there are no others.
- Differential tests:
  - Compare against mpmath `zetazero` and published Odlyzko values.
  - Include the first Gram's-law failure (around Gram index 126 in the usual indexing).
  - Include the Lehmer pair near t ≈ 7005.06.
  - Run planted-falsehood perturbations.
- Store certificates (endpoints, Z-value enclosures, precision, library versions) as hashed artifacts.
- Stretch goal, after zeta zeros are solid: real-rootedness of Hₜ on [0, X] at fixed t. This needs rigorous truncation and tail bounds for Φ(u) and a registry-fixed convention. Do not attempt to reproduce Λ ≤ 0.22.

### Phase 2: Lean 4 scaffolding (typecheck only)

- Pin the toolchain and the Mathlib commit. Run in a sandbox with no network, a timeout and a memory cap.
- `FORMALLY_VERIFIED` requires all of the following:
  - Zero errors.
  - No `sorry` or `admit`, and `#print axioms` showing only propext, Classical.choice and Quot.sound.
  - No user `axiom`, `unsafe`, `implemented_by` or custom `macro`/`elab`.
  - `native_decide` is excluded or classed separately, because it adds an axiom.
  - The statement is the registry's human-authored Lean statement, with the LLM supplying only the proof body.
  - The statement is human-reviewed. Autoformalization statement drift is the main failure mode.
- Add an interim label, `STATEMENT_TYPECHECKS`, which is explicitly not a verification.
- Start with targets that are actually provable: the toy quadratic and its heat-equation identity, σ(5040) by `decide` or `norm_num`, and the corresponding negations as refutation controls.
- Formalize Rodgers–Tao, Polymath15 and GORZ as statements only, or as explicit hypotheses with provenance feeding KNOWN_CONDITIONAL. Do not try to prove them.
- Include adversarial gate tests: proofs using `sorry`, `axiom`, `native_decide` and altered statements must all be rejected. Calibrate the generator's compile rate on easy Mathlib lemmas before attributing failures to problem difficulty.

### Acceptance for moving on

Phase 1 and 2 work begins only when the Phase 0 soak shows zero leaks, zero enum violations, ≤10% format rejection and 100% replay of oracle verdicts, with an expanded control suite meeting the false-accept bound.