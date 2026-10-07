# Round 14 Referee Report: Phase 0 Close-Out

**Scope:** I can only assess the text of this submission. I cannot access the repository, recompute the SHA-256 hashes, or rerun the scripts. Everything below is either an independent recomputation from numbers in the submission or a check of its internal consistency. I did not take the framing "unconditionally closed" as given.

## Short answers

1. **No.** Four directives are substantively fine, but R14-1 and R14-3 contain errors or inconsistencies, and R14-0, R14-6 and R14-8 lack the raw evidence they cite.
2. **No.** I would call Phase 0 **conditionally passed**. The conditions are listed at the end and are mostly clerical, but R14-1 has a real mathematical gap.
3. **Phase 1 may start only if scoped narrowly.** Phase 0 validated infrastructure and a few reproducible computations. It says nothing about RH, and the grader's calibration is in-sample.

## Directive-by-directive findings

| Directive | Status | Summary |
|---|---|---|
| R14-0 | Conditional | See below |
| R14-1 | **Not closed** | See below |
| R14-2 | Closed (minor note) | See below |
| R14-3 | **Reopened (clerical)** | See below |
| R14-4 | Closed with citation fixes | See below |
| R14-5 | Closed as arithmetic, over-read as a gate | See below |
| R14-6 | Conditional | See below |
| R14-7 | Closed, one label wrong | See below |
| R14-8 | Conditional | See below |

### R14-0: Manifest
- The git anchor is self-referential. `b6_calibration_matrix_enlarged.json` embeds `b10676c…` as its commit hash. A file cannot contain the hash of the commit that contains it, so the anchor must be the parent or code commit. Say which, and give the commit that actually contains `reports/round14/`.
- The manifest omits `generate_r14_evidence.py` and the soak log (`b1c4958e…` appears only inside the N2 JSON).
- There is no B4 entry. B3 is followed directly by B5, so please say whether B4 was closed earlier.

### R14-1: Lehmer control
- **The central gap remains.** All 64 pieces straddle zero, and the leaf enclosures (±2.27e-4, ±2.39e-4) straddle zero. Nothing in the machine output certifies a sign change, so the existence of two zeros in [7005.05, 7005.11] rests on literature and `acb.zeta_zero`. The `z_mid` column shows sign changes at rows 13→14 and 53→54, but those are midpoints of inflated balls, not certified point values. The fix is cheap: evaluate Z at a few exact dyadic points with tiny radius and report the signs.
- **The Z′ evidence is inconsistent.**
  - The prose says Z′ is certified to ±3.75e-9 and ±8.20e-10. The JSON says ±6.06e-53 and ±6.62e-53.
  - A radius of 1e-53 can only come from evaluating on the ~1e-56 zero ball, not on the 10⁻⁶ leaf. That certifies Z′≠0 near the zero, not on the leaf, so "uniqueness certified on each leaf" is not shown.
- **The Lipschitz explanation is wrong as stated.** It claims |ζ(s)| "grows into the hundreds off the critical line." The balls lie within 5e-4 of the line, where |ζ| equals |Z| and is O(1). A Cauchy estimate also would not behave that way. The constant ratio of about 454 (the same at half-width 4.7e-4 and 5e-7) points to a crude generic derivative bound inside Arb's ζ ball evaluation. One candidate is a bound of order √t·log t, which is about 740 at t=7005, but that is my conjecture and should be tested. The honest statement is "wrapping/derivative-bound looseness of ~10³ relative to the true |Z′|≈0.41, cause not yet identified."
- **Remedy:** point evaluations plus a rigorous bound on Z′ (mean-value form), or Arb's native Hardy-Z routine.
- **Accepted:** the retraction of the [7005.20, 7005.40] "zero-free control" is correct and sufficient.
- My consistency checks on the table pass. The zero locations match the `z_mid` signs and slopes, and the gap is about 0.0377.

### R14-2: Endpoints
- The secant slope (0.79313108) is consistent with the two endpoint values, and the sign claims follow. The 5th-digit difference from |ζ′(ρ₁)|=0.79316 is expected for a secant.
- The ball radius fields disagree: 6.63e-65 versus `z_rad` 3.59e-65, and 5.60e-64 versus 1.27e-64. Explain which evaluation produced which.

### R14-3: Decimal widening
- **The gap value is wrong.** mid₂−mid₁ from the submission's own enclosures is 7005.1005646726467216 − 7005.0628661749205814 = **0.03769849772614…**, not "0.0376984977477…". The error is in the 11th significant digit.
- **The radii disagree with B1.** B3 uses rad₁=1.02e-56 and rad₂≈5.0e-56. B1 gives ±3.59e-56 and ±2.17e-56. The sum should be 5.76e-56 or the B1 file is wrong.
- The conclusion "gap > 0.0376" survives, since the true gap is about 0.03770, but the record is defective.
- `pip list unavailable` means the environment is unrecorded, so "python-flint 0.9.0" is unsubstantiated. I cannot confirm that version exists, so please verify it.

