# Round 8 Audit: Phase 0.1 Re-Gate

**Verdict: Phase 0 is NOT PASSED.** Several Round 7 items are materially improved, but the submission contradicts itself in places, and at least five of its claims fail when I check them against the submission's own numbers. I audited only the submitted text. I could not inspect the database, logs, or code, so every "verified" below means "consistent or inconsistent with the evidence as presented."

---

## 1. Criterion-by-criterion ruling

| Criterion | Ruling | Reason |
|---|---|---|
| Normalized schema DDL | **FAIL** | The DDL does not implement the constraints the report says it enforces (B1). |
| Zero leaks | **CONDITIONAL** | The mitigation is plausible, but the evidence is 4 clean rounds, which is statistically empty (B4). |
| Format rejection ≤ 10% | **NOT DEMONSTRATED** | 0/4 has a 95% upper bound of about 53%. At least 29 consecutive clean rounds are needed to bound the rate below 10% at 95%. |
| Non-null convention + citation IDs | **FAIL** | The columns are non-null, but the content is wrong (B2, B3). |
| FK integrity | **PARTIAL** | `foreign_key_check` returned 0 violations, but `convention_id` and the citations have no FK target, and `ON DELETE CASCADE` is unsafe (B1). |
| One-sided Clopper-Pearson ≤ 5% | **ARITHMETIC OK, PROCEDURE UNPROVEN** | See B6. |
| Arb ball arithmetic | **PARTIAL** | The demonstrations are useful, but there are numerical errors and a logical gap (B5), and nothing is wired into the catalog. |

---

## 2. Blocking findings

### B1. Declared constraints are not in the DDL, and one is impossible
- The report says `INCONCLUSIVE ⇔ scope = NONE`. The DDL only has `NOT(INCONCLUSIVE AND LITERATURE_MATCH)`.
- The "⇔" is also false by the report's own counts. Scope `NONE` has 139 rows, but only 85 are `INCONCLUSIVE`. The other 54 are 49 `UNVERIFIED_SURVIVED_REVIEW` and 5 `REFUTED`.
- `CHECK(NOT (claim_status='KNOWN_THEOREM' AND attempt_status='REFUTED'))` is not in the DDL. It cannot be a SQLite `CHECK` on `attempts` anyway, because the check would reference another table. It needs a trigger, or a denormalized and FK-pinned status column.
- `ORACLE_VERIFIED` does not require a non-null `oracle_artifact_hash`. `FORMALLY_VERIFIED` has no constraints at all.
- `REFUTED` has no required `refutation_kind`, witness artifact, or scope. All 5 refutations in the catalog have scope `NONE`, so the system is recording refutations with no witness. That contradicts the report's own statement that refutations come from "counterexample witness artifacts."
- `ON DELETE CASCADE` from `claims` to `attempts` allows one `DELETE` to destroy negative evidence. Use `RESTRICT`.
- `convention_id` and `citation_ids_json` are free text with no `conventions` or `citations` table.
- `citation_ids_json` actually stores full citation objects, not IDs.
- `PRAGMA foreign_keys=ON` is per connection. Show that the writer sets it, and add a test that a violating insert fails.

### B2. Convention tracking, the F2 fix, is itself wrong
1. **Sign.** The M1_01 attempt text states `∂_t H_t = ∂_zz H_t`, which is a backward heat equation. The report's Unit PDE is `∂_t H = −∂_zz H`. For `H_t(z)=∫e^{tu²}Φ(u)cos(zu)du`, which is the standard normalization in both Rodgers–Tao and Polymath15, the correct form is `∂_t H_t = −∂_zz H_t`.
2. **ID versus text.** M0_02 has `convention_id = RODGERS_TAO_UNIT_PDE`, but its derivation text uses the Quarter PDE `∂_t H + ¼∂_zz H = 0`. The registry and the generated content disagree, and nothing detected it.
3. **Conversion direction.** Suppose `∂_t H = −¼∂_zz H` and set `K(s,z)=H(4s,z)`. Then `∂_s K = −∂_zz K`, so `t_quarter = 4·t_unit`. The report says `t_unit = 4·t_quarter`, which is inverted. Consequently `Λ_quarter = 4Λ_unit`. If this lemma was "proven" in Lean, either the statement differs from what is reported or the proof is about something else.
4. **Spurious premise.** To my knowledge, Rodgers–Tao and Polymath15 use the same normalization, so there is no RT-versus-P15 discrepancy. A Quarter convention needs a cited source that uses it, or it should be removed. As submitted, it risks corrupting the comparability of Λ bounds (≥0, ≤0.22).

