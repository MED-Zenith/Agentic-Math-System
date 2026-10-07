# Round 10 Referee Report: Phase 0.2 Close-Out

## Verdict

**Phase 0 is not passed.** Round 10 closes several Round 9 items, but four things block it:

- A numerical artifact contradicts known values.
- The negative-control spec is internally inconsistent.
- The catalog still has unguarded paths.
- Several "verified" provenance claims are narrative, not evidence.

The number I can check independently is wrong, and that makes me unwilling to accept the other unsupported numbers on trust. Round 11 should be narrow.

---

## 1. Item-by-item disposition

| Item | Status | Basis |
|---|---|---|
| R9-D1 (attempts UPDATE trigger) | **Partial** | Trigger is `UPDATE OF attempt_status` only. See D-1 below. |
| R9-D2 (claims-side trigger) | **Satisfied for stated path** | Works for `claim_status` updates. It does not cover the other paths listed below. |
| R9-D3 (composite FK) | **Partial** | The FK binds claim and scope, but nothing constrains what the artifact says. See D-2. |
| R9-D4 (junction table) | Satisfied | Normalized. A "KNOWN_* needs ≥1 citation" rule is still missing (D-5). |
| R9-D5 (engine independence) | **Not satisfied** | See D-3. |
| R9-D6 (error prefix) | Satisfied | Message text is misleading (D-4). |
| R9-C1 (Newman attribution) | **Provisional** | The unit-PDE attribution is correct. The "quarter" rescaling is unverified (C-1). |
| R9-C2 (GORZ ID, resolver logs) | **Partial** | I agree 1902.07321 is the GORZ preprint. The "logs" are paraphrases and several bibliographic claims are wrong (C-2 to C-4). |
| R9-C3 (Λ scoping) | **Not satisfied** | The 0.88 figure depends on C-1. |
| R9-A1 (radius reconciliation) | **Partial** | The sum is arithmetically right, but the explanation is not credible (A-2). |
| R9-A2 (IVT endpoints) | **Not satisfied** | Reported values are wrong (A-1). |
| R9-A3 (unindexed relabel) | **Satisfied** | The wording is now correct and honest. |
| R9-A4 (negative control) | **Not satisfied** | Spec is inconsistent and the code is defective (A-3, A-4). |
| R9-S1 (soak accounting) | **Mostly satisfied, with caveats** | See S-1 and S-2. |
| Calibration provenance | **Partial** | The statistics are correct. The negative-set construction is not adequately supported (B-1 to B-3). |

---

## 2. Blocking findings

### A. Arithmetic and certificates

**A-1. The Hardy Z values at 14.134 and 14.135 are inconsistent with known data.**

- The first zero is γ₁ = 14.134725142…, and |Z′(γ₁)| = |ζ′(½+iγ₁)| ≈ 0.793.
- Expected: Z(14.134) ≈ −0.793 × 0.000725 ≈ **−5.8×10⁻⁴**, and Z(14.135) ≈ +0.793 × 0.000275 ≈ **+2.2×10⁻⁴**.
- Submitted: **−8.544×10⁻⁴** and **+6.241×10⁻⁴**.
- Linear interpolation of the submitted values implies a slope of ≈1.48 and a root at ≈14.13458. Over a 10⁻³ interval, curvature cannot account for a discrepancy of that size.
- The signs, and therefore the existence conclusion, are right. But these numbers cannot have come from the posted code at 200 bits.
- This is a provenance-integrity problem, not a cosmetic one. Either the numbers were not computed by the stated procedure, or the procedure is not the one posted.
- **Required:** the raw program output, the exact script, and the git hash. Regenerate the artifact and re-hash it.

**A-2. The "anomalous 1.01958×10⁻⁵⁶" explanation is not acceptable.**

- Ball subtraction gives rad(a−b) ≤ rad(a) + rad(b) (upper-bound semantics). A computed radius of ~1.0×10⁻⁵⁶, below the sum 5.76×10⁻⁵⁶, is not a plausible "intermediate ulp representation." It would indicate that one radius was lost or that different working precisions were mixed.
- "Completely purged" is not a root-cause analysis.
- Also unexplained: how enclosures of radius ~10⁻⁵⁶ were produced for each zero. State the method (e.g., Newton/Krawczyk with a derivative bound, or an IVT bisection to 10⁻⁵⁶ with signs certified at the endpoints).
- **Required:** a root-cause note, the precision at which each radius was computed, and the regenerated artifact. The two enclosures must have certified sign changes or certified uniqueness. Rad and midpoint alone do not prove existence.

**A-3. The negative-control sweep spec is incoherent.**

