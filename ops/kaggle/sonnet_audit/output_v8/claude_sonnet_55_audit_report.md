# Round 7 Audit: Phase 0 Verification Report

## Verdict

**Phase 0 is not passed.** Several mechanisms are real and well built. But at least one blocking gate failed outright, and the report contains internal contradictions that undermine other "passed" claims. Phase 1 and Phase 2 may start as isolated tooling work, but they cannot write promotional statuses until Phase 0 is re-gated (§3).

---

## 1. Gate-by-gate findings

### Gates met
| Gate | Assessment |
|---|---|
| `FORMAT_REJECTED` out of `lemmas` | Accepted, assuming the DDL is shown (see S3). The separate `telemetry_rejections` table plus CHECK is the right design. |
| Quarantine isolation | Accepted. Non-destructive quarantine with named rules is much better than scrubbing. |
| Two-tier enums | Accepted as a base, but the semantics are incomplete (see S2, S3). |
| Crash-free soak, complete token accounting | Accepted. |

### Gates failed or not demonstrated

**F1. Format rejection: 50.0% against a ≤10% gate. Hard fail.**
The report prints the target next to the number and then never marks it. This is a blocking gate, and the miss is 5×. Three of the 28 rejections were raw planning leaks (R04, R06, R09). That means the generator is still emitting reasoning text into the output channel, and the filter catches it only by phrase matching.

**F2. Convention tracking is contradicted by the report's own data.**
Section 6 says `convention_id` is "enforced on every claim." Yet 27 of the 28 fresh rows show `conv=None`. Only the oracle row R05 has one.
- This matters because the statements use inconsistent PDE normalizations:
  - Rodgers–Tao R18 uses `∂ₜH = −¼∂ᵤᵤH`.
  - R50 uses `∂ₜH + ¼∂ᵤᵤH = 0`.
  - Polymath15 R28 and R44 use `∂ₜH = ∂ᵤᵤH`.
- To my reading, the Rodgers–Tao and Polymath15 convention (`H_t = ∫e^{tu²}Φ(u)cos(zu)du`) gives `∂ₜH = −∂ᵤᵤH`. A positive-sign statement would therefore be a convention error. This is exactly the error class the negative controls claim to catch, and R44 is nonetheless stored as `KNOWN_THEOREM | LITERATURE_CONSISTENT`.
- Either the "enforced" claim is false or the enforcement is not attached to the literature path.

**F3. `claim_status` is assigned per attempt, so the same statement carries contradictory values.**
- Hardy: R01 is `OPEN`, R33 is `KNOWN_THEOREM`.
- Rodgers–Tao: R18 is `OPEN`, the other six are `KNOWN_THEOREM`.
- GORZ: R07, R15 and R55 are `OPEN`, while R23, R39 and R47 are `KNOWN_THEOREM`.
- Montgomery: four are `OPEN`, one is `KNOWN_CONDITIONAL`.

Whether a theorem is known is a property of the statement, not of one model run. As a result, `OPEN: 132` and `KNOWN_THEOREM: 32` are meaningless aggregates. The schema conflates claims and attempts, and they must be normalized into separate tables.

**F4. The Clopper–Pearson number is mislabeled, and the control suite is not independent evidence.**
- 0/60 gives a **one-sided** 95% upper bound of 1 − 0.05^(1/60) = **4.87%**. That is the figure reported.
- The **two-sided** 95% interval, which is what "[0.0%, 4.87%]" implies, has upper bound 1 − 0.025^(1/60) ≈ **5.96%**, above the 5% gate.
- The gate passes only if "one-sided" was pre-declared. It must be stated explicitly, not presented as a two-sided CI.
- The rule-of-three bound is 3/60 = 5.0%, which is not strictly below 5.0%. Citing it as "satisfied" is wrong.
- The suite was authored alongside the oracle. The five PDE mutants appear both in the mutation tests and as negatives. 25 of the 40 positives are trivial identities. 100% accuracy on a self-designed suite shows the suite is easy, not that FAR is low.
- It is also unclear how literature-type controls (Hardy, GORZ and so on) produce a TP or TN, since the oracle cannot verify them. State the decision procedure per control.

**F5. The oracle was exercised once in 56 rounds, and "dual engine" is overstated.**
- The "Oracle-eligible: 1" figure (R05) is the fixed canonical polynomial fixture, so the oracle is not acting as a filter on LLM output.
- SymPy's numerics are built on mpmath, so SymPy and mpmath agreeing is weak independence.
- "50 dps float enclosure" is not an enclosure. Fixed-precision mpmath floats carry no rigorous error bounds. Use `mpmath.iv` or, better, Arb.
- Conflict injection with n = 2 and mutation testing with n = 5 are demonstrations, not statistics.

