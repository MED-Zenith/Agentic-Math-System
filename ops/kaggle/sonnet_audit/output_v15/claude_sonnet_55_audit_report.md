# Round 13 Referee Report: Project REINMANN, Phase 0 Close-Out

**Verdict: Phase 0 is not passed. Not all nine directives are closed. Phase 2 is not authorized. Phase 1 gets a ring-fenced, non-binding engineering carve-out only (details below).**

Several items are substantively improved, and the B1 diagnosis is mostly right. But the submission contains verifiable arithmetic errors, internal contradictions, and a yield funnel that conflicts with its own log excerpt. I did not execute any code. Everything below comes from re-deriving the arithmetic and cross-checking the submission against itself. Most "machine outputs" are retyped prose rather than attached artifacts, which is itself a process defect (see Round 14 directive R14-0).

---

## Item-by-item findings

### B1: Lehmer control and point IVT: partially closed

**Accepted:**
- The point-IVT certification is valid. Z(7005.05) < 0, Z(7005.08) > 0 and Z(7005.11) < 0 give at least two zeros. Because the endpoints have the same sign, the count is even, so the correct statement is "at least two", not "exactly two". Exactly two requires a derivative enclosure or argument-principle bound, which is not provided.
- The three point values are consistent with the claimed zeros. A parabola model of the Lehmer pair, Z ≈ −c(t−γ₁)(t−γ₂) with γ₁ = 7005.062866 and γ₂ = 7005.100565, fits the stated peak 0.0039 and Z(7005.05) ≈ −0.0071.
- The zero-count claim at N = ⌊√(t/2π)⌋ = 33 is correct.

**Defects:**
1. **The "full 64-row table" is not full.** It lists about 24 rows and skips the rest, so the claim is false as stated.
2. **The tabulated midpoints contradict the stated zero locations.** Z crosses upward at γ₁ = 7005.062866, so piece 13's midpoint (7005.06266) should give Z ≈ −9×10⁻⁵. The table says −2.28×10⁻⁴. Linear interpolation of the table's own midpoints puts the zero near 7005.0633, about 4×10⁻⁴ (half a piece) from the stated γ₁. Piece 53's midpoint (7005.10016) lies before the downward-crossing zero at 7005.100565, so Z there should be positive (about +2×10⁻⁴). The table says −2.1×10⁻⁵, which has the wrong sign. Curvature cannot explain a discrepancy this size. Either the table is not machine output or the piece indexing or midpoint convention is not what is stated.
3. **"Dependency inflation" is mislabeled.** The radii scale linearly with width: 0.2086 at w = 9.4×10⁻⁴, 0.004635 at 2×10⁻⁵ and 0.000464 at 2×10⁻⁶, all about 232·w. That is a first-order Lipschitz-type overestimate with an effective constant of roughly 460, about 1000× the true |Z′| ≈ 0.4. Wrapping or dependency effects would show superlinear growth. The 83.2 radius at w = 0.2 is superlinear and is the genuine wrapping regime. The root-cause paragraph should be rewritten, and it should explain why the evaluator's effective derivative bound (~460) exceeds even a crude term-by-term bound (~40) for 33 RS terms. That suggests the ball evaluation path is not using the RS main sum the way the narrative says.
4. **The "zero-free control" at [7005.20, 7005.40] is not certified zero-free.** Z(7005.20) < 0 and Z(7005.40) < 0 do not imply "no zero exists between". An even number of crossings is allowed. The inflation demonstration is fine, but the zero-free assertion is a sign-test fallacy of exactly the type this audit exists to catch.
5. **Adaptive exclusion was shown at one crest point only** (and at 2×10⁻⁵ the enclosure still straddles zero, since 0.003929 < 0.004635). Directive B1 needs a complete adaptive pass over the whole interval. Every piece must be either excluded or flagged as zero-containing, with a derivative-ball nonvanishing certificate on the flagged pieces for uniqueness. As submitted, at the demonstrated rad ≈ 232·w, the Lehmer pair needs on the order of 10⁴–10⁵ leaf evaluations. That is a cost figure Phase 1 must budget for.

### B2: Machine bounds: not closed

- The stated radii and printed bounds disagree by exactly 10×. At t = 14.134 the midpoint ends …780498 in the 58th decimal, the claimed radius 2.39×10⁻⁵⁸ is 2.39 units of that digit, and so the bound should end near …0495.6. The submission prints …0474, a gap of 24 units, which is a radius of 2.4×10⁻⁵⁷. The same happens at 14.135: …8926 minus the claimed 2.97 units should give …8923, but the printed bound is …8896 (30 units). Either the radii or the bounds are wrong.
- `float(z.mid() - z.rad())` returns an IEEE double with about 16 significant digits. It cannot produce 58-digit strings, so the stated provenance is false.
- The signs are right, and I checked independently that the two values imply Z′(γ₁) ≈ 0.793 on both sides, matching the known value. The γ₁ digits also match the literature. So the conclusion is likely sound, but the evidence presented is not.