### R14-4: PDE and Lean
- **The algebra is correct.** G(x,t)=H(2x,t) gives H_zz=¼G_xx, so ∂ₜG+¼∂ₓₓG=0, and G₀=⅛Ξ(x). No time rescaling is involved, so Λ is invariant.
- **The Newman "verbatim" quote is an ASCII transcription, not verbatim.** Provide a page scan or DOI. The normalization H₀=⅛Ξ(z/2) comes from the Polymath15/Rodgers–Tao convention, not Newman 1976, so cite those.
- **Cite Λ properly.** Λ≥0 is Rodgers–Tao (2020). Λ≤0.22 is Polymath15, and I believe Platt–Trudgian later gave Λ≤0.2. None of this is a project result.
- **Lean:** no `lake build` log or `#print axioms` output is included, only a summary. Two `sorry`s remain, so those theorems must not be counted as verified.

### R14-5: Calibration
- **The arithmetic is mis-shown.** Class 1 (0.05^{1/65}, 4.504%) is right. For Class 2, 0.9512294 is e^{-0.05}, not 0.05^{1/60}. The correct value is 0.951297, giving 1−0.951297 = **4.870%**, not the 4.877% the displayed subtraction implies. The gate still passes.
- **The gate is weak.** With zero failures, n=59 is the minimum that clears 5%. Class 2 was "enlarged" to 60, just over that minimum. If it was enlarged after an earlier shortfall, that is optional stopping, and the pre-registered n should be stated.
- **The bound is in-sample.** The authors concede this, and I agree it means the result cannot justify any claim about field FAR.

### R14-6: Schema v13
- **The raw output contradicts the prose.** It lists triggers only on `claims` and `attempts`, while the prose adds `oracle_artifacts`.
- **The no-replace mechanism is not shown.** How does a `BEFORE INSERT` trigger distinguish REPLACE from INSERT? Include the DDL.
- **`recursive_triggers` is per-connection.** It cannot be enforced "across all connections" by schema, so state it as a convention.
- **The test output is dots only.** There are no test names, so the claim that tests 28–30 cover role symmetry cannot be checked.
- **The generated-column logic is sound:** NULL verdicts fall through to INCONCLUSIVE.

### R14-7: Robin
- **I independently confirmed** σ(5040)=31·13·6·8=19344, the threshold ≈19237, σ(5041)=1+71+5041=5113, the threshold ≈19241.09, and the ratio ≈0.2657.
- **`claim_status: OPEN` for a verified finite arithmetic fact is a category error.** It reads like the RH claim. Use a verified/proved computation status.
- 5040 has no certified threshold enclosure, unlike 5041. The margin of 107 makes this harmless, but it is inconsistent.

### R14-8: Soak and quarantine
- **Truncation reclassification:** it is plausible but unevidenced. Include the log lines showing `finish_reason=length` for rounds 35, 36 and 38.
- **Round 37:** the explanation is consistent. x²−(t−a)/2 satisfies ∂ₜ+¼∂ₓₓ=0 (−½+½) but not the unit PDE, so a convention-mismatch rejection is coherent. It is still a post-hoc narrative. Show the pipeline ordering or log lines. A counter named `oracle_evaluated` that excludes oracle runs which did occur is a misleading metric, so rename it.
- **Leak audit:** "0 leaks / 17 patterns / 35 tables" has no raw output. Absence of matches against a pattern list written by the same team is weak evidence.

## Conditions for unconditional close
1. R14-1: add certified point-sign evaluations. Reconcile the Z′ radii. Either identify the cause of the ~454 amplification or rewrite the explanation as unexplained. Show Z′≠0 on the actual leaf or drop the uniqueness claim.
2. R14-3: correct the gap to 0.0376984977261…, and reconcile the radii with B1. Record the environment (`pip freeze`).
3. R14-0: fix the anchor semantics, add the script and soak log hashes, and explain B4.
4. R14-5: correct the displayed arithmetic, state the pre-registered n, and keep the in-sample label on every downstream use.
5. R14-6, R14-8, R14-4: attach the raw DDL, named test output, log excerpts, `#print axioms` output, and the Newman page scan.
6. R14-7: change `OPEN` to a verified-computation status.

## Phase 1 recommendation
Proceed only under these restrictions:
- No result is described as bearing on RH or Λ.
- Oracle-gated outputs are treated as in-sample-calibrated.
- Lean items with `sorry` are not counted.
- Re-audit once the conditions above are closed.