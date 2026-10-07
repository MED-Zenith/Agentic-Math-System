# Round 12 Referee Report: Project REINMANN, Phase 0 Close-Out

## 1. Verdicts

| Question | Answer |
|---|---|
| 1. Are all 8 Round 11 items fully and unconditionally closed? | **No.** E3, E4, E5, E6 and E7 are closed in substance but carry defects that must be corrected. E1 has internal numerical inconsistencies. E2 has a counter-control that is invalid as a demonstration. E8 is mostly closed with a metadata error. |
| 2. Is Phase 0 officially and unconditionally PASSED? | **No.** Phase 0 is not passed. The remaining defects are narrow and fixable in one round. |
| 3. Are Phase 1 and Phase 2 authorized? | **Phase 1: not authorized.** It depends on the interval-exclusion protocol, whose counter-control (E2) is currently unsound as evidence. **Phase 2: conditionally authorized**, limited to toolchain pinning and a sandbox build of the rescaling lemma. Nothing may be written to the catalog as `FORMALLY_VERIFIED`, and nothing may be promoted, until Phase 0 closes. |

**Scope of this audit.** I cannot execute code or check SHA-256 hashes against artifacts. Everything below comes from recomputing the arithmetic and checking logical, mathematical and schema consistency. Several outputs appear as pasted text with no CI link or artifact file, and I treat those as unverified.

## 2. What I verified as correct

- The exact rationals are right: 7067/500, 2827/200, 353/25, 1413/100, 140101/20 and 700511/100 all equal the stated decimals.
- The sign pattern of Z is consistent. Z is negative before γ₁ and positive after it. At the Lehmer pair, both endpoints are negative with a positive middle, as expected for zeros #6709 and #6710 (odd index, then even).
- γ₁ matches the known value to the digits shown.
- The Lehmer-gap subtraction is correct. I recomputed z₂ − z₁ digit by digit and it matches the printed 0.03769849772614018837664839067548763…
- 2⁻¹⁸⁷ ≈ 5.098e-57 and 2⁻¹⁸⁶ ≈ 1.0196e-56 are right. 2⁻¹⁸⁷ is also the expected absolute ulp at height ≈ 2¹³ with 200-bit precision.
- The PDE derivation is correct. For G(x,t) = H(2x,t) with H_t = −H_zz, we get G_t = −¼ G_xx. For H(x/2,t) we get −4. Time is untransformed, so Λ is invariant and 0.88 is correctly retracted.
- σ(5040) = 19344 and σ(5041) = 5113 are correct. The Robin surplus of +106.94 recomputes correctly (e^γ·5040·ln ln 5040 ≈ 19237.06).
- The 100-item bounds recompute correctly: 2.951% one-sided and 3.622% on the two-sided upper limit.
- There are 21 triggers listed, as claimed. The generated-column design and the multi-path (insert and update) triggers are sound in structure. The citation bibliographic data for Robin, Rodgers–Tao, GORZ, Newman, Montgomery and Hardy matches what I know.

## 3. Findings

### Blocking

**B1. E2 Lehmer counter-control: wrong causal explanation, and the "proof of soundness" claim is invalid.**
- The submission reports "64/64 pieces not excluded" and attributes this to the zeros lying inside the interval. That cannot be the explanation, because the zeros occupy at most a couple of the 64 pieces.
- Z is about −0.0071 at 7005.05 and positive between the zeros. Pieces away from the zeros should be excludable by any reasonably tight enclosure.
- A far likelier cause is Arb dependency inflation. At t ≈ 7005 the Riemann–Siegel sum has about 33 terms, and each piece has width ≈ 9.4e-4. The enclosure radius can easily exceed the |Z| ≈ 0.005–0.007 you are trying to separate from zero.
- If so, the test measures enclosure width, not zero presence. A sound but over-wide method would give 64/64 on a zero-free interval at that height too. The control therefore does not discriminate.
- The comparison with E2's negative control is also not like-for-like. That one is at t ≈ 14, with a single-term sum and pieces 6× narrower.
- "Rigorous Proof of Soundness" is also the wrong phrase. Soundness follows from the ball-inclusion property, not from one example. What the control can show is non-vacuity: the method refuses when zeros are present.
- The report also elides 62 of 64 piece results with "…".

**B2. E1 certificate: printed bounds contradict printed radii.**
- For Z(14.134), the midpoint ends in …178050 with radius 2.39e-58, but the stated upper bound ends …047. That is a difference of ≈3e-57, about 12× the stated radius.
- The same holds for Z(14.135): lower bound …890 against midpoint …893, with radius 2.97e-58.
- The bounds are either mis-printed or the radii are mis-reported. For a certificate this must be machine-derived, not hand-formatted.
- Separately, the zero-existence argument needs only the endpoint sign checks. The bisection "zero enclosure" with ±4.48e-58 is a different claim, and its certification route is not stated.

