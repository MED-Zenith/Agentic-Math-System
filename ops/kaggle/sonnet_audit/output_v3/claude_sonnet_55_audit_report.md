# REINMANN External Audit

**Scope and caveat.** I audited the architecture description, the soak findings, and the six catalog excerpts. I have not seen the code, prompts, or full database. Where I infer a root cause, I say so. The headline finding is that **the evidence you supplied suggests the catalog's truth labels are largely meaningless**. That changes the priority order of everything else.

---

## 0. Critical finding: the catalog appears to be corrupt

Read the samples as data, not as mathematics:

| Record | Label | What the stored text shows |
|---|---|---|
| ROUND_052 (Levinson-Conrey) | **VERIFIED** | "The prompt asks for: 1. Formulation of the exact analytical identity…" is a restated task, not a lemma |
| ROUND_037 (Band-limited) | **VERIFIED** | "Given the context of…, this is like…" is chain-of-thought leakage, not a lemma |
| ROUND_001 (Montgomery) | **VERIFIED** | A lemma about the Pair Correlation *Conjecture* labelled verified. Either the statement was silently weakened (Montgomery's theorem is conditional on RH and restricted to support |α|<1) or the label is wrong. Either way the record must say which. |
| ROUND_002/053/054 | **REFUTED** | The "flaws" are "not a mathematical proof but an incomplete, speculative discussion" and "the system prompt says: Audit…". These are format and routing failures, not mathematical refutations. |

Implications:

1. **"VERIFIED" means "the Adversary emitted NO_GAP", not "verified".** Same-model, no-ground-truth approval is weak evidence, and here it was applied to texts that are not proofs. The Adversary approved non-proofs, so its false-negative rate is unmeasured and probably high.
2. **The REFUTED set is probably mostly noise.** I would expect the majority of the 127 to be format or role failures. Feeding them back as "known dead ends" teaches the model that whole topics are dead for no mathematical reason. This is a direct mechanism for the pessimism problem you ask about in §2.
3. **There is a prompt-routing or role-confusion bug.** "The user asks me to audit a proposed proof…" appearing in a *Mathematician* record, and "the system prompt says: Audit…", mean agents are receiving each other's prompts, or the Adversary's output is being stored under the Mathematician's record. Likely causes are template concatenation or a shared conversation buffer. This needs root-causing before more rounds are run.
4. **The "zero meta-conversation" contract is violated by the stored data.** Reasoning-channel tokens are leaking into the artifact. The mandatory opening "LEMMA STATEMENT: Let…" is evidently not enforced by a parser, only requested.
5. **The metrics don't measure what matters.** "0 unhandled crashes" and "~250k tokens" measure uptime. 250k tokens across ~190 rounds is about 1.3k tokens per round, which is too small for a real analytic proof with limit interchanges. Verified lemmas per unit of external ground truth is the missing KPI.
6. **Rigid 4-step template and the boxed bound.** Forcing every problem into the same four-step skeleton (including "absence of singularities" regardless of relevance) and demanding a "certified bound in \boxed{}" rewards the *look* of rigor. It invites fabricated constants. Committing to the statement first also lets the model drift to a weaker or trivial statement it can "prove". Nothing checks that the stored lemma implies the target problem.

---

## 1. Agent architecture and cognitive swarm

### Critique of the 2-agent loop
- **Correlated errors.** Same weights and similar prompts mean the Adversary shares the Mathematician's blind spots: plausible-but-false interchange of limits, misremembered theorem hypotheses, wrong constants, and uniformity errors in O-terms. The Adversary is also prompted to find gaps. That biases it toward generic objections ("incomplete", "speculative"), which matches the REFUTED samples, while it still misses subtle real errors.
- **No ground truth in the loop.** A debate between two instances of one model converges on what is rhetorically stable, not what is true.
- **Breadth over depth.** Scheduling 570 problems with about one attempt per aspect (ROUND_n ↔ RH_n) gives no dependency structure. Real progress is a graph of lemmas building toward a goal. Nothing described links a lemma to the problem it serves.
- **Adversary sees the Mathematician's rationale.** That anchors it. A blind adversary that receives only the formal statement and proof is more independent.

### Eliminating monoculture
Diversify along four axes. The first two are mandatory.

1. **Non-LLM verifiers as the primary signal.** These are independent of any model's blind spots:
   - Lean 4 for algebraic and finite steps.
   - Interval arithmetic (Arb / python-flint, mpmath) for every numerical claim: zeros of ξ, Taylor coefficients, Jensen polynomial discriminants, de Bruijn-Newman flow numerics.
   - CAS (SymPy, Sage, PARI) for identities and asymptotic expansions.
   - Counterexample search (random and adversarial numerics) for any claimed inequality.
2. **Cross-vendor LLM panel.** Use at least two or three model families as adversaries and a different family for the formalizer. Disagreement is a signal, not a failure. Escalate disagreements to tools or a human.
3. **Decomposed, specialized adversaries.** Replace the single "relentless auditor" with narrow checkers, each with a rubric: (a) quantifier and uniformity audit, (b) interchange of limits/sums/integrals (dominated convergence hypotheses), (c) citation audit ("name the theorem, the exact hypotheses, and where you verify they hold"), (d) constants and numerics, (e) circularity (does the proof use something equivalent to the claim?), (f) boundary and degenerate cases.
4. **Measure the Adversary.** Build a **calibration set**:
   - 40–60 known-correct proofs (published lemmas from the Levinson, Conrey, Montgomery and Polymath15 literature).
   - Known-flawed proofs, including *seeded errors* you inject (swap a hypothesis, drop a uniformity condition, flip an inequality).
   - Report adversary recall and false-positive rate. Do not trust NO_GAP until you know them. Re-run this whenever prompts or models change.

### Repair and backtracking protocol on GAP_FOUND
The Adversary must emit a structured flaw, not prose:

```json
{"verdict":"GAP_FOUND",
 "flaws":[{"step_id":"S3.2",
           "class":"UNJUSTIFIED_INTERCHANGE | MISSING_HYPOTHESIS | CITATION_MISMATCH | NUMERIC_ERROR | CIRCULAR | COUNTEREXAMPLE | FORMAT",
           "severity":"FATAL | REPAIRABLE | CLARIFY",
           "witness":"explicit counterexample or the specific failing inequality",
           "depends_on":["S2.1"]}]}
```

Handle each class as follows:

- **FORMAT**: the lemma is not adjudicated. Do not store it as REFUTED. Re-run generation once with a stricter parser. This alone probably removes much of the noise.
- **Triage**: a cheap router classifies flaws as local (patchable), scope-level (statement too strong), or structural (approach wrong).
- **Bounded repair loop (max 3 turns):**
  - **R1, local patch:** the Mathematician receives only the flawed step, the witness, and its dependencies, and rewrites that step. It does not regenerate the whole proof, which prevents "fix one gap, introduce two."
  - **R2, weaken the claim:** if R1 fails, strengthen hypotheses or restrict the domain (for example, restrict the support of the test function, or assume RH explicitly), and state the weaker lemma explicitly. This is a legitimate outcome, not a failure.
  - **R3, decompose:** split into sublemmas that go back into the dependency graph for independent attack.
- **Re-audit the diff only**, plus everything downstream of the changed step. Use a *different* adversary instance or model than the one that found the gap, to avoid it grading its own suggestion.
- **Progress measure:** the number of open FATAL flaws must strictly decrease, or the loop terminates. Hash flaw signatures and abort on repeats.
- **Outcomes** (replace the binary VERIFIED/REFUTED):
  `FORMAL_VERIFIED` (Lean) · `NUMERIC_CERTIFIED` (interval arithmetic) · `ADVERSARY_PASSED` (LLM-only, low trust) · `REPAIRED_WEAKER` · `REFUTED_COUNTEREXAMPLE` · `REFUTED_ASSERTED` (low trust) · `FORMAT_REJECTED` · `UNRESOLVED`.

---

## 2. Knowledge catalog and retrieval

### Evaluation
- **FTS5 BM25 is the wrong primary index for mathematics.** Lemma text is dominated by shared LaTeX tokens and boilerplate ("Let {γ_n} denote…"). Lexical matching retrieves lemmas that share vocabulary, not lemmas that share *proof technique or failure mode*. Use hybrid retrieval: BM25 over normalized statements, dense embeddings, and **structured metadata** (technique tags, objects involved, hypotheses used, status tier, dependency edges).
- **Schema deficits.** Missing fields: provenance (model, prompt hash, round), parent/child dependency edges, assumptions (does it assume RH, GRH, a Hardy-Littlewood hypothesis?), the verification evidence (tool, artifact hash), and a trust tier. Without assumptions, a conditional lemma becomes an unconditional "fact" for later rounds.
- **The 64/127 ratio is not a signal about the mathematics**, for the reasons in §0. Before any retrieval design matters, re-adjudicate: sample about 40 records from each pool, hand-grade them (or use the calibrated tool pipeline), and estimate the true proportion. Then purge or relabel, and strip reasoning leakage from stored text.
- **Dedupe and canonicalize.** "Aspect N" variants of one problem likely produce near-duplicates that inflate counts and dominate top-k retrieval.

### Conditioning on past failures without inducing pessimism
1. **Distill, don't paste.** Never inject raw refuted text. Store a *failure pattern* with scope: "Approach: bound X via Y. Fails because Z, under conditions C. Does not rule out Z′ or approach W."
2. **Weight by epistemic strength.** Only `REFUTED_COUNTEREXAMPLE` or formally refuted items go in a "do not repeat" block. `REFUTED_ASSERTED` items go in a "reported difficulties (unconfirmed)" block with explicit low confidence.
3. **Contrastive context.** Always pair top-k failures (k ≤ 3) with top-k relevant *successes and techniques that worked* on adjacent problems. Pessimism comes from one-sided context.
4. **Force differentiation, not avoidance.** Require the Mathematician to open with one line: "How this attempt differs from the known failure modes: …". It may still use a nearby technique if it explains why the failure condition doesn't apply.
5. **Include literature barriers as first-class entries** (see §4), so the model knows which obstacles are real, known, and published versus which are just earlier agent failures.
6. **Decay and re-adjudication.** Low-trust refutations expire or get re-tested by a different adversary after N rounds.

---

## 3. Lean 4 integration without deadlocks or repair loops

**Principle: gate promotion of status, not the generation turn.** The in-turn gate should only be the cheap parts.

**Tiered pipeline**
- **Tier 0 (in-turn, ≤ ~10 s):** formalize the *statement* with `sorry` and elaborate it. If the statement does not typecheck, allow **one** repair. This catches hallucinated Mathlib names and ill-typed hypotheses.
- **Tier 1 (in-turn or fast async):** compile a *skeleton*: `have`-chains mirroring Steps 1–4 with `sorry` for each leaf. This checks that the proof's *logical structure* is coherent.
- **Tier 2 (async workers):** discharge leaves with automation (`simp`, `aesop`, `nlinarith`, `polyrith`, `exact?`) and a prover model, with per-goal timeouts. Success upgrades the lemma's status. Failure leaves it at `ADVERSARY_PASSED`. It never blocks the next round.
- **Tier 3:** full proof, with `#print axioms` showing no `sorryAx`. Ban user `axiom` declarations and (initially) `native_decide`.

**Avoiding latency deadlocks**
- Run Lean as a **persistent REPL/server** (Lean REPL, Pantograph, LeanInteract) with a pre-imported Mathlib environment snapshot. Do not cold-start `import Mathlib` per call, which costs seconds to tens of seconds.
- Use a **separate worker pool and queue** from the 8-slot NIM semaphore, with hard wall-clock timeouts and memory caps. Never hold an LLM slot while waiting on Lean.
- Submit asynchronously and attach a result callback to the catalog record. The orchestrator continues.

**Avoiding syntax-repair loops**
- Cap at 2–3 repair iterations. Hash the error signature and abort on repeats or on non-decreasing error count.
- Feed back only the *first* error with local context and the goal state, not the entire log.
- Use deterministic fixes first: auto-import lists, `open` namespaces, and a name-lookup tool (`#check`, Loogle/`exact?`) to correct hallucinated identifiers.

**The real risk is misformalization.** A lemma that typechecks may state something easier than the informal claim. Mitigate with back-translation (a *different* model translates the Lean statement to English, compared with the informal claim), human review of every statement that gets promoted, and a rule that the catalog stores the Lean statement as the canonical object.

**Realistic coverage.** Mathlib has the Riemann zeta function and basic analytic number theory, but not the machinery for explicit formulae, zero-density estimates, or Levinson mollifier asymptotics. Expect Lean to cover: Jensen polynomial and Turán-type algebra, the structure of the heat-flow ODE and polynomial examples, and elementary inequalities. It will not cover the deep analytic estimates. For those, interval arithmetic plus human review is the actual gatekeeper. Say so in the status taxonomy rather than implying everything is formalizable.

---

## 4. Mathematical strategy on RH

### Fatal traps in zero repulsion and heat flow

Setup: with H_t(x) = ∫ e^{tu²}Φ(u)cos(xu)du and ∂_t H = −∂²ₓH, zeros are all real for t ≥ Λ, and RH ⇔ Λ ≤ 0. The key facts:

1. **The sign is the trap.** The Coulomb-type system dxⱼ/dt = −2Σ_{k≠j} 1/(xⱼ−xₖ) describes the *forward* flow, where real zeros repel and cannot collide. That regime is already understood (Λ ≤ 0.2 from Polymath15). Backward flow is attractive and permits collisions, with pairs leaving the real axis. "V → ∞ prevents collision" therefore points the wrong way. Your polynomial counterexample demonstrates this. (One check: with ∂_t = −∂²ₓ, H_t = x² − 2(t−a) satisfies the equation exactly, while the stated x² − (t−a)/2 does not. Verify your normalization, and put the corrected example in the catalog as a regression test.)
2. **Λ ≥ 0 is a theorem** (Rodgers–Tao, 2018). RH is therefore equivalent to Λ = 0 *exactly*. There is no slack. Any argument with a lossy estimate proving Λ ≤ ε is not progress beyond Polymath15. A proof must be sharp at t = 0, which is where repulsion-based heuristics give the least control.
3. **Under RH, backward flow necessarily produces non-real zeros for t < 0.** If the zeros at t = 0 are simple, they cannot arise from local collisions. The mechanism must be global or non-uniform in x. So an argument built on local pairwise repulsion or collision avoidance is aimed at the wrong phenomenon.
4. **The infinite-particle system is delicate.** Well-posedness, summability of Σ 1/(xⱼ−xₖ), and uniformity of the zero-density control are real analytic obstacles. Rodgers-Tao needed deep control of zero statistics to make the dynamics rigorous.
5. **Pair correlation cannot imply RH.** Montgomery's theorem *assumes* RH and holds only for restricted support (|α| < 1). Extending beyond support 1 requires Hardy-Littlewood-type input on prime pairs. GUE statistics are consistent with RH but are not an upgrade path to it.
6. **The Levinson-Conrey method has an intrinsic ceiling.** It gives a positive proportion on the line (1/3 → ≈40–41% → ≈41–42% in the literature). The barrier is mollifier length, and even the optimal length does not yield 100%. "Beating the barrier" in a single round is not a bounded task.

### Intermediate milestones with external ground truth
Order these by verifiability:

- **M0, benchmark rediscovery.** With literature withheld, can the system reproduce known results *and a checker confirms them*? Examples: Hardy's theorem (infinitely many zeros on the line), Montgomery's ≥ 2/3 simple zeros under RH, the Levinson 1/3 argument. This calibrates the whole pipeline.
- **M1, certified numerics.** Reproduce rigorously with interval arithmetic the Polymath15-style bounds on H_t (zero-free regions for t > 0, the barrier computations). The output is a certified artifact, not a claim.
- **M2, Jensen polynomial and Turán program.** Check Jensen polynomial hyperbolicity for specific degrees d and shifts n with explicit certificates (Griffin-Ono-Rolen-Zagier give a large-n result for fixed d). Targets: explicit effective thresholds, and Lean-checked algebra for the degree-2, 3, 4 cases. This has real checkable content.
- **M3, formalize known infrastructure in Lean:** the Hadamard product of ξ, the heat-flow ODE for polynomials, and the Csordas-Smith-Varga type results on simple zeros and Λ.
- **M4, conditional and explicit-constants work:** explicit zero-density or zero-free-region constants with fully tracked dependencies, and implications of Λ-bounds and zero spacing. Bounded, publishable if correct, and mechanically checkable.
- **M5, analogue testbeds.** Function-field RH (Weil/Deligne proofs exist) and toy models (random matrix and polynomial families). Test whether the pipeline can produce *known-true* conclusions and reject *known-false* ones.
- **M6 (only after the above, with human experts):** original sharpening in the Levinson-Conrey framework, such as small improvements to the proportion, as a reviewed paper rather than a catalog entry.

Pre-register success criteria for each milestone. Never route a result through an "RH-resolution" framing, because the prior that an LLM swarm resolves RH is vanishingly small and the framing corrupts the reward signal.

---

## 5. Top 3 highest-leverage actions (execute now)

### 1. Repair the truth layer before running another round
- Root-cause the prompt-routing and role-confusion bug (Adversary text appearing in Mathematician records, "The user asks me to…").
- Enforce output contracts with a **parser and structured output**, not a prompt request. Strip the reasoning channel. Reject non-conforming outputs as `FORMAT_REJECTED` and never store them as REFUTED.
- Freeze the catalog. Re-adjudicate a stratified sample of both pools. Relabel everything to the new status taxonomy (§1). Expect `VERIFIED` to collapse to `ADVERSARY_PASSED` or `FORMAT_REJECTED` for most records.
- Stand up the **seeded-error calibration set** so every future "NO_GAP" carries a measured recall.

### 2. Make external verifiers authoritative, and add the repair loop
- Add the non-LLM stack (interval arithmetic, CAS, counterexample search) and the tiered, async Lean pipeline (§3). Separate worker pool, persistent REPL, capped repair.
- Replace the single Adversary with decomposed specialist auditors from a different vendor, and implement the structured-flaw, 3-turn R1/R2/R3 repair protocol with diff-only re-audit and a monotone progress measure.
- Promote status only on tool evidence. LLM-only agreement is capped at low trust.

### 3. Re-scope the mathematics to a milestone DAG, and formally retire the backward-flow hypothesis
- Record the "Coulomb repulsion prevents collision in backward flow" hypothesis as `REFUTED_COUNTEREXAMPLE`, with the corrected polynomial example, the Λ ≥ 0 theorem, and the forward/backward sign distinction, so no later agent revives it.
- Replace the 570-problem breadth schedule with a dependency graph of lemmas tied to milestones M0–M5. Every lemma must declare which target it serves and which assumptions it carries (conditional on RH or not).
- Begin with M0/M1/M2, where the verifiers can actually say yes or no. Measure progress as certified artifacts per week and adversary calibration, not rounds completed or tokens generated.

---

**Bottom line.** The infrastructure is stable but the epistemics are not. The system currently has no mechanism that distinguishes a proof from a well-formatted non-proof, and the catalog built on those verdicts is likely to mislead later rounds. Fix the labels, put independent verifiers in charge, and aim at checkable milestones. That is the only path on which Reinmann could generate a result a mathematician would trust.