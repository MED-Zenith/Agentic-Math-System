# Round 9 Audit and Referee Report: Project REINMANN, Phase 0.2 Re-Gate

**Scope of review.** I have only the text of this submission. I did not run the repo, the SQLite file, the Arb notebooks or the Lean build. Where I say "verified" below, I recomputed it by hand from the numbers you gave. Where I say "unverified," I am relying on your assertion, which is not gate evidence. Some items below are discrepancies inside the submission itself.

## Verdict

**Phase 0 is not yet officially PASSED.** Round 9 closes most of B1–B6 in substance, and the arithmetic mostly checks out. But I found several internal contradictions and likely factual errors, three of them in exactly the areas the gate exists to protect: catalog integrity, citation provenance and certificate rigor. All are cheap to fix. I am not opening any new design work, so Round 10 is a narrow close-out.

## What I independently verified (correct)

| Item | Check |
|---|---|
| σ(5040)=19344 | 5040=2⁴·3²·5·7, so 31·13·6·8=19344 ✔ |
| Robin threshold at 5040 | e^γ·n·ln ln n ≈ 19237.06, surplus ≈ +106.94 ✔ (5040 is the known last exception) |
| σ(5041)=5113 | 5041=71², so 1+71+5041=5113 ✔ |
| Threshold at 5041 | Derivative argument gives ≈19237.06+4.03=19241.09 ✔ |
| Rescaling direction | K(s,z)=H(4s,z), ∂ₛK=4H_t=−H_zz, so t_q=4t_u and Λ_q=4Λ_u ✔ |
| Sign of unit PDE | ∂ₜ∫e^{tu²}Φcos(zu)du=−H_zz ✔ |
| Hardy Z near γ₁ | Z<0 before, Z>0 after (Z(0)=ζ(½)<0). The implied slopes are ≈0.79 on both sides, consistent with Z′(γ₁) ✔ |
| Lehmer pair | Indices 6709/6710 near 7005.06/7005.10 ✔. Gap 0.0376985 ✔. Ball radius 3.59e-56+2.17e-56=5.76e-56 ✔ |
| Clopper–Pearson, 0/100 | One-sided 1−0.05^{1/100}=2.951% ✔. Two-sided 1−0.025^{1/100}=3.622% ✔ |
| Catalog arithmetic | Claims 4+2+30+67=103 ✔. Attempts 85+3+36+4+5+49=182 ✔. Scope split sums to 182 ✔. Quarantine 2+3+6+16+5+1+1+1=35 ✔. Funnel counts reconstruct as 97=5+49+36+4+3, 92=49+36+7, 7=4+3 ✔ |

## Answers to the six mandate questions

### 1. DDL, FK integrity, triggers, constraints: substantially good, with defects

**Resolved:**
- Normalized `conventions` and `citations` tables.
- `claims.convention_id NOT NULL` with `ON DELETE RESTRICT`.
- UNIQUE `text_hash`.
- Status and scope CHECKs.
- Witness requirements on ORACLE_VERIFIED, INTERVAL_CERTIFIED, FORMALLY_VERIFIED and REFUTED.
- Legacy refutations demoted.