**B3. E7 radius explanation does not reproduce its own parameters.**
- The stated formula is rad_disp = rad_bin + ½·10^−(d−1) with d = 60. That adds only 5e-60. It cannot turn 1.02e-56 into 5.76e-56.
- The displayed numbers are consistent with widening by up to half a unit in the last printed decimal. The printed midpoint has 55 decimals, so that widening is ≤ 5e-56, and 5.76e-56 − 1.02e-56 = 4.74e-56 fits. The widening depends on the number of digits actually printed, not on the requested d.
- The "root-tracking threshold" claim, that a gap of 0.0376 satisfies "the Polymath15 root-tracking threshold", names no such threshold. Remove it or cite it.
- The FLINT "documentation quote" for `acb_dirichlet_zeta_zero` reads as a paraphrase. Krawczyk contraction and the Euler–Maclaurin initial approximation for small n do not match the documentation as I know it. Supply the verbatim text from the pinned FLINT tag, plus the output of `dir(acb)` or `help(acb.zeta_zero)` and `flint.__version__` from the CI run. I could not confirm that python-flint 0.9.0 exposes this method.

**B4. E6 control-character regex has a blind spot on exactly the likely corruption.**
- The regex `[\x00-\x08\x0b-\x1f\x7f]` omits `\x09` (tab) and `\x0a` (newline).
- Unescaped LaTeX in Python strings corrupts as `\theta` → TAB+"heta", `\nu` → LF+"u", and `\nabla` → LF+"abla". Those are the most common failures, and they are not scanned for.
- The text_hash recomputation does not detect corruption either. A corrupted statement still matches a hash computed after corruption.
- Required: scan for `\t`, `\n`, `\r`, and also C1 controls (`\x80–\x9f`), zero-width and bidi characters (U+200B–U+200F, U+202A–U+202E, U+2060, U+FEFF). Add a pattern check for orphaned LaTeX remnants such as `\heta` and `\abla` and for expected LaTeX commands that are missing.

**B5. E3 convention table contains an error and an attribution contradiction.**
- The table states G₀(x) = H₀(2x) ∝ Ξ(½ + ix/2). Since H₀(z) ∝ ξ(½ + iz/2), we get H₀(2x) ∝ ξ(½ + ix). The "ix/2" form is H₀(x).
- Section 1 cites Newman 1976 eq. 1 as the unit heat equation, but the table attributes the quarter-PDE convention to Newman and de Bruijn. Either the source is mis-attributed or the table is wrong. Cite the specific equation and normalization for each row.
- The Lean statement is plausible and correctly stated, but no compile evidence is given. Provide the toolchain, the Mathlib commit, and the `lake build` log. A statement with a `sorry` or an uncompiled statement must be recorded as `IN_PROGRESS`, not `VERIFIED`.
- `test_time_unchanged_so_lambda_invariant` cannot "confirm" Λ-invariance. That follows from the chain-rule argument. Reword the test description.

**B6. E5 calibration: arithmetic slip, pooling that hides a failure, and population-validity caveats.**
- The one-sided bound for 0/65 is 1 − 0.05^(1/65) = **4.504%**, not 4.498%. The conclusion is unchanged, but the figure is wrong.
- Class 2 alone (0/35) has a one-sided 95% bound of **≈ 8.20%**, which fails the pre-declared ≤5% gate. The pooled 2.95% bound averages a deterministic class and a non-deterministic class. Report the two bounds separately and do not quote the pooled figure as the Skeptic's performance.
- Class 1 has "zero LLM involvement". It therefore calibrates the oracle, not the Skeptic. The Skeptic's false-accept rate is the quantity that matters, and it is only measured in Class 2. Say what Class 2's "deductive / literature citation match gate" actually is, and whether an LLM is in the loop.
- Hand-built mutants are not a random sample. A Clopper–Pearson bound over them describes the suite, not a population rate.
- The freeze commit `de52131…` is identical to the repository anchor for the whole submission, which includes Schema v12 and the soak run. The freeze timestamp (14:30Z) precedes the soak (19:21Z). Either the tree was dirty at the soak or the freeze did not precede the defenses. Show the signed tag (`git tag -v`) and the diff between the freeze commit and the soak commit.

