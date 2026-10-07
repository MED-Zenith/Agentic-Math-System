# Audit of Project REINMANN

## 0. Executive verdict

The system is operationally robust (191 rounds, 0 crashes) but epistemically ungrounded. Every verdict comes from an LLM judging an LLM, and the one metric that matters, VERIFIED lemmas, is 0 of 76. The catalog data you pasted also shows three concrete defects, and the central mathematical strategy contains a sign error.

**Defects visible in your own data**

1. **The "FLAW" field is capturing chain-of-thought, not a flaw.** Every sample begins "We are asked to act as R:ADVERSARY…" or "We need to attack…". Your verdict parser is storing the first line of the reasoning stream instead of the content after `\boxed{GAP_FOUND}`. These strings are then retrievable and fed to future rounds, so the catalog is contaminated by meta-text.
2. **Proven theorems are filed as REFUTED.** "Rodgers–Tao Lower Bound (Λ ≥ 0)" is a published theorem (2018). "Montgomery pair correlation" is a theorem under RH, with restricted Fourier support. The record means "the model's proof attempt was attacked", but the schema reads as "this statement is false". Because FTS5 retrieves by lemma name, a future Mathematician asked about Rodgers–Tao will be told it is a known dead end. That is actively harmful.
3. **Robin's inequality on colossally abundant numbers is not a tractable lemma.** Robin's criterion is equivalent to RH, and the least counterexample, if any, must be a CA number. Proving it is proving RH.

**Smaller red flags**

- About 250k tokens over 191 rounds is roughly 1.3k tokens per round. That is implausibly small for a 4-step analytic proof plus a red-team audit. Check `finish_reason`, truncation, and whether reasoning tokens are being counted or silently discarded.
- 570 problems against 191 rounds means breadth without depth. No problem has received sustained iterative effort.

---

## 1. Agent architecture and cognitive swarm

### Critique of the 2-agent loop

