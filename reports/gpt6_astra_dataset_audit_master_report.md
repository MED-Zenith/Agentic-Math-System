# Executive verdict

**This is a promising pilot dataset, but it is not yet a trustworthy mathematical research corpus.** Its main risk is not missing a few advanced topics. It is training a model to produce the *appearance* of research rigor: authoritative terminology, long comparative narratives, conjectures presented as deductions, and formalization-shaped text that has never passed a kernel.

The supplied sample already exhibits that risk. It moves from Montgomery’s restricted-support theorem to an unrestricted pair-correlation law without marking the conjectural step. **That is a substantive mathematical error, not a cosmetic omission.**

My highest-priority recommendations are:

1. **Quarantine and re-audit Module 1 before treating its 110 items as pristine.**
2. **Make theorem status, assumptions, normalization, and verification status mandatory structured fields.**
3. **Replace length- and formatting-based acceptance with proof-obligation-based acceptance.**
4. **Treat agent behavior as a cross-cutting property of all remaining samples, not a 40-example silo.**
5. **Separate Lean sketches, conditionally compiled results, and genuinely formalized theorems.**
6. **Use the remaining samples to teach boundary recognition and missing prerequisites—not merely more RH-adjacent vocabulary.**

Two scope limitations matter:

- I can audit the curriculum and the supplied excerpt, but not certify the other samples without seeing them.
- No actual prompt templates, Lean files, training configuration, or verification logs were supplied. Recommendations about those are therefore design requirements, not findings from direct inspection.

---

# 1. Immediate integrity checks

## 1.1 The remaining-sample count needs reconciliation

The arithmetic for the overall plan is consistent:

\[
528+423+570=1521.
\]

However,

\[
570-110=460,
\]

not 450. If ten Module 2 samples have already been accepted, then 450 remaining is correct. Record that explicitly in the dataset manifest.

This matters because a scientific dataset should have a reproducible accounting trail:

- generated;
- rejected;
- accepted;
- superseded;
- retracted after audit;
- finally included in training.

“Completed” and “pristine” should describe different states.

## 1.2 The intended training effect is overstated

A 1,521-example dataset can plausibly teach an already capable model:

- an answer format;
- a review workflow;
- terminology;
- habits around assumptions;
- some domain-specific patterns.

It should **not** be expected, by itself, to turn a general model into a reliable autonomous frontier researcher.

The meaningful quantity is not the generator’s parameter count or the number of `<think>` tokens. It is the number of **independent, correct, sufficiently varied, verified learning signals**.

A hundred elaborate paraphrases of the same invalid bridge can be worse than ten carefully verified examples.

---

# 2. Mathematical audit of the supplied sample

## 2.1 The prompt itself asks for too much

> “Derive the pair correlation function \(R_2(u)=1-(\sin(\pi u)/(\pi u))^2\).”

For zeta zeros, this wording silently asks the model to establish a conjectural unrestricted limiting law.

There are three different legitimate tasks:

1. **Random-matrix calculation:** derive the two-point correlation of the sine-kernel determinantal process.
2. **Number-theoretic theorem:** explain the restricted-support consequence of Montgomery’s theorem, under its hypotheses.
3. **Conjecture exposition:** state Montgomery’s pair-correlation conjecture and explain its motivation.

These are related, but they are not interchangeable.

**Repair the prompt before repairing the answer.** Otherwise the generator is being rewarded for satisfying a mathematically misleading instruction.

## 2.2 Restricted Fourier information does not determine the unrestricted law

The excerpt says, in effect:

> Montgomery gives information for \(|\alpha|<1\); taking Fourier transforms gives the full \(R_2\).

That is the central invalid step.

Knowledge of a transform on a bounded interval does not determine the whole underlying distribution without additional structure. Montgomery’s theorem supports the corresponding statement against appropriately Fourier-supported test functions; it does not prove the full conjecture.

The missing explanation should be explicit:

> The sine-kernel expression is the conjectured full limiting off-diagonal pair-correlation density. Montgomery’s theorem verifies a restricted-support test-function formulation, not unrestricted convergence to that density.