### B3. Citation metadata appears wrong
These are mismatches against my recollection, not certainties. Each must be settled mechanically by a DOI/arXiv resolver.
- **Rodgers–Tao.** I recall arXiv:1801.05914 and DOI 10.1017/fmp.2020.6 (*Forum Math. Pi*), not 1801.07414 and `fms.2020.18`.
- **Polymath15 (arXiv 1904.12438).** I recall *Res. Math. Sci.* 6 (2019), art. 31, not *Experimental Mathematics* 30(4) pp. 514–550.
- **Bui–Conrey–Young** ("More than 41%…"). I recall *Acta Arith.* 150 (2011), not *Mathematika* 57.
- **GORZ.** I recall PNAS 116(23), pp. 11103–11110, DOI …1902572116, not …1902575116 and 11110–11115.
- GORZ proves Jensen hyperbolicity for each fixed degree d and sufficiently large shift n. It does not prove "Jensen hyperbolicity" in full. The M3_01 `KNOWN_THEOREM` label is only valid if the statement is exactly that scoped result.

A registry whose citations cannot be resolved cannot be the source of truth for `claim_status`.

### B4. Soak evidence is insufficient and the funnel is internally inconsistent
- The attempt list shows 3 `INCONCLUSIVE` and 1 `REFUTED` (R03, Montgomery). The funnel reports "Inconclusive = 4".
- The funnel is not monotone as claimed. Oracle-evaluated is 0, literature-matched is 0, and inconclusive is 4. A funnel stage must be a subset of its predecessor.
- R03 is `REFUTED` with oracle-evaluated = 0, so nothing refuted it. It is also a `KNOWN_CONDITIONAL` claim, which the CHECK as drafted does not protect. A model-review "refutation" must be recorded as `REVIEW_REJECTED` or `INCONCLUSIVE`, never `REFUTED`. `REFUTED` must be reserved for a witness artifact.
- The previous soak (…152153) leaked at R04, R06 and R09, which is at least 3 leaks in 9 rounds. A 4-round clean run after a configuration change cannot establish that the fix works.
- The 35 quarantined rows are asserted but only 10 are listed. Provide the full list with a query that reproduces the count, and unit tests for the allowlist ("acts on", "group acts") against adversarial strings such as "act as".

### B5. Numerical and logical errors in the Arb/Robin section
- **σ(5041).** 5041 = 71², so σ = 1 + 71 + 5041 = **5113**, not 5112. The report's value is wrong. Also, a single check at n = 5041 does not mean anything for Robin's criterion, which is a statement about all n > 5040.
- **Gap radius.** The gap between zeros 6709 and 6710 is the difference of two balls with radii 2.76e-32 and 3.62e-32. Its radius must be at least about 6.4e-32, but the report gives 2.10e-32. A ball subtraction that shrinks the radius is impossible, so these numbers were not produced by Arb as shown.
- **Precision versus radius.** At 115 bits, a midpoint near 7005 has an ulp of about 2e-31. Radii of about 3e-32 are below one ulp, which is inconsistent with the stated precision. Either the precision is misreported or the radii did not come from the ball arithmetic.
- **"Enclosure contains zero: True"** is not evidence that a zero exists. A ball for ζ that contains 0 merely fails to exclude a zero. Existence needs a rigorous sign change of Hardy's Z, via IVT or the argument principle. Uniqueness in the interval needs separate evidence. Both are absent.
- **"Arb 3.0".** Arb was merged into FLINT 3.x, so the engine version should be reported accurately.
- **Catalog integration.** `INTERVAL_CERTIFIED` attempts in the catalog number 0, and none of these results are in `oracle_artifacts`. The Arb work exists only as a demonstration.
- **One consistent result.** The perturbed-zero real part of about −1.247e-7 matches `δ·Im ζ'(ρ₁)`. That is a good sanity check.

### B6. Calibration procedure
- The arithmetic is correct: 1 − 0.05^(1/60) = 4.871% and 1 − 0.025^(1/60) = 5.963%.
- The two-sided CI exceeds the 5% gate and the one-sided bound passes. That is exactly the pattern a post-hoc switch would produce. I cannot confirm from this submission that the one-sided test was fixed before the data. Provide the commit hash and timestamp of the pre-registration, and the control-set hash.
- With n = 60 negatives and a 5% gate, the margin is zero: a single false accept fails the gate. Increase n to at least 100 negatives, which gives about 2.95% with 0 failures.
- The controls test the CAS oracle (arithmetic and PDE mutants). They do not test the LLM pipeline, since 0 of 4 soak rounds reached the oracle. A 100% TPR and TNR on author-designed controls proves little without a held-out split generated after the rules were frozen.
- `LITERATURE_CONSISTENT` is matched against the same registry that sets `claim_status`. That is circular and must not count as verification in any funnel or headline metric.

---

## 3. Minor findings
- Only 4 of 8 milestones are Lean-locked. Say so explicitly, or lock all 8.
- "Zero leaks across 136 claims and 178 attempts" holds only after quarantining 35 rows. State it that way.
- `oracle_artifacts.claim_registry_id` has no FK, and `convention_id` there is nullable.
- `claims.text_hash` is not `UNIQUE`.
- `claim_status` has no provenance fields (registry version, curator, source).

---

## 4. Is Phase 0 passed?

**No.** Phase 0.2 re-gate is required. Meanwhile:
- **Authorized:** Phase 1 and Phase 2 engineering in a sandbox that writes nothing to the promoted catalog and uses no promotion logic.
- **Not authorized:** Phase 1/2 integration into the catalog, any `ORACLE_VERIFIED`, `INTERVAL_CERTIFIED`, or `FORMALLY_VERIFIED` rows that count toward gates, and any novelty promotion.