- The grid is t_k = 14.0 + 0.01k for k ∈ {0..10} \ {13, 14}. Neither 13 nor 14 is in {0..10}, so the exclusion removes nothing. That leaves **11 points, not "all 9"**.
- The grid spans 14.00–14.10, so it never comes near [14.134, 14.135]. The stated rationale ("excluding interval [14.134, 14.135]") is vacuous.
- Showing |Z| > rad at points 0.03 or more away from a zero is not a meaningful negative control. It only shows that a ball excludes 0 where Z is visibly nonzero.
- **Required:** a coherent control. For example, certify that Z has no zero on specific small intervals, using a derivative lower bound. Or run a sign-consistency check that is known to fail on an interval containing a zero (the interval method must return "contains 0" there).

**A-4. The posted code snippet appears defective, and it contradicts the "exact rational endpoint" claim.**

- In python-flint, `acb.real` and `acb.imag` are properties. The snippet calls `.imag()` and `.real()`, which would raise `TypeError`.
- The signature `hardy_z(t_val)` with `flint.arb(t_val)` would convert a Python float, giving a binary approximation of 14.134. This contradicts "exact `fmpq` endpoints." The claim holds only if `t_val` is an `fmpq`, and the snippet does not show that.
- `flint.acb("0.25", t_arb/2)` relies on string coercion. Use `arb("0.25")`.
- **Required:** run the code in CI and attach the log. Construct endpoints as `fmpq(7067,500)` and `fmpq(2827,200)`. State the python-flint version.

### B. Calibration

**B-1. The negative-set composition cannot be what is claimed.**

- 100 negatives were "verified as mathematically false by symbolic and interval oracles."
- Fifteen are "overreach claims (unproven generalizations)." These are unproven, not false. An oracle cannot certify them false.
- Twenty "structural/analytic fallacies" and 15 "PDE residuals" are also not generally oracle-decidable by SymPy or interval arithmetic.
- **Required:** a per-class description of the falsity witness. Reclassify any item whose falsity is not certified as an *unknown/unproven* class and report it separately from "false".

**B-2. Model independence.**

- Nemotron-70B generated the negatives. Please state whether Nemotron is also part of the pipeline under test. If it is, independence is compromised.

**B-3. Missing git anchor and unverifiable "zero contamination".**

- A SHA-256 of the file is given, but no commit SHA.
- "Strictly confirmed: zero contamination" is an assertion. Provide a process log (commit-ordering of the suite versus validator and prompt commits).

Math check: the Clopper-Pearson numbers (2.951%, 3.622%, 94.18%) are correct. The line "2.951% ≤ 3.0% ≤ 5.0%" is a meaningless chain; state the bound and the gate separately.

### C. Conventions and citations

**C-1. The Λ_q ≤ 0.88 and "t_q = 4 t_u" rescaling needs an explicit derivation.**

- Neither PDE is displayed in this submission.
- The Λ in de Bruijn, Newman, Csordas–Norfolk–Varga, Rodgers–Tao and Polymath15 is, as I understand it, the same constant, defined via e^{λu²}. Polymath's Λ ≤ 0.22 and Rodgers–Tao's Λ ≥ 0 are stated for that normalization.
- The known factor-of-2 or factor-of-4 differences I am aware of come from the **spatial** variable (x = 2z, since H₀(x) ∝ ξ(½+ix/2)). Under that change, ∂ₜH = −∂ₓₓH becomes ∂ₜG = −¼∂_zz G with **t unchanged**, so Λ is invariant.
- If that is what "quarter PDE" means here, then "Λ_q ≤ 0.88" would be a **wrong catalog entry**. A time rescaling that does change Λ's numeric value would need explicit statements, a direction check, and a source.
- The same issue applies to the Lean lemma `convention_rescaling_factor_4`. I cannot evaluate it without the statement.
- **Required:** display both PDEs verbatim, the explicit change of variables, and which variable is rescaled. Include a unit test that transports a known H_t between conventions. Until then, drop or quarantine Λ_q ≤ 0.88.

**C-2. Resolver "logs" are not logs.** They are summaries.

- Provide raw HTTP responses, with timestamp, request URL, and SHA-256 of each body, committed to the repo.
- The GORZ ID: I believe 1902.07321 is right, but the rhetorical aside about 1902.07310 being "a biomedical transport paper" is not evidence and should be removed. Only the raw resolver response counts.
- CrossRef does not typically return arXiv IDs. State where each arXiv ID came from.

**C-3. Factual bibliographic problems.**