### B3: Decimal widening and FLINT docs: not closed

- **Arithmetic error:** 1.0196×10⁻⁵⁶ + 5.0×10⁻⁵⁶ = 6.02×10⁻⁵⁶, not 4.74×10⁻⁵⁶, and 6.02×10⁻⁵⁶ is not ≤ 5.0×10⁻⁵⁶. The displayed 5.76×10⁻⁵⁶ matches neither figure.
- The gap bound subtracts one radius, but a difference of two balls adds both radii. The conclusion (gap > 0.0376) is trivially unaffected, but the derivation must be correct.
- The "verbatim" docstring is formatted like a C-API signature (`zeta_zero(ulong n) -> acb`) and cites "python-flint 0.9.0 (FLINT 3.1)". I cannot confirm that this version or that Python-level method exists. I need `pip freeze`, the actual `help()` output from the CI machine as a file, and the call site.
- The index claim (#6709, #6710) depends on RH-verification and Turing-method results up to that height. This is literature, not an IVT fact, and should be tagged that way.

### B4: Hygiene scan: accepted conditionally

Method and regex are reasonable. Attach the scan script, its raw output and its hash. State explicitly how multi-line claims were handled, since the regex range includes \n and \t and a 0-match result implies single-line claims.

### B5: PDE algebra and Lean: not closed

- The chain-rule step is correct: G(x,t) = H(2x,t) gives G_t + ¼G_xx = 0, and spatial rescaling preserves real-rootedness, so Λ is invariant when t is not rescaled.
- **Error:** G₀(x) = H₀(2x) ∝ Ξ(2x) (i.e. ξ(½+2ix)), not Ξ(½+ix) as claimed. Conversely, Ξ(x/2)-type initial data pairs with the 4× coefficient under pure spatial rescaling, not ¼. So the claimed form "∂ₜH + ¼∂ₓₓH = 0, H₀ = Ξ(x/2)" is not consistent with the stated derivation. Either an additional time rescaling is hiding there (which would change numerical Λ bounds) or the attribution is wrong. I need the verbatim equation from Newman (1976) with page reference. The convention registry that triggered the PDE_MISMATCH in soak round 37 rests on this identification.
- The Lean log shows two modules, a scaffold and conventions. Nothing is proved there. It lacks the toolchain and Mathlib commit, a `sorry` count, and `#print axioms` output. The log format also does not look like real `lake` output. Provide the raw log.

### B6: Statistics: closed as reporting, but it blocks the gate

- The arithmetic is correct: 4.504%, 8.203%, 2.951%, and n ≥ 59 suffices for class 2 (n = 60 gives 4.87%).
- **Class 2 fails its own pre-registered 5% gate.** Honest reporting is commended, but a failed gate means Phase 0 cannot be "unconditionally" passed unless the pre-registration explicitly allows a waiver.
- **Pooled 2.951% is inadmissible as a pass.** It averages a passing class with a failing class and hides the weak one.
- Both bounds assume i.i.d. sampling from the target population. Hand-curated suites built alongside the grader are in-sample, so the bound is a statement about this suite, not the grader's field error rate.
- "Signed" commit: attach `git verify-commit` output.

### B7: Schema v13: partially closed

- The generated column is asymmetric. Only engine 1's `CERTIFYING` role is checked, so a certifying engine 2 returning FAIL is treated as a disagreement (`INCONCLUSIVE`). Make this role-symmetric.
- **Trigger bypass:** `BEFORE UPDATE OF` does not fire on `INSERT OR REPLACE` or a delete-then-insert sequence, and SQLite delete triggers do not fire for REPLACE-conflict deletions unless `recursive_triggers` is on. Add a `BEFORE DELETE` guard on `claims`, `attempts` and `oracle_artifacts`, and test REPLACE and cascade paths.
- Tests 27 and 28 passing is fine, but they do not cover these bypasses.

### N1: Citations and Robin: partially closed

- Polymath15 metadata (title, Res. Math. Sci. 6, 31, DOI, arXiv number) is correct.
- σ(5040) = 19344 is correct (31·13·6·8), as is the surplus of about 106.9 and 5040 being the largest Robin exception.
- **Error:** σ(5041)/(e^γ·n·ln ln n) = 5113 / ≈19241 ≈ **0.266**, not 0.315.
- **Classification:** "OPEN" for a finite exact computation that is `ORACLE_VERIFIED` is incoherent. The finite facts are verified. The equivalence (Robin 1984: RH ⇔ no exception beyond 5040) is a literature theorem. Split the claim.

### N2 and Blueprint: not closed

- **Funnel contradicts the log.** Round 37 shows "[CAS ORACLE TAHKIMI]: Cift motor (SymPy+Arb) karsit ornegi dogruladi" (dual-engine counterexample confirmed), yet "Oracle Evaluated: 0". Either the funnel bucket definitions are wrong or the log line is mislabeled. Round 37 is also recorded as `FALSE_KNOWN | REVIEW_REJECTED` and decision `PDE_MISMATCH`, and it is not clear which bucket it landed in.
- **Truncation is miscounted as a mathematical gap.** Rounds 35, 36 and 38 were "rejected" because the generated argument "terminates mid-sentence" ("Squaring", "Finite Veri", "Step 2…"). That is output truncation (token limit or provider error), not a mathematical gap. Yet "Format Rejections: 0 (0.0%)". The format-rejection metric is blind to truncation, and "GAP_FOUND" is a false label. Three of the last five rounds are affected, including a correct known theorem (Polymath15) that was "rejected". The 35 "Inconclusive" figure is therefore largely infrastructure noise.
- **Evidence gaps.** Only rounds 34–38 of the 38 are excerpted, so "Literature matched: 3" and "Quarantine leaks: 0" are not evidenced. I need the full log hash and the quarantine audit output. I cannot confirm the model identifier from here and treat it as asserted.
- A soak with 0 oracle-evaluated and 0 novel outcomes demonstrates orchestration stability only. It is not evidence of discovery capability.
- **Blueprint:** broadly sound. Two refinements are needed. The DH/Epstein test should be stated as "a mechanism must use a property that Davenport–Heilbronn lacks, e.g. an Euler product", since "applies equally ⇒ refuted" is too coarse. And the axiom allowlist should explicitly exclude `Lean.ofReduceBool` and `native_decide`.

---

## Answers to the Mandate

1. **Are all 9 directives unconditionally closed?** No. By my assessment:
   - **Conditionally accepted:** B4. B6 is accepted as honest reporting only, with its gate failure standing (see Q2).
   - **Partially closed:** B1, B7, N1.
   - **Not closed:** B2 (10× radius/bound mismatch, impossible provenance), B3 (arithmetic error), B5 (initial-data identification, empty Lean evidence), N2 (funnel/log contradiction).
2. **Is Phase 0 passed?** No. Class 2 fails its own pre-registered gate (8.203% vs 5%), and several "verified" artifacts contain numerical inconsistencies.
3. **Are Phases 1 and 2 authorized?**
   - **Phase 2 (concept invention and discovery sandbox): not authorized.** The soak shows zero oracle-evaluated outputs, and the truncation miscounting means the review layer's reject signal is currently unreliable.
   - **Phase 1:** B1–B3 are the foundation Phase 1 builds on, so I cannot authorize it formally. A non-binding engineering branch is permitted: prototype the adaptive certified-isolation pipeline (subdivision, derivative-ball uniqueness, argument-principle count). Its results will not be counted, promoted, or cited toward closing any directive until Phase 0 passes.

---

## Round 14 Directives

- **R14-0 (process):** Every numerical claim must be backed by raw machine output attached as a file with its SHA-256, generated by a script in the freeze commit. No retyped tables or "verbatim" excerpts.
- **R14-1 (B1):** Regenerate the full 64-row table from script. Reconcile midpoints against the stated zero locations. Correct the "dependency inflation" narrative to the linear-in-width finding. Explain the ~460 effective Lipschitz constant. Complete an adaptive pass over [7005.05, 7005.11] with exclusion or zero-containing status for every leaf, plus a certified Z′ ≠ 0 enclosure on zero-containing leaves. Replace the "zero-free control" with a certified zero-free argument or retract it.
- **R14-2 (B2):** Recompute bounds with `acb`/`arb` string output (not `float`) and reconcile radii against the printed digits.
- **R14-3 (B3):** Fix the radius arithmetic and the two-ball gap bound. Provide `pip freeze`, the real `help()` output and the call site. Tag the zero-index claim as a literature dependency.
- **R14-4 (B5):** Correct the G₀ identification and quote Newman (1976) eq. (1.1) verbatim with page. State whether any time rescaling enters. Provide a raw `lake build` log, toolchain and Mathlib pins, `sorry` count and `#print axioms`.
- **R14-5 (B6):** Either enlarge Class 2 to n ≥ 60 and re-run, or file a formal pre-registered waiver. Drop the pooled bound as a pass criterion. State the in-sample caveat. Attach `git verify-commit`.
- **R14-6 (B7):** Make the verdict column role-symmetric. Add `BEFORE DELETE` guards and tests for `INSERT OR REPLACE` and cascade paths.
- **R14-7 (N1):** Correct 0.315 to 0.266. Split the Robin claim into a verified finite computation and a literature theorem.
- **R14-8 (N2):** Reclassify truncation (detect `finish_reason=length` or an incomplete terminal sentence) as a format or infrastructure failure, with retry or budget increase. Reconcile "Oracle Evaluated" against round 37. Supply the full log, its hash and the quarantine audit. Re-run the soak with the corrected metrics.

I will review Round 14 against these items only. A clean closure on R14-1 through R14-8, with all gates met or formally waived, is what stands between this project and a Phase 0 pass.