**F6. The soak is a fixed 8-task replay, and "novel" is invalid.**
- Rounds cycle through the same 8 milestone prompts. Round 1 is M0_01, round 9 is M0_01 again, and so on.
- The 28 "novel promoted" rows are 28 re-statements of 8 textbook results: 7 Rodgers–Tao, 6 GORZ, 5 Montgomery, and so on. Novel count is **0**. The stage-5 figure of 28 simply equals the stage-2 figure.
- The funnel is not monotone. Stage 4 (18) exceeds stage 3 (1) because it mixes 17 literature rows with 1 oracle row. Report these separately.
- There is no deduplication.

**F7. Literature status without literature evidence.**
`LITERATURE_CONSISTENT` and `KNOWN_THEOREM` appear to rest on the model's own recall. No citation ID, retrieval, or reviewer is cited. The "Mollifier Proportion Barrier" is not a theorem I recognise as such, and it is stored as `KNOWN_THEOREM`. This is status inflation by another route.

**F8. Schema gaps.** The CHECKs are necessary but insufficient:
- Ten rows have `scope=LITERATURE_MATCH` with `attempt=INCONCLUSIVE`. If nothing was matched, the scope should be `NONE`. Enforce `LITERATURE_MATCH ⇔ LITERATURE_CONSISTENT`.
- R05 is `FALSE_KNOWN | ORACLE_VERIFIED`. This is ambiguous: did the oracle verify the claim or its refutation? A false claim whose falsity is certified should be `REFUTED` with a witness artifact. Redefine `ORACLE_VERIFIED` to mean "the stated claim was certified true."
- `CHECK(NOT (… AND scope NOT IN …))` passes when `scope` is NULL (SQL three-valued logic). Make the columns `NOT NULL`.
- Nothing requires `convention_id`, a citation, or an artifact hash to be present for the corresponding statuses. SQLite foreign keys are also off by default, so verify `PRAGMA foreign_keys=ON`.
- Please show the actual `sqlite_master` DDL. SQLite cannot add CHECKs via ALTER, so a table rebuild must have occurred.

**F9. Leak detection is a four-phrase regex.**
- "0 hits" against `I must / I need to / the user / act as` is weak evidence. It misses "Let me", "Wait,", "Hmm", "We need to", "Actually,", "the prompt", "the task", and "As an AI".
- It also false-positives on legitimate mathematics ("G acts as…"). The earlier "act as , dir" scrubbing artifacts are the same problem.
- Reconcile the quarantine count: the header says 7 legacy rows, but 10 are listed. Presumably 7 legacy plus 3 raw leaks from this run, but say so.

---

## 2. Answers to your questions

1. **All blocking gates satisfied?** No. F1 is a clear fail. F2, F3, F5 and F6 contradict claimed passes. F4 passes only under a one-sided reading that was not declared.
2. **Phase 0 officially PASSED?** No. Status is **PHASE 0: FAILED, REMEDIABLE.**
3. **Requirements for Phase 1 and 2:** see §3.

---

## 3. Path forward

### Phase 0.1 re-gate (required before any promotion)
1. **Eliminate leaks at the source.**
   - Disable or separate the reasoning channel, using the provider's thinking-off mode or a server-side reasoning parser.
   - Use schema-constrained decoding (JSON schema or grammar) where available.
   - Fall back to a two-pass design: free reasoning, then a formatter pass that emits only the schema.
   - Gate: ≥100 rounds, format rejection ≤10% observed, and a Clopper–Pearson upper bound ≤15%.
   - Add a broader leak detector, including an LLM or classifier second layer, with an allow-list for mathematical uses of "act as".
2. **Normalize the schema** into `claims` (canonical statement ID, text hash, `convention_id` NOT NULL, `claim_status`, citation IDs) and `attempts` (FK to claim, `attempt_status`, scope, artifact hash).
   - `claim_status` comes from a curated registry, never from the model.
   - Enforce the constraints from F8.
   - Run a one-time reconciliation of the 171 rows, then deduplicate.