### Phase 0.2 exit checklist
1. Ship DDL that matches the spec. Use triggers for cross-table rules. Require a non-null artifact for every verified status and a witness artifact for `REFUTED`. Use `RESTRICT` instead of `CASCADE`. Add `conventions` and `citations` tables with FKs. Add negative-insert tests, and show the connection pragma.
2. Add a mechanical citation resolver (DOI/arXiv metadata, title match) as a CI gate, and fix all entries.
3. Fix conventions. Use the correct sign, correct the direction of the factor-of-4 lemma (`t_quarter = 4 t_unit`), and cite a real source for Quarter. Add a validator that parses each derivation's PDE and checks it against `convention_id`.
4. Run a new soak of at least 30 rounds with zero leaks and zero format rejections, or ≤10% with an exact CI. Rebuild the funnel as subset-nested stage counts computed by one SQL query. Report `REVIEW_REJECTED` rather than `REFUTED` where there is no witness.
5. Correct the σ(5041) value and re-run the Arb items. Include raw Arb output, the precision, the python-flint/FLINT version, and the artifact hash.
6. Provide the pre-registration evidence for the Clopper-Pearson test, increase the negative controls to at least 100, and add a held-out set.

---

## 5. Directives for Phase 1 (zero isolation)

1. **Separate the claims.** Each result must say which of the following it establishes: existence of a zero (sign change of Z at ball-certified endpoints, via IVT), isolation (exactly one zero in the interval, via the argument principle or a monotonicity argument), on-line status, and simplicity. "Ball contains 0" is never an existence certificate.
2. **Rigorous counting.** Use Turing's method or the argument principle with explicit error terms to certify N(T). Do not infer completeness from a list of found zeros.
3. **Two independent decision paths.** Use two different algorithms (for example Riemann–Siegel and Euler–Maclaurin in Arb), or an independent engine, and require agreement of the ball verdicts.
4. **Lehmer/near-miss pairs.** Certify them by a sign pattern, for example `Z(a)>0`, `Z(m)<0`, `Z(b)>0`, or by certifying that the local extremum has the wrong sign. Derive the gap ball by ball subtraction in code. Do not transcribe it.
5. **Negative controls.** Sweep δ from 1e-3 down to near the ball radius, and include Gram-point and zero-free-gap cases. Record the minimum δ at which exclusion is still certified. A control at δ = 1e-6 only is too easy.
6. **Precision discipline.** Report the working precision and the precision implied by each radius. Adapt it automatically, and fail if a radius is below the ulp.
7. **Robin's criterion.** Treat the check as finite exact-integer arithmetic only, covering n = 5040, 5041 (σ = 5113), and a fixed finite range. State clearly that this is not evidence about RH. Use certified bounds for `e^γ n log log n`, with `γ` taken from a certified Arb constant.
8. **Catalog integration.** Every certified result gets an `oracle_artifacts` row (inputs, outputs, engine versions, precision, hash) and an attempt with `INTERVAL_CERTIFIED` and a non-null hash. The artifact must replay to the same hash.

## 6. Directives for Phase 2 (Lean 4)

1. **Pin the toolchain.** Pin the Lean and Mathlib versions in `lake-manifest`, and run `lake build` in CI. Every file must pass `#print axioms`, allowing only `propext`, `Classical.choice`, and `Quot.sound`. No `sorry`. Ban `native_decide`, which adds `Lean.ofReduceBool`.
2. **Statement locking.** Hash the elaborated type of each statement, not the source text. Lock all 8 milestones, or state which are excluded and why.
3. **Conversion lemma.** Prove it concretely: if `H` satisfies `∂_t H = −¼∂_zz H` (with explicit differentiability hypotheses), then `K(s,z)=H(4s,z)` satisfies `∂_s K = −∂_zz K`. Derive the Λ relationship `Λ_quarter = 4Λ_unit` from it. Confirm that the statement shipped matches the direction I derived above.
4. **Collision toy model.** `x² − (t−a)/2` is a toy model, so label it as one. It carries no evidential weight for the real claim. For the actual dynamics, formalize the zero-motion ODE `ẋ_k = −2Σ_{j≠k} 1/(x_k − x_j)` and the Csordas–Smith–Varga/Rodgers–Tao statements as hypotheses with cited sources.
5. **Robin arithmetic.** Prove `σ(5040) = 19344` with `decide +kernel`, or via multiplicativity (`Nat.Coprime` splitting, 31·13·6·8). Prove `σ(5041) = 5113` the same way. For the real inequality against `e^γ n log log n`, supply rational bounds on `log log` as separate verified lemmas, or restrict the statement to exact integer surrogates.
6. **Bridge.** Each Lean theorem must be linked to its claim row by the type hash. A `FORMALLY_VERIFIED` status requires the build log hash and the axiom report as an artifact.

---

**Bottom line:** the architecture is moving in the right direction, but the evidence package currently does not describe the system it claims to describe. Fix B1–B6 and the Phase 0.2 checklist, then resubmit for Round 9.