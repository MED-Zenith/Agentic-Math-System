# Round 11 Referee Report: Project REINMANN, Phase 0.2 Close-Out

**Verdict: Phase 0 is not passed. Items 1, 3, 4, 6 and 9 contain substantive errors, and Items 2 and 7 are only partly closed.** I could not run any code, so I checked everything I could by hand. Several errors are visible in the submission text itself.

## A. What I verified and accept

| Check | Result |
|---|---|
| Z(14.134) ≈ −5.75e-4 and Z(14.135) ≈ +2.18e-4 | Consistent with \|Z′(γ₁)\| ≈ 0.793 and distances 7.25e-4 and 2.75e-4 from γ₁. The γ₁ digits are correct. |
| Lehmer pair 7005.0629 / 7005.1006 (zeros #6709, #6710) | Gap 0.0377 is correct. |
| Binary radius 5.0979e-57 | This is 2⁻¹⁸⁷, the 200-bit ulp in [2¹², 2¹³). The sum 2⁻¹⁸⁶ ≈ 1.0196e-56 is exact and consistent. |
| σ(5040) = 19344, σ(5041) = 5113 | Correct. The Robin thresholds and surpluses agree with my hand computation to rounding. |
| Clopper–Pearson 0/100 | One-sided upper bound 2.951% and two-sided upper bound 3.622%. Both correct. |
| Bibliographic details (Robin pp. 187–213, Montgomery 181–193, GORZ PNAS 116:11103, Newman PAMS 61:245) | Match my knowledge. No resolver logs were supplied, so the DOIs, the EuDML number and the Gallica ark remain unverified. |
| Counts: 12 triggers, 40+15+10 = 65, 15+20 = 35, 3+2+1 = 6, 35/117 = 29.9%, 35/217 = 16.1% | Arithmetically consistent. |
| Retraction of Λ_q ≤ 0.88 | Correct. |

## B. Blocking defects

### B1. Item 1: the "raw output" is not reproducible from the quoted script

- The script has no `print` statements. It cannot produce the "Upper bound", "Lower bound", "Zero enclosure", "Sign change certified" or "Artifact SHA-256" lines.
- Those lines also use `acb.zeta_zero`, which the quoted script never calls.
- The printed bounds contradict the printed radii by a factor of about 10:
  - Z(14.134) = …050 ± 2.39e-58 should give an upper bound of about …0497. The submission states …047, which implies a radius of about 2.4e-57.
  - Z(14.135) = …893 ± 2.97e-58 should give a lower bound of about …8927. The submission states …890, which implies about 3e-57.
- The signs are unaffected. The problem is that this looks hand-assembled, which is exactly what Round 10 objected to.
- The Z values come from FLINT alone. The schema requires two independent engines, but no second-engine values are shown.
- `mpmath` has no rigorous interval zeta. An `INTERVAL_CERTIFIED` artifact with `MPMATH_PYTHON` as engine 2 is therefore an overclaim. It is a numerical cross-check, not a second certificate.

### B2. Item 3: the negative control is logically invalid

- The inequality "Z(t) ≤ Z(14.130) + M(t − 14.130)" has the wrong sign. For t ≤ 14.130 the Lipschitz bound is Z(t) ≤ Z(14.130) + M(14.130 − t).
- At t = 14.120 that bound is −0.003746 + 0.85 × 0.010 ≈ **+0.0048**. The Lipschitz bound alone does not exclude a zero.
- The proof silently relies on monotonicity (Z′ > 0 on the interval), which is not certified.
- The bound M = 0.85 on [14.0, 14.5] has no certificate either.
- "Both endpoints negative" is not a zero-exclusion test, because an even number of zeros leaves the signs unchanged. Phase 1 exists to handle Lehmer pairs, and this test is unsound for exactly them.
- The counter-control is also wrong in kind. It tests a one-zero interval, which any sign test detects.
- **Required:** a sound exclusion method, one of:
  - ball evaluation of Z over an interval argument, with subdivision, showing 0 ∉ Z([a,b]);
  - a certified enclosure of Z′ > 0 over the interval, combined with endpoint signs;
  - an argument-principle count N = 0.
- **Required counter-control:** an interval containing the Lehmer pair, such as [7005.05, 7005.11], where the endpoint signs agree but two zeros exist. The naive test must visibly fail on it and the sound method must pass.

### B3. Item 4: the PDE algebra is wrong and the Lean lemma is false

- With G(x,t) = H(x/2, t) we have ∂ₓₓG = ¼ H_zz.
- So ∂ₜG = −H_zz = −4 ∂ₓₓG. The submission's own line "−4·(¼ H_zz)" equals −4 ∂ₓₓG, not −¼ ∂ₓₓG.
- The coefficient ¼ arises for G(x,t) = H(2x, t), the opposite rescaling.
- Consequently `pde_spatial_rescaling` as stated is false and cannot be proved. It would only hold if H_zz ≡ 0. Do not carry it into Phase 2.
- The matching claim is also inconsistent:
  - In the Newman / Rodgers–Tao normalization, H₀(z) ∝ ξ((1+iz)/2) already, so zeros sit at z = 2γ.
  - H(x/2) would put zeros at 4γ, not at γ.
  - To obtain ξ(1/2 + ix) you need H(2x), which is where the −¼ coefficient is correct.
- The conclusion that Λ is unchanged under pure spatial dilation with the same t is true, because real-rootedness is dilation-invariant.
- The convention hazard is subtler than stated:
  - If one instead insists on a unit-coefficient heat equation in x for ξ(1/2 + ix), then H̃_{t′}(x) = H_{4t′}(2x).
  - The time parameter then rescales and Λ̃ = Λ/4.
  - The catalog must record (spatial scale, PDE coefficient, normalization of Φ) per convention.
  - It must state Λ ∈ [0, 0.22] only in the Rodgers–Tao normalization.
- **Required:** a corrected derivation, a corrected Lean statement, and a SymPy check of both on a test function such as e^{−t k²} cos(kz), which solves the unit equation.

### B4. Item 6: the schema still has multi-path bypasses

The 12 triggers are real progress, but the following holes remain. Round 10 D-1 asked for multi-path closure.

1. **Direct INSERT of a KNOWN claim.** `INSERT INTO claims … 'KNOWN_THEOREM'` bypasses the citation and refutation triggers, because both are `BEFORE UPDATE OF claim_status` only.
2. **Deleting claim_citations.** `DELETE FROM claim_citations` after promotion leaves a KNOWN claim with no citation.
3. **Rewiring a verified attempt.** `UPDATE attempts SET oracle_artifact_hash/verification_scope = …` while the status stays `ORACLE_VERIFIED` can point the attempt at a FAIL artifact. The verdict trigger fires only on `UPDATE OF attempt_status`. The composite FK is still satisfied.
4. **REFUTED attempts are not tied to a verdict.** A REFUTED attempt can cite a PASS or INCONCLUSIVE artifact. PASS is undefined for refutations (witness verified, or claim holds?).
5. **FORMALLY_VERIFIED is not tied to proof status.** It never checks `lean_proofs.status = 'VERIFIED'`.
6. **`CHECK(engine_1_verdict = engine_2_verdict)` is a design error.** It makes engine disagreement unrecordable, so the most informative event in an oracle system is discarded. Allow disagreement and map it to INCONCLUSIVE.
7. **Dual-engine independence is asserted, not demonstrated.**
   - SymPy's numerics use mpmath, so SYMPY vs FLINT is the only truly independent pair, and only for symbolic checks.
   - No dual-engine rows are shown for the actual Item 1–3 artifacts.
8. **Thin test coverage.** 17 tests cannot exercise 12 triggers plus all the CHECKs and FKs, each with a negative case, along with every bypass path above.

**Required:** close each path, add one negative test per path (list them by name), and show the full test log.

### B5. Item 7: the grader claim contradicts itself

- B-2 says every control is graded deterministically by FLINT, SymPy or the schema, with "zero LLM authority".
- Yet the 20 structural fallacies are said to be "rejected by the Adversary/Skeptic gap detection engine".
- Either that engine is an LLM, which contradicts the claim, or it is deterministic, in which case specify it.
- The bound for the certified-false subset (0/65) is 1 − 0.05^{1/65} ≈ **4.5%**, not 2.95%. That still passes the 5% gate, but the margin is thin and the report should state it.
- The freeze timestamp must be bound to the commit and artifact history, for example a signed git tag. A string in a report is not a process log.

### B6. Item 9: the hygiene query is vacuous as printed

- The control characters were stripped in transcription, so the query reads `LIKE '%%' OR LIKE '% %'`. `LIKE '%%'` matches every non-null string and would return 104, not 0.
- The reported "0" therefore cannot come from the query shown.
- **Required:** an actual control-character check, for example a Python regex `[\x00-\x08\x0b-\x1f\x7f]` over every canonical_statement. Also recompute each text_hash from the stored statement and report mismatches.

## C. Partly closed

- **Item 2, radius discrepancy:**
  - The binary side (2⁻¹⁸⁶) is correct.
  - The 5.76e-56 display radius is a 5.6× inflation that I find hard to accept as mere formatter widening, and no derivation or raw output is given.
  - Show `mid().str()`, `rad()` and the printed ball at the stated digit count.
  - The operator written, K(B) = m − f(m)/f′(B), is the interval-Newton operator, not Krawczyk. The Banach citation is also loose. Quote the actual FLINT routine and its documentation instead of paraphrasing, and confirm the `acb.zeta_zero` API exists in the pinned python-flint version.
  - The enclosure certifies only that each ball contains one zero. The indices #6709/#6710 additionally rely on a rigorous count N(T).
- **Item 5 / Item 10:**
  - Resolver logs were not provided.
  - Robin's criterion is an unconditional equivalence, so the claim status should be `KNOWN_THEOREM`, not `KNOWN_CONDITIONAL`.
  - The 5040/5041 finite check must be labeled arithmetic only and not evidence about RH.
- **Item 8:** acceptable as disclosed, but 0/100 is in-distribution for failure modes the parser was tuned on. The 2.95% bound does not cover new failure modes, and the report should say so.

## D. Answers to the mandate

1. **Are all 10 items closed?** No. Items 1, 3, 4, 6 and 9 are open, Items 2 and 7 are open in part, and Items 5, 8 and 10 are closed pending logs and a status fix.
2. **Is Phase 0 passed?** No. The defects are specific and fixable. I expect Round 12 to be short if the following are delivered.
3. **Phase 1 and 2 authorization:** not granted. Allowed in the meantime, outside the gate and with nothing claimed as verified:
   - Lean 4 toolchain pinning and CI, and scaffolding for the exact-arithmetic Robin facts (σ(5040) = 19344).
   - Written design for Phase 1 only. It must specify a sound isolation method (rigorous N(T) via argument principle or Turing-type bounds, certified Z′ or interval-evaluation exclusion). Endpoint sign tests alone are prohibited as exclusion arguments.
   - The PDE transfer lemma is **not** to be started until B3 is corrected.

## E. Round 12 checklist

1. Commit the oracle script with print and JSON output, run it in CI, and attach the machine-generated artifact with the actual SHA-256. Include second-engine results, with honest scope labels for non-interval engines.
2. Replace the Item 3 control with a sound exclusion method, plus the Lehmer-pair counter-control (e.g. [7005.05, 7005.11]).
3. Provide the corrected PDE derivation (−4 for x/2, −¼ for 2x), the convention table with Φ normalization and Λ scaling, a SymPy check, and a corrected Lean statement.
4. Close schema bypasses 1–6, resolve the engine-disagreement design (item 7), and supply named negative tests for each path.
5. Reconcile B-2 with the Skeptic engine, report the 65-item bound of 4.5%, and add a signed freeze tag.
6. Provide a real control-character scan and a text_hash recomputation.
7. Provide raw Arb ball printing for the Lehmer gap and the FLINT routine documentation.
8. Provide resolver logs, and set Robin's equivalence to `KNOWN_THEOREM`.