3. **Literature evidence.** `LITERATURE_CONSISTENT` requires at least one resolvable citation (arXiv ID or DOI plus theorem number) in a human-curated registry, with the statement matched against it.
4. **Redefine the soak.** Use a non-repeating curriculum with dedup against the registry. Report the funnel with separate columns for oracle-verified, literature-matched, and novel (expected to be 0 for now). Report an oracle-eligible rate computed on LLM-generated claims.
5. **Re-run calibration properly.**
   - State the interval type. Use one-sided with a pre-registered 5% gate, or two-sided and meet it.
   - Hold out an independently authored negative set, with mutants not reused from oracle testing.
   - For a ≤1% FAR claim you need roughly 299 negatives with zero false accepts.
   - Document how each control is decided.
6. **Oracle hardening.** Replace "50 dps floats" with interval arithmetic, and replace SymPy-versus-mpmath agreement with a genuinely independent second path. Register an artifact for every `ORACLE_VERIFIED` and `REFUTED` row, with a FK check and a replay test in CI.

### Phase 1: Arb/FLINT zero isolation (engineering may begin now, sandboxed)
- **Rigour.** Use ball arithmetic (Arb via python-flint or C). Any indeterminate comparison returns `INCONCLUSIVE` after a bounded precision-escalation loop. Never convert balls to floats mid-pipeline.
- **Isolation versus completeness.** Sign changes of Hardy's Z isolate zeros but do not prove none were missed. Completeness requires a rigorous zero count N(T), by Turing's method with Gram-block handling or an argument-principle certificate.
  - `INTERVAL_CERTIFIED` scope strings must state the range [T₀, T₁], the zero count, and whether completeness is proven.
  - Use Arb's `acb_dirichlet` Hardy-Z and zero-isolation routines. Confirm the python-flint API surface first.
- **Artifacts.** Record the input spec hash, working precision, library versions, enclosures (midpoint and radius), and a deterministic replay script.
- **Positive tests.**
  - The first 10³ zeros against published tables.
  - Gram-law failures.
  - A Lehmer-type near-miss pair.
  - Robin's inequality at n = 5040 and 5041. Use exact integer σ(n) (σ(5040) = 19344) against an interval-evaluated e^γ·n·log log n.
- **Negative tests.**
  - Zero positions perturbed by 10⁻⁶.
  - Off-by-one counts.
  - A missed close pair.
  - An off-line zero claim near the first zero, refuted by showing 0 ∉ the ζ enclosure on a box.
- **Scope discipline.** A finite verification never promotes an RH statement.
- **FAR evidence.** Use the same independent held-out standard as above.

### Phase 2: Lean 4 scaffolding
- **Reproducibility.** Pin the Lean toolchain and Mathlib commit. Run in a sandbox with timeouts and memory caps.
- **Statement locking.** The canonical statement lives in the registry with a hash. The model supplies only the proof term, and the checker must confirm the elaborated type equals the locked type. Statement misformalization is the main risk, so require:
  - Non-vacuity lemmas showing the hypotheses are satisfiable.
  - A check that the negation is not trivially provable.
  - An independent back-translation review.
- **Rejections.** Reject `sorryAx`, user `axiom`s, `native_decide`, `unsafe`, `partial`, `implemented_by`/`extern`, and environment-altering macros or elaborators. Require `#print axioms` to show only `propext`, `Classical.choice` and `Quot.sound`. Re-check with `lean4checker`.
- **Schema.** Add a scope such as `FORMAL_KERNEL`, and make `FORMALLY_VERIFIED` require it plus a theorem-name and hash FK. Scaffolds with `sorry` get a separate non-verified label.
- **Scaffolding targets.**
  - A convention-parameterised definition of `H_t` and Λ with explicit proven conversion lemmas between normalizations. This directly fixes F2.
  - A full proof of the polynomial collision example (`x² − (t−a)/2`), tying it to the oracle's `SYMBOLIC_IDENTITY` result.
  - Robin arithmetic restricted to exact ℕ values such as σ(5040).
  - Flag that real-inequality versions need tight bounds on γ, which Mathlib may lack.
  - Hardy, Rodgers–Tao and GORZ are not in Mathlib, so treat them as definition and statement scaffolds only.

### Interim authorization
Phase 1 and 2 tooling may be built now, because it is deterministic and does not depend on the failed generator gates. Its outputs must not be ingested into the knowledge catalog as `ORACLE_VERIFIED`, `INTERVAL_CERTIFIED` or `FORMALLY_VERIFIED` until the Phase 0.1 re-gate passes.

**Round 8 should deliver:** the DDL dump, the normalized schema, the leak-rate result on ≥100 rounds, the corrected interval statement, and the independent calibration suite.