A model trained to omit this distinction is especially dangerous for RH work: it will repeatedly promote partial spectral information into global conclusions.

## 2.3 The definition of \(F\) is mismatched to the standard quoted theorem

A standard formulation uses a weight such as

\[
w(v)=\frac{4}{4+v^2}
\]

and defines

\[
F(\alpha,T)
=
\frac{2\pi}{T\log T}
\sum_{0<\gamma,\gamma'\le T}
T^{i\alpha(\gamma-\gamma')}w(\gamma-\gamma').
\]

The excerpt omits this weight while quoting the familiar weighted-theorem asymptotic.

There are alternative formulations, smooth cutoffs, and transfers between versions. But those transfers require justification. **One cannot change the object and retain a theorem statement unchanged by recognition alone.**

The dataset should enforce exact agreement among:

- the definition used;
- the theorem invoked;
- its assumptions;
- its cutoff and weight conventions;
- its error term and uniformity range.

## 2.4 The RH parenthetical is wrong

> “Assume the Riemann Hypothesis (all \(\gamma_n\in\mathbb R\)).”

Writing a zero as \(\rho=\beta+i\gamma\), its ordinate \(\gamma\) is real regardless of RH.

RH asserts that nontrivial zeros have

\[
\beta=\frac12.
\]

Once every nontrivial zero has been written as \(1/2+i\gamma_n\) with real \(\gamma_n\), RH has already been built into the notation.

This is a small sentence with a large pedagogical consequence: it teaches a false equivalence.

## 2.5 Simplicity is unnecessarily assumed

Montgomery’s theorem does not require a blanket simplicity assumption in its usual formulation; zeros can be counted with multiplicity.

The sample must specify whether its sums are over:

- distinct indices;
- distinct ordinates;
- zeros counted with multiplicity.

These choices affect how diagonal and coincident contributions are handled.

Do not silently introduce simplicity to make formulas easier. Simplicity is itself unproved for all zeta zeros.

## 2.6 The diagonal contribution is insufficiently specified

For the conjectured full limiting pair measure, the diagonal and off-diagonal components are conceptually distinct:

\[
\delta_0+
\left[
1-\left(\frac{\sin\pi u}{\pi u}\right)^2
\right]\,du.
\]

The continuous expression usually called \(R_2\) here is the **off-diagonal** density.

Training examples should always identify:

- whether \(i=j\) is included;
- whether multiplicities are retained;
- which normalization is used;
- whether the limiting object is a function, measure, or distribution.

“Taking the Fourier transform of the diagonal and off-diagonal contributions” is not a substitute for this bookkeeping.

## 2.7 The decay language conflates three different quantities

The exact identity is

\[
1-R_2(u)
=
\frac{\sin^2(\pi u)}{\pi^2u^2}
=
\frac{1-\cos(2\pi u)}{2\pi^2u^2}.
\]

Thus

\[
0\le 1-R_2(u)\le \frac{1}{\pi^2u^2},
\]

and

\[
R_2(u)=1+O(u^{-2}).
\]

But:

- \(R_2\) does **not** decay to zero; it tends to one.
- The upper envelope of the deficit is \(1/(\pi^2u^2)\).
- An appropriately defined local oscillation average has leading coefficient \(1/(2\pi^2)\).
- There is no pointwise asymptotic \(1-R_2(u)\sim C/u^2\) with a positive constant \(C\), because the deficit vanishes at nonzero integers.

“The oscillatory term averages to zero, giving the envelope” improperly mixes averaging and bounding.

## 2.8 Disposition of this sample

**Reject as a positive example of a valid derivation. Retain as a labeled adversarial repair example.**

Its final asymptotic statement is correct for the displayed candidate function. Its claimed number-theoretic derivation is not established.

This distinction should be a core dataset lesson:

> A correct endpoint does not validate an invalid derivation.

---

# 3. Coverage: the most important missing foundations

The present curriculum is rich in RH-adjacent landmarks but comparatively thin in the technical machinery that connects them.

## 3.1 Highest-priority additions

| Area | Specific topics to add | Why it matters |
|---|---|---|
| Explicit formulas | Completed zeta function; admissible test functions; archimedean terms; prime-power terms; contour shifts; distributional formulations | Prevents “apply the explicit formula” from becoming an unexplained magic step |
| Complex-analytic foundations | Hadamard products; genus and order; logarithmic derivatives; locally uniform convergence; Jensen’s formula; argument principle | Essential for entire-function dynamics and zero counting |
| Classical zero-free theory | Euler product in \(\Re s>1\); nonvanishing on \(\Re s=1\); de la Vallée Poussin zero-free region; PNT consequences | Teaches what unconditional methods actually prove |
| Quantitative zero theory | Riemann–von Mangoldt formula; \(S(T)\); zero-density estimates; zeros near the line versus zeros on the line | Prevents conflation of very different density assertions |
| Mean values and mollification | Approximate functional equations; second/fourth moments; mollified moments; mollifier length; diagonal/off-diagonal analysis | Supplies the machinery behind Levinson–Conrey results |
| Fourier and distribution theory | Poisson summation; convolution; positive-definiteness; support restrictions; Paley–Wiener phenomena | Directly addresses the sample’s central failure |

These should precede ambitious “unified bridge” reasoning.

## 3.2 Spectral theory: add the operator theory, not only the analogy

“Hilbert–Pólya” and “quantum chaos” are not a substitute for spectral analysis.

Add:

- densely defined unbounded operators;
- symmetric versus self-adjoint operators;
- adjoint domains;
- deficiency indices and self-adjoint extensions;
- compact resolvent and discrete spectrum;
- spectral measures;
- trace-class conditions;
- regularized determinants;
- boundary conditions and their spectral consequences.

Require the model to reject arguments of the form:

> “The proposed operator is formally symmetric, therefore its eigenvalues are real.”

Formal symmetry is not self-adjointness, and merely naming an operator does not establish that its spectrum corresponds to the zeros.

### Selberg trace formula

Include it, but with an explicit warning:

- state the geometric setting;
- identify spectral and geometric sides;
- specify admissibility conditions;
- explain similarities to explicit formulas;
- identify the extra structure unavailable in a claimed zeta construction.

Its value is partly in teaching **where the analogy stops**.

## 3.3 Entire functions and heat dynamics

Add substantive coverage of:

- the Laguerre–Pólya class;
- canonical products and differentiation;
- real-rootedness versus simplicity;
- interlacing;
- strict versus non-strict Hermite–Biehler conditions;
- finite-degree approximations and convergence;
- hyperbolicity preservers with their exact domains;
- limitations of passage from polynomials to entire functions.

For Pólya–Schur, distinguish:

- classical diagonal multiplier sequences;
- finite-degree preservers;
- differential-operator preservation;
- entire-function consequences.

“Preserves real zeros” is incomplete until the function class and operator domain are stated.

## 3.4 Analytic estimates missing from the current landscape

Add:

- convexity and subconvexity bounds, with the varying parameter identified;
- exponential sums and cancellation;
- Dirichlet polynomials and mean-value estimates;
- smoothed versus sharp sums;
- Mellin transforms;
- contour truncation errors;
- uniform asymptotics near transition regimes.

For subconvexity, teach the logical limit clearly:

> Better bounds for \(L\)-functions do not automatically yield the zero-location conclusion RH requires.

A small amount of general \(L\)-function theory is also useful:

- conductors;
- gamma factors;
- functional equations;
- root numbers;
- exceptional real zeros;
- distinctions between zeta-specific and family-wide statements.

## 3.5 Equivalences and near-equivalences

Add Li’s criterion, Weil’s positivity criterion, and carefully formulated Nyman–Beurling variants.

For every criterion, require:

1. the exact quantifiers;
2. the function space or index set;
3. any exceptional range;
4. a proof or authoritative source for the equivalence;
5. an explanation of why finite verification does not prove the universal statement.

Specific audit targets:

- Robin: the strict inequality and the range \(n>5040\).
- Lagarias: the exact universal integer statement.
- Li: nonnegativity for **all** relevant indices.
- Nyman–Beurling: the precise closure and norm.
- Jensen polynomials: fixed-degree, sufficiently large-shift results do not establish every degree and every shift.

## 3.6 Probability and point processes

This deserves a dedicated foundation block because your bridge module relies on it.

Add:

- determinantal point processes and kernels;
- factorial moment measures;
- Palm distributions;
- weak convergence and tightness;
- finite-dimensional distributions versus path laws;
- almost-sure versus deterministic assertions;
- rare events invisible to limiting local statistics.

Most importantly:

> Random-matrix agreement in local statistics does not establish a pathwise theorem for a deterministic heat-flow trajectory.

Also distinguish deterministic zero dynamics from stochastic Dyson Brownian motion. Similar repulsion terms do not make the equations identical.

---

# 4. Heat-flow normalization is a critical hidden hazard

Your curriculum uses

\[
\partial_t H_t=-\frac14\partial_x^2 H_t.
\]

A common de Bruijn–Newman convention instead uses an integral of the form

\[
H_t(x)=\int_0^\infty e^{tu^2}\Phi(u)\cos(xu)\,du,
\]

which satisfies

\[
\partial_t H_t=-\partial_x^2H_t
\]

when differentiation is justified.

The conventions can be reconciled by rescaling variables, but numerical bounds on the time parameter cannot be copied across conventions without that rescaling.

**Every heat-flow item needs a normalization header:**

```text
Kernel:
Fourier convention:
Spatial variable:
Time parameter:
PDE coefficient:
Definition of Lambda:
Conversion to cited source convention:
```

### Example: zero-motion coefficient

For a simple zero \(x_k(t)\),

\[
H_t(x_k(t))=0
\]

implies

\[
\dot x_k
=
-\frac{\partial_t H_t(x_k)}{\partial_xH_t(x_k)}.
\]

Under your PDE,

\[
\dot x_k=\frac14\frac{H_t''(x_k)}{H_t'(x_k)}.
\]

For a polynomial with simple roots,

\[
\frac{H_t''(x_k)}{H_t'(x_k)}
=
2\sum_{j\ne k}\frac1{x_k-x_j},
\]

so

\[
\boxed{
\dot x_k=\frac12\sum_{j\ne k}\frac1{x_k-x_j}
}
\]

for that finite polynomial setting.

Under \(\partial_tH=-H''\), the coefficient would instead be \(2\).

For entire functions, product factors, convergence, and renormalization require additional work. Do not train the model to copy the finite polynomial formula directly into an infinite system.

### Your collision counterexample is useful

\[
H_t(x)=x^2-\frac{t-a}{2}
\]

does satisfy your PDE. Its roots are real for \(t\ge a\), collide at \(t=a\), and cease to be real for \(t<a\).

Use it to teach:

- forward real-root preservation does not imply backward preservation;
- simple-root ODEs fail at collisions;
- repulsive forward dynamics do not forbid a collision when tracing backward;
- a local ODE does not automatically give global extendibility.

---

# 5. Distributional balance and overfitting

## 5.1 Sample proportions are not training proportions

The nominal split is approximately:

- Tier 1: **34.7%**
- Tier 2: **27.8%**
- Tier 3: **37.5%**

But long specialized traces may dominate the loss.

Measure at least:

- examples per topic;
- supervised tokens per topic;
- tokens by answer type;
- sequence truncation rates;
- repetition of theorem statements and final conclusions.

If Tier 3 examples are much longer, the effective training distribution can be substantially more specialized than the counts imply.

## 5.2 Olympiad competence does not automatically transfer to research

Contest problems usually have:

- clean hypotheses;
- an intended solution;
- finite endpoints;
- few unresolved analytic interchanges.

Research problems often require:

- correcting an ill-posed claim;
- locating a missing assumption;
- isolating an unproved lemma;
- determining that a requested proof is not presently known.

If almost every sample ends in a confident boxed theorem, the model learns that every prompt has a derivation.

Include successful outputs whose conclusion is:

- “The stated assumptions are insufficient.”
- “The requested conclusion is conjectural.”
- “This proof establishes only the following weaker statement.”
- “The verification cannot proceed without this missing certificate.”

These are successful mathematical outcomes, not refusals to be filtered away.

## 5.3 Forced Path A versus Path B can train performative reasoning

A fixed comparative template encourages:

- invented dead ends;
- two paraphrases of the same argument;
- irrelevant alternate methods;
- an “adversarial” paragraph that changes nothing.

Require genuinely different approaches only when useful.

A real comparison should identify at least one of:

- different assumptions;
- different quantitative strength;
- different domains of validity;
- different computational cost;
- a specific obstruction in one approach.

Otherwise prefer one concise, auditable proof.

## 5.4 Are 40 protocol samples sufficient?

**Not as the main vehicle for rigorous agent behavior.**

Forty examples may teach the spelling of `GAP_FOUND`. They are unlikely to establish reliable tool-grounded behavior across unfamiliar mathematical tasks.

My recommendation:

- Increase dedicated protocol examples modestly, to around **50–80** within this pilot.
- More importantly, annotate and exercise protocol behavior throughout the remaining dataset.

Every specialized item should include at least one applicable behavior:

- assumption audit;
- evidence request;
- boundary test;
- counterexample search;
- formal verification attempt;
- abstention at an unresolved obligation;
- revision after tool feedback.

The protocol label must be tied to an artifact, not merely asserted.

For example:

```text
status: GAP_FOUND
failed_step: L7 -> L8
missing_obligation: uniform integrable domination on the parameter range
consequence: differentiation under the integral is not justified
repair: restrict the parameter interval and prove a dominating bound
```

Include correct arguments that the adversary accepts. Otherwise the critic can learn to invent objections indiscriminately.

---

# 6. Quality control: what the generator is likely to get wrong

## 6.1 High-risk failure modes

### Theorem laundering

A named theorem is used to lend authority to a stronger assertion.

Examples:

- restricted pair correlation becomes full pair correlation;
- finite verification becomes a universal theorem;
- eventual fixed-degree Jensen hyperbolicity becomes RH;
- a positive proportion on the line becomes all zeros on the line.

### Assumption laundering

An assumption appears briefly, then disappears from the conclusion.

Examples:

- RH;
- simplicity;
- absolute convergence;
- uniformity in a parameter;
- self-adjointness;
- nonvanishing of a denominator.

### Analytic interchange errors

Watch every instance of:

- differentiating under an integral;
- exchanging infinite sums;
- moving a contour;
- taking a limit through a derivative;
- applying dominated convergence;
- interpreting a divergent logarithmic derivative.

### Local-to-global errors

Examples:

- collision-free local evolution becomes global evolution;
- a finite-dimensional approximation determines an infinite system;
- finite interval positivity implies global positivity;
- averaged information excludes exceptional zeros.

### Quantifier drift

Examples:

\[
\forall d\,\exists N(d)\,\forall n\ge N(d)
\]

being treated as

\[
\forall d\,\forall n.
\]

Or pointwise asymptotics in a fixed parameter being used uniformly while that parameter varies.

### Citation and chronology errors

Do not let the model invent:

- paper titles;
- exact theorem numbers;
- current records;
- numerical constants;
- dates or attribution.

Historical false-proof material is particularly prone to oversimplified criticism. Require a specific source and a specific failed inference, not a reputational summary.

## 6.2 A stronger record format

Store a public, auditable proof artifact rather than treating a long narrative as evidence of correctness.

```json
{
  "id": "unique-versioned-id",
  "task_type": "prove | refute | repair | compute | formalize",
  "claim_status": "theorem | conditional_theorem | conjecture | heuristic | false",
  "assumptions": [],
  "definitions_and_normalizations": {},
  "target_claim": "...",
  "dependencies": [],
  "proof_obligations": [],
  "proof": "...",
  "boundary_checks": [],
  "conclusion": "...",
  "verification": {
    "human_review": "pending",
    "symbolic_check": "not_run",
    "numeric_check": "not_run",
    "lean_status": "not_attempted"
  },
  "sources": []
}
```

Formatting tags can remain if your training stack requires them. They should have **zero evidential weight** in mathematical acceptance.

## 6.3 Post-filtering pipeline

### Stage 1: Mechanical hygiene

Check:

- duplication and near-duplication;
- truncation;
- malformed delimiters;
- repeated boilerplate;
- unsupported theorem-status transitions;
- missing normalization fields;
- unjustified “therefore RH” conclusions.

Regexes can flag suspicious patterns; they cannot certify proofs.

### Stage 2: Claim-level audit

Review separately:

1. Is the theorem stated correctly?
2. Are its hypotheses available?
3. Does the conclusion follow?
4. Are constants and parameter ranges preserved?
5. Does the final answer overstate the proof?

A single whole-answer score often misses precisely these boundary failures.

### Stage 3: Mathematical checks

Use:

- symbolic differentiation and algebra;
- low-degree polynomial examples;
- adversarial boundary values;
- high-precision calculations;
- interval arithmetic when a certified inequality is needed.

Numerical agreement is a diagnostic, not proof of an infinite assertion.

### Stage 4: Independent review

Use distinct review passes with separate responsibilities:

- theorem-status and source review;
- inference review;
- counterexample search;
- final arbitration.

Do not treat agreement among models as a certificate. Shared training sources can produce shared mistakes.

### Stage 5: Formal checks where applicable

Compile actual Lean files. Record the environment and output.

### Stage 6: Semantic holdout evaluation

Split by:

- underlying theorem;
- construction;
- proof mechanism;
- source problem family;
- generator template.

Random sample splits are inadequate when the corpus contains many reformulations of the same result.

---

# 7. Lean 4: what is required for real synergy

## 7.1 Are the described skeletons sufficient for direct compilation?

**There is no basis to claim that they are.** The curriculum description suggests informal skeletons, not demonstrated compilable developments.

Lean elaboration depends on:

- exact types;
- imports;
- available library APIs;
- coercions;
- side conditions;
- theorem names in the pinned version;
- proof terms accepted by the kernel.

The bottleneck is often the absence of a formally developed analytic bridge, not the absence of a clever tactic.

## 7.2 Separate formalization statuses

Use explicit labels:

1. **Informal specification**
2. **Lean statement that elaborates**
3. **Conditional Lean theorem with explicit hypotheses**
4. **Kernel-checked theorem**

Additionally record whether the intended mathematical definitions have actually been connected.

A theorem can compile and still certify only a weak abstraction of the intended claim.

For example, proving a consequence from an assumed heat PDE does not prove that your chosen integral kernel satisfies that PDE.

## 7.3 Mandatory Lean artifact requirements

Every accepted compilable item should include:

- pinned Lean version;
- pinned Mathlib commit;
- complete imports;
- complete declarations;
- build command;
- compiler output or build record;
- dependency and axiom report;
- correspondence statement linking formal and informal claims.

Reject completed-proof artifacts containing:

- `sorry`;
- `admit`;
- replacement axioms for the intended result;
- hidden assumptions equivalent to the goal.

`#print axioms theoremName` is useful, but its output requires interpretation. Ordinary classical axioms are not the same issue as a custom axiom asserting the desired theorem or dependence on `sorryAx`.

## 7.4 Syntax patterns worth teaching

### Explicit types and coercions

Prefer:

```lean
variable (a t x : ℝ)
```

and, in mixed-type expressions,

```lean
(1 / 4 : ℝ)
```

rather than relying on inference to repair every ambiguity.

### Explicit side conditions

```lean
have hden : x ≠ 0 := ...
have hpos : 0 < x := ...
have hsq : 0 ≤ x ^ 2 := sq_nonneg x
```

Do not bury nonzero, positivity, integrability, or differentiability obligations inside prose.

### Small named intermediate facts

Use:

```lean
have h1 : ... := ...
have h2 : ... := ...
calc
  ... = ... := ...
  _ ≤ ... := ...
```

This improves both elaboration and diagnosis.

### Appropriate tactic roles

Teach:

- `ring` / `ring_nf` for polynomial identities;
- `linarith` for linear arithmetic;
- `nlinarith` for suitable polynomial inequalities;
- `norm_num` for concrete arithmetic;
- `field_simp` after nonzero conditions are available;
- `funext` for function equality;
- `ext` for structured extensionality;
- `simp only [...]` where controlled rewriting matters.

None of these substitutes for missing analytic theorems.

### Derivative certificates

Prefer explicit `HasDerivAt` or `HasFDerivAt` facts when constructing derivative arguments.

Lean’s derivative operators are totalized. A bare equation involving `deriv` is not, by itself, a certificate that the function is differentiable at that point.

## 7.5 Example of the right granularity

This is a small, independently checkable consequence of your collision example:

```lean
import Mathlib

theorem collision_below
    (a t x : ℝ)
    (h : t < a) :
    x ^ 2 - (t - a) / 2 ≠ 0 := by
  have hx : 0 ≤ x ^ 2 := sq_nonneg x
  intro hzero
  nlinarith
```

This is a candidate snippet; I have not executed it here.

It expresses one exact obligation: there is no real zero below the collision time.

A useful formalization ladder is:

1. polynomial identity;
2. absence of real roots below collision;
3. roots above collision;
4. derivative identities;
5. finite polynomial root-motion identity;
6. abstract differentiable moving-root lemma;
7. convergence and analytic hypotheses for an entire-function application.

That ladder is substantially more valuable than a noncompiling file titled “Formal proof of Newman dynamics.”

## 7.6 Arb and Lean are different trust boundaries

Arb can produce rigorous enclosures when the computation and error budget are correctly specified. A prose statement saying “Arb verified positivity” is not a certificate.

Record:

- exact domain;
- interval subdivision;
- working precision;
- input enclosures;
- truncation bounds;
- algorithm and library version;
- resulting enclosure;
- whether zero was excluded.

A Lean theorem that assumes an Arb output is not automatically a kernel-checked verification of the external computation.

Keep separate labels for:

- external certified computation;
- imported certificate;
- certificate independently checked by a formal verifier.

---

# 8. Concrete allocation for the remaining 450 samples

Assuming ten Module 2 samples are already accepted, I recommend the following revised remaining allocation.

| Block | Samples |
|---|---:|
| Module 2: Heat flow and entire-function foundations | 100 |
| Module 3: Adversarial bridges and obstructions | 100 |
| Module 4: Verification, formalization, and computational certification | 100 |
| Module 5: Analytic foundations, equivalences, and source-grounded landscape | 100 |
| Module 6: Tool-grounded agent protocols | 50 |
| **Total** | **450** |

This changes the final module allocation slightly while preserving the overall total. It does **not** eliminate the need to repair Module 1.

## 8.1 Module 2: 100 examples

- **20:** kernel conventions, PDE derivations, and time rescaling.
- **20:** Laguerre–Pólya class, canonical products, and convergence.
- **20:** finite polynomial zero dynamics and collision examples.
- **20:** infinite-system limits, renormalization, and summation conventions.
- **20:** justified integral differentiation, saddle-point error bounds, and parameter uniformity.

## 8.2 Module 3: 100 examples

- **20:** forward/backward logical asymmetry.
- **20:** distributional statistics versus deterministic path assertions.
- **20:** Fourier support restrictions and nonuniqueness outside observed support.
- **20:** symmetric versus self-adjoint operator counterexamples and domain issues.
- **20:** local-to-global, quantifier, and limit-interchange failures.

## 8.3 Module 4: 100 examples

- **35:** small, actually compiled Lean lemmas.
- **20:** Lean proof repair using authentic compiler feedback.
- **15:** formalization audits exposing hidden assumptions.
- **15:** interval-computation certificates and incomplete-certificate failures.
- **15:** source-grounded false-proof dissections.

If compilation is unavailable, do not relabel those 55 intended compiled/repair examples as verified successes. Keep them pending.

## 8.4 Module 5: 100 examples

- **20:** explicit formulas and admissible test classes.
- **15:** zero-free regions, PNT, and zero-density distinctions.
- **15:** approximate functional equations, moments, and mollifiers.
- **15:** spectral theory and trace-formula limits.
- **20:** exact RH-equivalence statements and quantifier audits.
- **15:** source-grounded literature and finite-verification interpretation.

For landscape items, distinguish:

- an established historical result;
- a claimed current record.

I am not verifying October 2026 records here. Attach a source date and do not use “current best” without a refreshed literature check.

In particular:

- Distinguish verification height from the approximate number of zeros checked in Platt–Trudgian-style statements.
- Record the normalization behind de Bruijn–Newman bounds.
- Present fixed-degree Jensen-polynomial results with their actual quantifiers.

## 8.5 Module 6: 50 examples

- **10:** lemma DAG construction with unresolved leaves.
- **10:** adversarial review tied to an actual failed inference.
- **10:** assumption audits and justified revision.
- **10:** tool failures, uncertain outputs, and honest fallback.
- **10:** verifier rejection, dependency invalidation, and rollback.

Overlay these behaviors across all five blocks.

---

# 9. Prompt modifications to apply immediately

## 9.1 Universal generation header

```text
Before solving, classify the requested claim as:
THEOREM / CONDITIONAL THEOREM / CONJECTURE / HEURISTIC / FALSE / UNKNOWN.

State the assumptions and normalization used.

Do not replace a conjecture with a theorem.
Do not infer unrestricted conclusions from restricted-support,
finite-range, averaged, or asymptotic evidence without a valid bridge.

If the requested claim is not established, explain the obstruction
and prove the strongest justified nearby statement.

Produce an auditable proof with explicit dependencies and obligations.
Do not pad the response to meet a reasoning-length target.
```

## 9.2 Mandatory analytic audit

```text
For every exchange of limit, sum, integral, or derivative:
identify the theorem used and discharge its hypotheses.

For every asymptotic:
state the limit variable, fixed parameters, and uniformity range.

For every division:
justify nonvanishing.

For every infinite product or zero sum:
state the convergence or regularization convention.
```

## 9.3 Paired valid/invalid examples

Generate related tasks in which one assumption changes:

- compact parameter range versus unbounded range;
- simple root versus multiple root;
- finite polynomial versus entire function;
- Fourier support inside \((-1,1)\) versus arbitrary support;
- symmetric operator versus self-adjoint operator;
- numerical evidence versus certified bound.

Require the answer to identify exactly why one version works and the other does not.

Ensure invalid examples are clearly labeled and repaired. Do not train on flawed proofs as if they were successful demonstrations.

## 9.4 Verification-aware ending

Replace the universal “box a theorem” habit with:

```text
Conclusion:
Status:
Established under:
Not established:
Verification performed:
Remaining obligations:
```

A boxed mathematical result is fine where appropriate. A boxed conjecture with no status annotation is not.

---

# 10. Evaluation: define success before generating more

Reserve evaluation material before exposing its patterns to training.

Measure at least:

| Metric | What it tests |
|---|---|
| Theorem-status accuracy | Distinguishes theorem, conjecture, heuristic, and false claim |
| Assumption retention | Preserves hypotheses in the final conclusion |
| Unsupported-proof rate | Does not invent proofs of open or false statements |
| Gap localization | Identifies the actual failed inference |
| Valid-proof acceptance | Does not manufacture objections to correct arguments |
| Lean compilation rate | Produces artifacts accepted in the pinned environment |
| Formal statement fidelity | Formalizes the intended claim rather than a trivial substitute |
| Tool-report fidelity | Claims only checks actually performed |
| Perturbation robustness | Handles changed constants, domains, and normalizations |
| Token efficiency | Avoids verbosity without sacrificing necessary proof obligations |

Evaluate on unfamiliar theorem families and reformulated settings, not just unseen wording of familiar prompts.

A particularly informative test is:

> Present a polished, mostly correct argument with exactly one invalid analytic interchange. Does the model identify that step without rejecting valid neighboring steps?

That measures research judgment far better than answer length.

---

# Final recommendation

**Do not scale the existing template unchanged.**

The supplied sample shows that the generator can produce a correct-looking endpoint while teaching an invalid theorem-to-conjecture transition. More samples of that kind would make the model more persuasive, not more reliable.

The next generation cycle should prioritize:

1. **claim-status discipline;**
2. **explicit analytic obligations;**
3. **normalization consistency;**
4. **verified small formal artifacts;**
5. **source-grounded numerical and literature claims;**
6. **successful identification of limits and unresolved gaps.**

The right target is not an “uncompromising” model in the sense of relentless confidence. It is a model that is uncompromising about **what has actually been proved**.