**Defects (R9-D1 to R9-D6):**
- **R9-D1 (blocking): the UPDATE trigger is missing from the dump.** The prose says `trg_prevent_refute_known_theorems_insert` "& update" are installed. The dump contains only the INSERT trigger. Either the dump is incomplete or the trigger doesn't exist. A constraint that only guards INSERT is bypassed by `UPDATE attempts SET attempt_status='REFUTED'`. Provide `SELECT sql FROM sqlite_master WHERE type='trigger'` verbatim, plus a test that attempts the UPDATE path.
- **R9-D2 (blocking): there is no trigger on `claims` UPDATE.** Today an OPEN claim can carry a REFUTED attempt, and then be flipped to KNOWN_THEOREM. The invariant "no REFUTED attempt on a KNOWN claim" needs enforcing from both sides.
- **R9-D3 (blocking): `attempts.oracle_artifact_hash` references only the artifact hash.** Nothing forces `oracle_artifacts.claim_id = attempts.claim_id`, or the artifact's `verification_scope` to match the attempt's. An ORACLE_VERIFIED row can cite another claim's artifact. Add a `UNIQUE(artifact_hash, claim_id, verification_scope)` on the artifact table and a composite FK from attempts. Add a CHECK that `oracle_artifacts.convention_id` equals the claim's convention, or enforce it by trigger.
- **R9-D4: `citation_ids_json` is a JSON blob.** It has no referential integrity, which is the opposite of the B1 normalization intent. Replace it with a `claim_citations(claim_id, citation_id)` junction table with FKs. Add `FOREIGN KEY (source_citation_id) REFERENCES citations`, which `conventions` currently lacks.
- **R9-D5: `oracle_artifacts` has no CHECKs.** Verdict columns are free text, nothing requires `engine_1_name != engine_2_name`, and nothing requires verdict agreement for ORACLE_VERIFIED. State what the two engines are for the Arb artifacts and why they are independent. An Arb run and an Arb re-run is not a two-engine check.
- **R9-D6 (cosmetic): the trigger message is misleading.** It says "without valid counterexample artifact," but the trigger aborts unconditionally. If a genuine refutation of a KNOWN_THEOREM appears, that is a catalog-error incident, so give it a distinct path rather than silent abort.

PRAGMA foreign_key_check at 0 is necessary but weak evidence given D3. "5 tests passing" is too few for this many invariants. I want at least one negative test per CHECK and per trigger, on both INSERT and UPDATE paths.

### 2. Conventions, rescaling and citations: math correct, provenance not clean

**Resolved:** the rescaling direction and sign are now right.

**Defects (R9-C1 to R9-C3):**
- **R9-C1 (blocking): the Quarter PDE is attributed to Newman 1976.** As I understand it, Newman's H_λ(z)=∫e^{λu²}Φ(u)cos(zu)du is the unit convention (∂_λH=−∂_zzH), which is also the one Polymath15's Λ≤0.22 and de Bruijn's Λ≤½ use. I do not believe Newman 1976 states a ¼∂_xx form. Please quote the exact equation and page from the source. Otherwise attribute the quarter form to wherever it actually appears (or drop the attribution), and cite Newman for the unit convention. The mechanical resolver confirms that a paper exists, not that it says what the catalog says it says.
- **R9-C2 (blocking): the GORZ arXiv ID looks wrong.** You list arXiv:1905.02558. My recollection is that "Jensen polynomials for the Riemann zeta function and other sequences" is arXiv:1902.07310. PNAS 116(23):11103–11110 is correct. If the ID is wrong, the claim that "all citations were mechanically verified via CrossRef/arXiv" is false, and I need the resolver's raw logs for every row, including the title string returned for each ID. I could not confirm the Newman, Montgomery and Davenport–Heilbronn DOIs from memory, so show the resolver output for those too.
- **R9-C3: the scope of the 0.88 statement.** Λ_q≤0.88 is correct only conditional on the quarter convention being the one stored for the claim. The validator should refuse any Λ-statement lacking a `convention_id`. Λ≥0 (Rodgers–Tao) is scale-invariant, so store it once and don't convert it.

The GORZ scoping (fixed d, n≥n₀(d)) is correct and appropriate.

### 3. Arb arithmetic and catalog integration: numerics fine, certificate claims overstated

**Resolved:** the σ values and Robin surpluses, the IVT sign pattern and the catalog integration (3 INTERVAL_CERTIFIED attempts with artifacts) are all fine.