- **The adversary's base rate is about 100%.** On open problems, "find a gap in this proof" always succeeds, so GAP_FOUND carries almost no information. Your 0/76 result is exactly what an uncalibrated adversary plus an unsolvable task produces. The adversary may also be wrong, since it can hallucinate gaps in correct arguments.
- **There are no controls.** You have no measurement of the adversary's false-positive rate (flagging correct proofs) or false-negative rate (missing real errors). Before trusting any verdict, run it on:
  - known-correct proofs (Hardy's theorem, Levinson's 1/3, Selberg's positive proportion, pieces of Rodgers–Tao);
  - known-flawed proofs (the retracted-RH-proof zoo, and your own 76 failures with injected fixes).
- **The prompt contract forces fabrication.** "Mandatory opening `LEMMA STATEMENT`" plus a fixed 4-step chain means the Mathematician must emit a proof for every problem, including open ones. Add legitimate terminal outcomes: `PROVED`, `REDUCED_TO{sublemmas}`, `COUNTEREXAMPLE`, `CONDITIONAL_ON{hyp}`, `ABSTAIN`.
- **The 4-step template omits the arithmetic.** Nothing in it asks where the primes enter. This matters (see §4).
- **Serial rounds underuse the concurrency budget.** MAX_CONCURRENCY = 8 should buy parallel independent derivations per problem, not just throughput across problems.

### Eliminating monoculture

Same-weights adversarial review shares blind spots, especially on delicate analytic estimates such as uniformity in parameters and limit interchanges. Ordered by payoff:

1. **Non-LLM adjudicators first.** These have no shared blind spots:
   - mpmath, PARI/GP, or Arb/FLINT (ball arithmetic) to numerically test any claimed inequality, asymptotic, or zero-dynamics statement;
   - Lean 4 for algebraic and elementary steps;
   - counterexample search on polynomial or truncated models.
2. **Cross-vendor ensemble.** Use at least two or three architecturally different frontier or open models, plus a Lean-specialized prover for formal steps. Rotate who plays the adversary, and never let the adversary come from the same vendor as the author of the proof under review.
3. **Information asymmetry.** Give the adversary only the final claim and proof, not the Mathematician's reasoning. Run a blind re-derivation (a second solver proves the same lemma without seeing the first). Disagreement flags a risky step.
4. **Role decomposition.** Replace one adversary with several narrow auditors (limit-interchange auditor, uniformity auditor, circularity auditor, numerical-witness auditor), each with a checklist.
5. **Calibrate with a confusion matrix** per model pair on the control set. Weight verdicts by measured reliability.

### Repair and backtracking protocol on GAP_FOUND

Make the adversary's output machine-readable:

```json
{"verdict":"GAP_FOUND",
 "step_id":"S3.2",
 "gap_type":"unjustified_limit_interchange|circularity|nonuniform_bound|false_lemma|missing_arithmetic_input|hypothesis_mismatch",
 "severity":"fatal|repairable",
 "witness":{"kind":"numeric|symbolic|textual","payload":"..."},
 "minimal_repair_hint":"..."}
```

Then run this loop:

1. **Triage.** If `fatal` (false lemma, circularity, or no arithmetic input), log the root cause, tag the approach, and do not repair.
2. **Witness check.** For numeric or symbolic witnesses, a tool re-verifies the witness. Unverified textual gaps get a second independent adversary.
3. **Repair turn 1 (patch, not rewrite).** The Mathematician returns a diff against step `S3.2` and its dependents, choosing one of:
   - (a) prove the missing sublemma,
   - (b) weaken the claim and state the new hypotheses,
   - (c) concede.
4. **Re-attack scope.** The adversary attacks only the patched nodes, plus a nontriviality check that the weakened statement is not vacuous or already known.
5. **Repair turn 2 (final).** If the same `gap_type` at the same node recurs, stop, since the approach is stuck. Otherwise one more patch, then re-attack.
6. **Backtrack.** After failure, return to the last verified node in the proof DAG and sample *k* alternative branches (beam of 3–4, using the parallel slots).
7. **Outputs.** Always persist the salvage: "weakened claim X survives under hypothesis H", with a strength ledger so quiet goalpost-shifting is visible.

Represent proofs as a DAG of atomic claims, not monolithic text. Verdicts then attach to nodes, and repair is local.

---

## 2. Knowledge catalog and retrieval

### Evaluation

BM25 over raw proof text is the wrong index. With 0 verified and 76 unverified failures, it is a store of noise. Specific problems:

- **Conflated status.** Statement truth and attempt outcome need separate fields (schema below).
- **Lexical retrieval keyed on theorem names** surfaces the wrong thing. The query should be by mechanism: "backward heat flow collision", "interchange of sum over zeros", "uniform in t".
- **No provenance or confidence.** Nothing distinguishes a tool-confirmed refutation from an LLM opinion.
- **No positive knowledge.** The model should also see established theorems with citations, and what was salvaged from failed attempts.

Suggested schema:

```
statement(id, text, status ∈ {KNOWN_THEOREM(cite), KNOWN_CONDITIONAL(hyp, cite),
          OPEN, FALSE_CONFIRMED}, formalization_ref)
attempt(id, statement_id, approach_tags[], outcome, root_cause_type, node_id,
        witness_ref, confidence ∈ {tool_confirmed, multi_model, single_llm},
        salvage_text, model_ids, prompt_hash)
pitfall(id, mechanism_summary, scope_of_failure, applies_when, avoid_by, evidence_ids[])
```

Retrieval should be hybrid (BM25 plus embeddings), filtered by approach tags and gap type. Only `tool_confirmed` or multi-model entries should count as hard constraints.

### Conditioning without inducing pessimism

- Inject **distilled pitfalls**, 3–5 maximum, never raw failed proofs. Each is one paragraph with scope: "Fails when X; does not apply if Y."
- Frame them as a **checklist to discharge**, not a prohibition: "For each pitfall, state in one line why your argument avoids it, or explicitly adopt the repair." The model must engage with each pitfall and cannot silently pattern-match to "don't try this".
- **Include positive context**: relevant known theorems with citations, partial results that survived, and the strongest known obstruction.
- **Make failure scoped.** "This approach fails for hypothesis H" does not mean "the direction is dead."
- **Ablate.** Run 20% of rounds with no catalog access and compare yield and novelty. If the catalog doesn't improve outcomes, it is a liability.
- **Allow reopening.** Refutations with `single_llm` confidence expire or get re-adjudicated when new tools or models are added.
- **Purge and re-ingest** the existing 76 records. Strip the chain-of-thought, re-label known theorems, and extract real gap mechanics where present.

---

## 3. Lean 4 integration

Do not make Lean a synchronous gate on every turn. Make it a promotion gate in a state machine, with asynchronous workers.

**Pipeline**

1. **Statement formalization first.** The biggest risk is misformalization (proving the wrong theorem). Formalize the statement, have a different model back-translate it to English, and compare. Where possible, use Mathlib's own definitions (for example `RiemannHypothesis`) rather than novel ones.
2. **Skeleton with `sorry`.** Compile a proof skeleton where each Mathematician step becomes a `have … := by sorry`. This takes seconds and validates the logical structure before any heavy work.
3. **Fan out the `sorry`s** as independent subgoals to a worker pool (Lean REPL, Pantograph, or LeanInteract, with warm Mathlib imports so `.olean` loading is paid once per worker). The orchestrator never blocks.
4. **Bounded repair, split by error type:**
   - *Syntax and elaboration errors:* up to K=3 attempts with the error text, using a cheap or specialized model, plus automation (`exact?`, `aesop`, `simp?`, `omega`, `nlinarith`, `polyrith`).
   - *Mathematical failures* (goal unprovable): do not loop on tactics. Return to the Mathematician as a node-level gap.
5. **Hard limits:** wall-clock timeout, `maxHeartbeats`, `maxRecDepth`, kill-on-timeout, a result cache keyed by goal hash, and a global budget per lemma.
6. **Status ladder:** `CLAIMED → SKETCHED → SKELETON_COMPILES → PARTIAL(n sorries) → VERIFIED`. Research continues at any level, and only `VERIFIED` is promoted in the catalog.
7. **Integrity checks on VERIFIED:**
   - `#print axioms` must show no `sorryAx` and no unexpected axioms;
   - ban new `axiom`, `unsafe`, `native_decide` (or whitelist it explicitly), and suspicious `set_option`;
   - pin the Mathlib version;
   - check the final theorem's type against the audited statement.
8. **Be realistic about scope.** Deep analytic number theory is far from Mathlib's current reach. Start Lean on elementary and algebraic steps: Gaussian and Fourier decay lemmas, polynomial root and discriminant facts, Jensen-polynomial identities, and elementary inequalities. The numerical and tool-based tier covers the rest.

---

## 4. Mathematical strategy on RH

### The fatal trap in your current hypothesis

Your own counterexample is right, and the issue is a sign. With H_t = ∫ e^{tu²}Φ(u)cos(xu)du, real zeros obey, in the direction of *increasing* t, dx_j/dt = 2 Σ_{k≠j} 1/(x_j − x_k), which is repulsion. Real zeros stay real for t ≥ Λ and never collide going forward. Run the flow in the other direction (decreasing t toward 0), and the same equation is attraction. Complex-conjugate pairs approach the real axis, collide, and become real as t increases. This is precisely your H_t(x) = x² − (t−a)/2: real for t ≥ a, a double zero at t = a, complex below.

Consequences:

- "Coulomb repulsion V → ∞ prevents collision" holds only in the direction that is irrelevant to RH.
- RH ⇔ Λ ≤ 0. Rodgers–Tao proved Λ ≥ 0, so RH ⇔ Λ = 0. If RH is true, it is true only *just barely*, at the boundary. The repulsion argument cannot reach the boundary from the safe side.
- Once any zero is off the line there is no repulsion mechanism at all. Complex zeros have no real-axis gradient structure to exploit.
- The log-energy Σ log|x_j − x_k| is divergent for infinitely many zeros and requires renormalization, and the force sum Σ 1/(x_j − x_k) is only conditionally convergent. "V → ∞" is ill-defined without that regularization.

### Other fatal traps

1. **Circularity through GUE/Montgomery.** Montgomery's pair-correlation theorem is conditional on RH, and only for restricted Fourier support. Using it to prove RH is circular. Rodgers–Tao worked with what can be established for the lower bound, and the direction Λ ≤ 0 is where that machinery stops.
2. **No arithmetic input.** Davenport–Heilbronn-type functions satisfy a functional equation, have Dirichlet series, and have a similar zero count, yet violate RH. Any argument that only uses the functional equation, growth, and Pólya-class structure of the Fourier transform of a positive kernel cannot prove RH. Make this a mandatory gate: *"Where does the Euler product or prime distribution enter, and would the argument fail for a Davenport–Heilbronn function?"*
3. **Equivalent reformulations just relocate the difficulty.** Robin, Li's criterion, Weil positivity, Jensen hyperbolicity, and Λ ≤ 0 are all equivalent to RH. Proving one of them *is* proving RH, not a step toward it.
4. **Numerics near Lehmer pairs prove nothing asymptotically.** Verified RH to height ~10¹² is irrelevant to a proof strategy.
5. **Limit interchanges** over infinite sums of zeros, Hadamard product convergence, and uniformity in t and x are where LLM proofs routinely slip.

### Tractable, bounded milestones

Tier 0: Calibration (this month)
- Reproduce, with step-level checks, Hardy's theorem, Selberg's positive proportion, Levinson's 1/3, and the structure of the Rodgers–Tao Λ ≥ 0 argument. These are your controls for the adversary and your positive training signal.

Tier 1: Certified computation
- Reproduce the Polymath15-style rigorous bounds on Λ (known: 0 ≤ Λ ≤ 0.22) with interval arithmetic. Then investigate parameter or algorithmic improvements. Success is machine-checkable.
- Track zeros of H_t numerically, test claimed monotonicity and collision statements, and use this as the falsifier for any heat-flow claim.

Tier 2: Quantitative unconditional improvements (the most realistic "new math")
- Mollifier optimization for the proportion of zeros on the critical line (state of the art is around 41%; the Conrey 2/5, Bui–Conrey–Young, Feng, and later lines of work all rest on explicit optimization problems amenable to symbolic and numeric search).
- Zero-density estimates N(σ,T): Guth–Maynard (2024) is recent and technique-rich.
- Gap statistics, small and large gaps between zeros, and moment bounds.

Tier 3: Conditional and structural
- Consequences of RH or GRH, and unconditional results with effective constants. Jensen polynomials: hyperbolicity for fixed degree and sufficiently large shift is known (Griffin–Ono–Rolen–Zagier), and effective thresholds for small degrees have been worked out. Extending these is a bounded, checkable problem.
- Conjecture generation: find inequalities that hold numerically on large zero datasets, then attempt proofs or reductions.

Tier 4: Formalization
- Contribute verified components to a Lean/Mathlib ecosystem (for example PNT-style projects).

**Honest expectation:** the probability that this system proves RH is negligible. Its realistic value is infrastructure, calibrated adversarial review, formalized pieces, and possibly incremental Tier 1–2 results, all subject to human expert review before any claim is made. Add a human-mathematician gate for any outcome rated "novel".

---

## 5. Top 3 action items

### 1. Build ground truth and fix the catalog (blocks everything else)
- Fix the verdict parser, so that "FLAW" comes from the post-`\boxed{}` content and never from the reasoning stream.
- Purge chain-of-thought from the 76 records.
- Split `statement.status` from `attempt.outcome`, and re-label the known theorems (Rodgers–Tao, Montgomery under RH).
- Add the oracle stack: numeric falsifier, Lean skeleton check, and a control set of known-correct and known-flawed proofs that gives you the adversary's FPR/FNR. No verdict should count as `REFUTED` without a stated confidence tier.
- Audit token accounting and truncation (the ~1.3k tokens/round figure).

### 2. Re-scope the mission and kill the repulsion strategy
- Retire "prove RH via backward-flow Coulomb repulsion" as a working hypothesis, and record the sign-error pitfall in the catalog.
- Replace the 570-problem breadth schedule with the tiered ladder in §4, with machine-checkable success criteria.
- Add terminal outcomes (`REDUCED_TO`, `ABSTAIN`, `CONDITIONAL_ON`), and add the Davenport–Heilbronn arithmetic-input gate and an equivalent-to-RH detector (Robin, Li, Weil and Jensen formulations are flagged as "restatement, not progress").

### 3. Implement structured repair and heterogeneous adjudication
- Gap JSON, a proof DAG, and the 2-turn patch/re-attack/backtrack protocol with stuck detection.
- Use the 8 concurrent slots for parallel independent derivations and beam branching, not just serial rounds.
- Add at least one non-Nemotron model family and role-split auditors, with calibrated weighting.
- Run Lean asynchronously as a promotion gate on the skeleton → `sorry`-fanout → VERIFIED ladder, never as an in-turn blocker.

If only one thing happens this week, do item 1. Until verdicts are grounded and the catalog is clean, every additional round adds noise, and some of it, such as "Rodgers–Tao is refuted", is actively misleading to future rounds.