**B7. E4 schema design issues.**
- **Role asymmetry in the verdict rule.** `artifact_verdict = INCONCLUSIVE` whenever the engines differ. If the CERTIFYING engine returns FAIL (a rigorous counterexample) and the NUMERICAL_CROSSCHECK engine returns PASS or INCONCLUSIVE, `REFUTED` is unreachable. For `INTERVAL_CERTIFIED` scope the certifying engine's FAIL should dominate, with the disagreement flagged for review. A rigorous refutation should not be blockable by a heuristic engine.
- **Two-engine requirement on single-engine artifacts.** The E2 artifacts, namely the interval-exclusion subdivision and the Lehmer counter-control, appear to be single-engine, since mpmath cannot certify exclusion. Explain how they satisfy the schema's two-engine, distinct-family rule. Both a fabricated second engine and an unrecorded artifact would be problems.
- **Guard gap.** `trg_prevent_claims_statement_update` blocks edits only when attempts exist. A claim with artifacts but no attempts can still have its statement and `text_hash` changed.
- **Dead scope value.** `FLOAT_HEURISTIC` can no longer be attached to any status that can carry it.
- **No external anchor.** `FORMALLY_VERIFIED` rests on `lean_proofs.status = 'VERIFIED'`, which is a self-declared flag with nothing binding it to a build log. That is acceptable for Phase 0 but must be fixed before Phase 2 promotions.
- **Cooperative guarantees.** `PRAGMA foreign_keys` is per-connection, and triggers can be dropped. State plainly that the catalog protects against pipeline bugs, not an adversarial writer.
- The test suite is listed by name and result only. Add a test for the artifacts-without-attempts mutation gap, and for the role-asymmetry rule once it is fixed.

### Non-blocking

**N1. E8 citation metadata errors.**
- `POLYMATH15_2019` lists the author as "D.H.J. Polymath (D. Brizolis et al.)". D.H.J. Polymath is a collective name, and "Brizolis" is not an author as far as I know.
- The stored title ("The de Bruijn–Newman constant Λ is at most 0.22") is not the paper's title. The paper is "Effective approximation of heat flow evolution of the Riemann ξ function, and a new upper bound for the de Bruijn–Newman constant". Please also re-check the article number (6:32).
- The resolver captures are HTTP 200 only, and only one carries a hash. This is the real gap: the resolver evidently does not compare fetched metadata against stored fields, or it would have caught the title mismatch. Add a field-by-field comparison.
- `CLAIM_ROBIN_CRITERION_FINITE_5040_5041` is a computed arithmetic fact, not a literature theorem. Classify it via an `EXACT_ARITHMETIC` attempt, not as `KNOWN_THEOREM`. The phrase "largest known exception" is sociological, so rephrase it as a computable statement. 5041 is also not a "near-miss": it satisfies Robin's inequality by a wide margin.

**N2. E9 soak.**
- E9 is not in the 8-item checklist. The header says 30 minutes but the target was 25.
- The funnel accounts for 17 of 19 rounds (2 literature + 15 inconclusive). Two rounds are unaccounted for.
- "nemotron-550b" needs an exact model identifier, since I cannot verify that such a model exists.
- Provide the run log and not only the summary.

## 4. Round 13 checklist

1. **Lehmer control (B1).**
   - Report the full 64-row table, with the radius of each ball.
   - Re-run with adaptive subdivision (up to 2¹⁴ or more pieces) and show that the unexcluded set shrinks to pieces containing or adjacent to the two zeros.
   - Add a certified IVT check: Z(7005.08) > 0, together with the negative endpoints, gives at least two certified zeros inside.
   - State what the 64/64 result at the original resolution actually measures.
   - Include the same-height zero-free control and the dependency-inflation analysis.
2. **E1 (B2).** Regenerate the certificate with bounds computed from `mid ± rad` programmatically. Provide the CI run URL and the artifact files whose hashes are quoted. State how the bisection enclosure was certified.
3. **E7 (B3).** Correct the widening formula using `arb.mid_rad_10exp()` or exact `fmpq` values. Remove the root-tracking-threshold claim. Provide the verbatim FLINT documentation and the python-flint `help()`/version output.
4. **E6 (B4).** Re-scan including tab, newline, CR, C1 controls, zero-width characters and orphaned-LaTeX patterns. Report counts per pattern.
5. **E3 (B5).** Fix the G₀ formula and the Newman attribution. Provide a Lean build log. Reword the invariance test.
6. **E5 (B6).** Correct 4.498% to 4.504%. Report Class 1 and Class 2 bounds separately, state that Class 2 fails the 5% gate or enlarge and re-run it, and describe the Class 2 grader. Provide the signed freeze tag and the freeze-to-soak commit diff.
7. **E4 (B7).** Implement the role-aware verdict rule, close the artifacts-without-attempts mutation gap, explain the single-engine artifact recording, and add the corresponding tests.
8. **E8 (N1).** Fix the Polymath15 citation metadata, add resolver metadata comparison, and reclassify the finite Robin claim.
9. **E9 (N2).** Reconcile the funnel (19 vs 17), provide the model identifier and the run log, and fix the 25/30-minute discrepancy.

If these nine items are closed with machine-generated, linked artifacts, I expect to pass Phase 0 and authorize Phase 1 in the next round. The core mathematics (the IVT sign change, the PDE rescaling, and the Robin arithmetic) is sound. The defects are in evidence quality, one invalid control, and bookkeeping.