**Defects (R9-A1 to R9-A4):**
- **R9-A1: internal contradiction in the Lehmer artifact.** The text says rad(gap)=5.76e-56, then "rad(gap)=…=1.01958e-56 (strictly above ulp)". These cannot both be right, since 3.59+2.17=5.76. Correct the record and say which number is stored in the artifact hash payload.
- **R9-A2: the IVT certificate must use exact endpoints.** 14.134 and 14.135 are not dyadic. State that they were evaluated as exact rationals (`fmpq`) or as balls provably containing them. Otherwise the sign-change claim is about a different point.
- **R9-A3 (blocking for the label): "zero 1" and "zeros 6709/6710" are index claims the artifact does not prove.** An IVT sign change proves a zero exists in [14.134,14.135]. It does not prove it is the *first* zero. Doing that needs a rigorous zero count N(T), by argument principle or Turing's method with certified bounds, up to the interval. Same for 6709/6710. Until then the claims must read "a zero of ζ(½+it) lies in [a,b]." Likewise, the Lehmer "certified gap" shows only that two distinct zeros exist at distance ≥0.0376. It does not show they are consecutive, so it is not a certified minimum local spacing. It also shows nothing for the "zero balls" if they came from a root-finder radius (3.59e-56 looks like a Newton tolerance, not an enclosure). Each ball must be backed by a sign change or interval Newton/Krawczyk contraction at that radius, or reduced to what is actually certified.
- **R9-A4: the sweep negative control is under-described.** "Midpoint > radius" over δ from 1e-2 to 1e-6 is fine as a control but should be recorded with the target, the perturbation form and the precision.

I also need the code, or at least the exact `python-flint` calls, for Z(t). The Hardy Z/θ implementation should be shown, not just its outputs.

### 4. Calibration suite: sound in form, over-interpreted

The CP arithmetic is correct and the design is a clear improvement: pre-registered gate, one-sided bound, 100 negatives. Concerns:
- **Weak evidence for what you will use it for.** 0/100 supports "FAR ≲ 3%" on this distribution. That is adequate for a Phase 0 sanity gate, but not for any later promotion claim. Say so explicitly in the gate document. The Phase 3+ promotion gate needs a much lower, separately pre-declared bound, or a mechanism that does not rest on FAR (e.g. oracle/Lean witnesses only).
- **Provenance of "pre-registration."** A self-reported timestamp and a bare SHA-256 are weak. Anchor the hash in a git commit (signed) or an external timestamp. Note also that soak runs at 13:57 precede your 14:30 pre-registration, and the Round 8 findings were known. The suite was therefore built after seeing failure modes. State how negatives were generated, and by which model(s). Adaptive and same-model-authored negatives typically overstate TNR.
- **Missing metrics.** Report the TPR lower bound (50/50 gives a 95% one-sided CP lower bound of ≈94.2%), and the negative breakdown by failure class (sign/convention errors, off-by-one constants, quantifier errors, false-but-plausible lemmas, near-misses of true theorems). "Overall accuracy 100%" on a 1:2 imbalanced set is not informative. Drop it.
- **Contamination check.** Confirm none of the 150 items were used in developing the validator, regexes or review prompts. Ideally add a small sealed holdout (e.g. 30 negatives) generated by a different party or model and evaluated once.

I accept the suite as methodologically adequate for Phase 0 once the provenance items are answered. It is not accepted as evidence of low real-world false-accept risk.

### 5. Is Phase 0 officially PASSED?

**No.** Items that block:
- **Catalog:** R9-D1, D2, D3.
- **Citations:** R9-C1, C2. With C2 the mechanical-verification claim itself is in doubt.
- **Certificates:** R9-A1 (contradictory numbers), A3 (index/consecutiveness overclaims).
- **Soak statement (new, R9-S1):** "Format rejection 0.0%" and "leak elimination at source" conflict with 35 quarantine rows and 29 telemetry rejections. The sample quarantine IDs include 14 LEAK_DETECTED rows from soak `…_152153`, which is after the `enable_thinking=False` fix. A 0% rate is only possible if the denominator or window excludes them. Define the window, numerator and denominator, and report the rate over all generated attempts, not over survivors. Funnel Stage 2 equals Stage 1 (182=182) by construction if rejects were never inserted, which is survivorship. Also reconcile 35 vs 29, and fix the literal `\n` artifacts in the quarantine report. If the true rate is >10%, the gate fails on its stated threshold. If it is ≤10% it passes, but then say so honestly.