- **Robin 1984:** J. Math. Pures Appl. 63 (1984), pp. **187–213**, not 187–198.
- **Montgomery 1973:** "CrossRef does not assign DOIs to this 1973 volume" appears to be false. AMS has registered chapter DOIs for PSPUM 24, and I recall `10.1090/pspum/024/9944` for this chapter. Query CrossRef and report the actual response.
- **Hardy 1914 Gallica URL:** the `/f1012.item` suffix uses the printed page number as the image index. These almost never coincide, so check it.
- **FLINT attribution:** FLINT was begun by Hart; Arb is Johansson's and was merged into FLINT 3.0. python-flint is not "written in C by Johansson."

**C-4. "5040 is the known last exception."** This is not a theorem. By Robin's theorem, no further exceptions is *equivalent to RH*. Rewrite: "5040 is the largest known exception; RH ⇔ no exception n > 5040." Numerics for the Robin check are otherwise correct (threshold 19237.06 and 19241.09, which I reproduced independently).

### D. Catalog integrity

**D-1. Triggers do not guard all paths.** Gaps still open:

- `UPDATE attempts SET claim_id = <KNOWN claim>` on an existing REFUTED attempt is not covered. The composite FK blocks it only if no artifact with the same hash and scope exists on the target claim.
- `UPDATE claims SET convention_id` has no trigger. It silently invalidates the convention-match invariant for existing artifacts and attempts.
- Claims `canonical_statement` / `text_hash` are mutable after attempts and artifacts exist.
- `oracle_artifacts` payload, verdict, and engine fields are updatable after attempts reference them. Make `oracle_artifacts` append-only (trigger on UPDATE and DELETE) or immutable except for named fields.
- `DELETE FROM claim_citations` can orphan a KNOWN_* claim.

**D-2. The artifact content is not constrained.**

- `engine_*_verdict` is free TEXT. An artifact where both engines agree on `FALSE` or `INCONCLUSIVE` can back an `ORACLE_VERIFIED` attempt. A `REFUTED` attempt can cite an artifact whose verdict says the claim is true.
- Add a verdict enum (e.g., `PASS` / `FAIL` / `INCONCLUSIVE`). Add a trigger or CHECK-equivalent rule that `ORACLE_VERIFIED`/`INTERVAL_CERTIFIED` requires artifact verdict `PASS`, and `REFUTED` requires `FAIL` plus a typed refutation kind.
- `refutation_kind` is a free string with a few blacklisted values. `'none'` and `' NONE'` pass. Use an enum.

**D-3. Engine independence is a label check.**

- `engine_1_name != engine_2_name` is satisfied by pairs that share a library (e.g., `FLINT_3.1_Arb_Ball` with `FLINT_EXACT_INT_SUM`).
- `mpmath.iv` is not MPFI. It is mpmath's own interval context and has limited special-function support, so it likely cannot check Hardy Z or ζ rigorously. State exactly which engine pairs verify which `verification_scope`.
- Add an `engine_family` column, require different families, and keep an allow-list per scope.

**D-4. The trigger messages say "without valid counterexample artifact," but the triggers block unconditionally.** There is no exception path, so the message is misleading. Fix the wording and document the workflow. A genuine counterexample to a mislabeled KNOWN claim requires first reclassifying the claim.

**D-5. Other missing guards.**

- KNOWN_THEOREM and KNOWN_CONDITIONAL claims need ≥1 `claim_citations` row.
- `LITERATURE_CONSISTENT` should require a citation.
- A statement with scope `EXACT_ARITHMETIC` etc. but no artifact (status `INCONCLUSIVE`, `REVIEW_REJECTED`, or `UNVERIFIED_SURVIVED_REVIEW`) is allowed. Either force scope `NONE` for non-oracle statuses or require an artifact.
- `FORMALLY_VERIFIED` requires only a non-empty `lean4_proof_hash`. There is no table, no FK, and no binding to claim, statement hash, or toolchain. Phase 2 needs a `lean_proofs` table.
- ORACLE_VERIFIED and INTERVAL_CERTIFIED overlap when scope is INTERVAL_CERTIFIED. Define precedence.

**D-6. Evidence gaps.**

- `PRAGMA foreign_keys = ON` is per-connection. Show it in the production connection factory, not only in test_01.
- Attach the pytest output (the 13 tests are listed but there is no run log), `PRAGMA integrity_check`, `PRAGMA foreign_key_list` for both quoted tables, and the migration history. The quoted `"claims"`/`"attempts"` names indicate rename-style migrations, so dangling references should be ruled out.
- Add tests for each gap above.

### S. Soak accounting

**S-1.** The reconciliation 29 + 6 = 35 is clear and the 13.36% figure (29/217) is arithmetically right. Open points:

- State whether 217 includes the 100 post-fix attempts, i.e., whether the historical base is 117.
- State whether quarantined rows are in the denominator.
- If the 6 schema rejections count as format failures, the lifetime rate is 35/217 = 16.1%. Categorize the 6.

**S-2.** The gate (≤10%) passes on the 100-attempt post-fix window. That is acceptable only as a regime-specific result. 0/100 gives a 95% upper bound of 2.95%. The engine was tuned on the failures that caused the earlier 13%, so say so explicitly. The "funnel monotonicity" sentence is not a defined metric; remove it or define it.

### H. Hygiene

- The submission contains control-character corruption (`pprox`, `	ext`, `	imes`: `\a` and `\t` consumed from LaTeX). Verify that no `\x07` or `\t` bytes entered the catalog `canonical_statement`, because they would change `text_hash`.

---

## 3. Answers to your four questions

1. **Are all blocking and non-blocking items satisfied?** No. See the table above. Blocking items still open: R9-D3 (artifact content unconstrained), R9-D5, R9-C3 and C-1, R9-A1 (root cause), R9-A2 (wrong values), R9-A4, and the provenance requirements in R9-C2.
2. **Zero FK violations, guarded paths, verified citations, unindexed zeros, honest soak accounting?**
   - Zero FK violations: plausible but under-evidenced.
   - Guarded paths: no.
   - Verified citations: no (raw logs missing; Robin pages wrong; Montgomery DOI claim doubtful).
   - Unindexed zero enclosures: **yes, the wording is now honest.**
   - Soak accounting: largely yes, with the S-1 and S-2 clarifications.
3. **Is Phase 0 officially PASSED?** **No.**
4. **Directives for Phases 1 and 2.**

**Phase 1 (zero isolation).** Design and sandbox work only. Do not write any zero-related claim to the catalog as certified until Round 11 clears A-1 to A-4.

Planned scope:

- Use FLINT's rigorous Hardy-Z zero isolation (the `acb_dirichlet` Hardy-Z zero functions) for enclosures.
- Establish N(T) via the argument principle, with Turing's method and explicit, cited bounds on S(T) (Backlund/Trudgian-type). Only then claim indexed or consecutive zeros.
- Treat Odlyzko tables as a cross-check, not a certificate.
- Predefine a rigorous negative control: an interval known to contain a zero must fail a "no zero" certificate.

**Phase 2 (Lean 4).** You may proceed in a sandbox for the Robin finite facts and the PDE-transfer lemma. Conditions:

- Pin the Lean and Mathlib versions.
- No `sorry`, no `native_decide`. `decide +kernel` is acceptable.
- Record `#print axioms` output.
- Post the statement of `convention_rescaling_factor_4` for review, because of C-1.
- Nothing may be promoted to `FORMALLY_VERIFIED` until the `lean_proofs` table (D-5) exists and binds the proof hash to claim, statement, and toolchain.
- `σ(5040)=19344` and `σ(5041)=5113` are fine as exact facts. Do not state "last exception" unconditionally.

---

## 4. Round 11 checklist (narrow and finite)

1. Raw output, script, and git hash for the IVT artifact. Correct Z values. Regenerated artifact hash. (A-1, A-4)
2. Root cause for the 1.01958e-56 radius discrepancy, and how each zero enclosure is certified. (A-2)
3. A coherent negative control, with CI log. (A-3)
4. Both PDEs displayed, the explicit change of variables, and a corrected or removed Λ_q entry. Post the statement of the Lean rescaling lemma. (C-1)
5. Raw resolver captures with body hashes. Fix Robin pages, the Montgomery DOI claim, and the Gallica URL. (C-2, C-3)
6. Schema changes:
   - verdict and refutation enums;
   - verdict-to-status linkage;
   - `engine_family`;
   - triggers on `claims.convention_id` and attempts' `claim_id`;
   - append-only `oracle_artifacts`;
   - KNOWN_* citation rule;
   - `lean_proofs` table;
   - tests for each, with pytest log, `integrity_check`, and the production connection factory showing `foreign_keys=ON`. (D-1 to D-6)
7. Calibration: per-class falsity witnesses, a Nemotron-independence statement, and a commit SHA. (B-1 to B-3)
8. Soak: clarify the 217 and 100 relationship and categorize the 6 schema rejections. (S-1, S-2)
9. Verify no control characters in the catalog text. (H)
10. Replace "known last exception" with the conditional statement. (C-4)

If these are delivered with raw evidence, I expect to clear Phase 0 in Round 11 without further structural changes.