Non-blocking but required: R9-D4–D6, R9-A2, A4, and the calibration provenance items. The funnel's monotonicity is verified. Note, though, that Stage 5's "7 certified" includes only the calibration-curriculum items, so "Novel promoted: 0" is trivially expected and carries no information.

### 6. Authorizations and directives

**Phase 0 close-out (Round 10 deliverables):**
1. Full `sqlite_master` dump, with INSERT and UPDATE triggers on `attempts` and a claims-side trigger. Add the composite FK, the `claim_citations` table, and the artifact CHECKs. Provide a test matrix of at least one negative test per constraint and trigger path.
2. Resolver raw logs for all citations. Correct the GORZ arXiv ID if I am right. Fix or retract the Quarter-PDE/Newman attribution with a quoted source equation.
3. Corrected Lehmer artifact radius. Relabel every zero claim as "a zero in [a,b]," and add exact-rational endpoint evidence. Either add a rigorous N(T) counting certificate or keep the claims unindexed. Remove "certified gap" wording unless consecutiveness is certified.
4. A soak-rate definition with all-attempt denominators, and a reconciliation of quarantine vs telemetry counts.
5. Calibration provenance (git/external anchor, generation method, contamination statement) and the TPR bound.

**Phase 1 (zero isolation): conditional, limited authorization now.**
- **Authorized now:** read-only and infrastructure work. This covers building the Arb isolation pipeline (Z-function evaluation, sign-change search on exact-rational grids, Turing-style counting) and re-running it on known zero ranges as a calibration. Output goes to a staging area, not into promotable catalog statuses.
- **Not authorized until Phase 0 passes:** inserting any Phase 1 result as INTERVAL_CERTIFIED in the main catalog, and any claim of novelty.
- **Standing rules for the campaign:** every certificate is existence of a zero (sign change) plus, where claimed, a separately certified count. Never infer simplicity, ordering or indexing from isolation alone. Every artifact records precision, endpoints as exact rationals and software versions. Every result is re-checked by a second independent method (e.g. a different precision and a different Z implementation, or mpmath-versus-Arb at a minimum). State that this is calibration against known zeros.

**Phase 2 (Lean 4): authorized to proceed in parallel**, because it does not depend on the Phase 0 gate, with these directives:
- `convention_rescaling_factor_4` is well-posed, but the Lean statement as quoted proves only the PDE transfer, not "Λ_q=4Λ_u" as your text claims. Either define Λ in Lean and prove the relation, or state only what is proved. Make differentiability hypotheses explicit in `QuarterHeatPDE`/`UnitHeatPDE`.
- `Nat.divisorSigma` is not a Mathlib name I recognize. The standard object is `ArithmeticFunction.sigma 1 n`. A bare `by decide` at n=5040 will probably fail on kernel reduction/recursion limits. Use `decide +kernel` or an explicit proof through `sigma_one_apply`/`Nat.divisors`, or a multiplicativity proof via prime-power formulas. Prohibited: `sorry`, `native_decide`, and new axioms.
- Evidence required to enter the catalog as FORMALLY_VERIFIED: the pinned Lean/Mathlib versions, a clean `lake build` log, `#print axioms` output limited to the standard three (`propext`, `Classical.choice`, `Quot.sound`), and the file hash recorded in `lean4_proof_hash`.
- Keep `toy_collision_polynomial` clearly labeled; nothing built on it enters the catalog as a statement about ζ.
- Prove the Robin cases σ(5040)=19344 and σ(5041)=5113 only as exact integer facts. The inequality against e^γ n ln ln n involves transcendentals and stays in the Arb layer unless explicitly formalized with real-analysis bounds.

## Summary

Round 9 is close. The math is mostly right, but the gate evidence is not yet internally consistent: a missing UPDATE trigger, unconstrained cross-table references, a likely wrong arXiv ID and a questionable convention attribution, contradictory radius numbers, overclaimed zero indexing and consecutiveness, and a 0% format-rejection figure that conflicts with the quarantine data. Fix these in a single Round 10 and I expect to be able to pass Phase 0 on that submission.