# Project REINMANN: Strategic Scientific Review

## Executive verdict

**REINMANN could become a useful mathematical research and verification system. Its current proposed proof of RH is invalid, and training the system to endorse that proof would undermine the project.**

The central problem is not an obscure technical gap. It is a **reversal of the direction in which repulsive zero dynamics prevent collisions**. A logarithmic interaction can prevent collisions in forward time while permitting them in finite backward time. That is precisely the direction relevant to decreasing the de Bruijn–Newman parameter.

Three conclusions should govern the project:

1. **Reject the unified bridge as an established argument.** Preserve it as an adversarial case study, with explicit counterexamples and corrected statements.
2. **Make epistemic rigor a property of the whole system—not a presumed property of a fine-tuned model.** Provenance, executable checks, counterexample search, and formal dependency auditing matter more than impressive reasoning traces.
3. **Target bounded, independently valuable mathematical results before autonomous RH research.** A system that reliably discovers and formalizes modest new lemmas would already be a serious achievement.

| Component | Assessment |
|---|---|
| Autonomous exploration with adversarial review | Worth pursuing |
| Present GUE–Coulomb-barrier proof of RH | Invalid |
| 1,521-example fine-tuning curriculum | Potential behavioral adaptation, not a research-capability foundation |
| 27B model as conjecturer and tool user | Plausible, subject to evaluation |
| Ternary deployment as a trusted analytical reasoner | Unestablished; requires careful ablation |
| Lean-backed verification | Essential, but only as strong as the formal statement and audited dependencies |
| Five-agent review protocol | Useful organization; not five independent sources of evidence |

---

# 1. Mathematical viability

## 1.1 Montgomery’s theorem is not unconditional full GUE

The blueprint conflates several distinct claims:

- Montgomery’s proved pair-correlation results;
- the full pair-correlation conjecture;
- convergence to the sine-kernel determinantal point process;
- nearest-neighbor spacing asymptotics;
- deterministic bounds on every individual zero gap.

These are not interchangeable.

In its classical formulation, Montgomery’s pair-correlation theorem assumes RH and establishes information for a restricted class of test functions, associated with restricted Fourier support. The full formula
\[
R_2(u)=1-\left(\frac{\sin \pi u}{\pi u}\right)^2
\]
is not an unconditional theorem about the zeta zeros.

There are unconditional results concerning zero correlations and related quantities, but they do not justify the blueprint’s premise of **“unconditional GUE level repulsion.”**

**Any argument that imports a theorem whose hypotheses include RH into a proof of RH must expose that dependency immediately.**

### Pair correlation versus nearest-neighbor probability

The local expansion
\[
R_2(u)=\frac{\pi^2}{3}u^2+O(u^4)
\]
is correct.

For a stationary, unit-intensity point process, under the Palm distribution conditioned on a point at the origin,
\[
\mathbb E^0 N(0,\varepsilon]
=\int_0^\varepsilon R_2(u)\,du
=\frac{\pi^2}{9}\varepsilon^3+O(\varepsilon^5).
\]

But this is an **expected count**, not automatically the probability of a nearest-neighbor event. One always has
\[
\mathbb P^0(S\le\varepsilon)
=\mathbb P^0(N(0,\varepsilon]\ge1)
\le \mathbb E^0 N(0,\varepsilon].
\]

Recovering the stated asymptotic requires sufficient control of configurations containing multiple points in that interval. The full sine-kernel process supplies such control; a two-point correlation formula alone does not automatically supply it.

Moreover, the coefficient written in the blueprint corresponds to a **one-sided next-neighbor spacing**, not an unspecified nearest point on either side.

This distinction is important, but it is not the main obstruction.

---

## 1.2 Statistical repulsion is not a deterministic collision prohibition

Even granting full GUE behavior, a limiting spacing law concerns typical gaps under an averaging procedure. It does not establish:

- a positive lower bound for all gaps;
- a uniform lower bound over the heat-flow parameter;
- absence of exceptional close pairs;
- absence of multiple zeros;
- absence of collisions when the parameter is run backward.

A limiting distribution can be unchanged after modifying a zero-density exceptional subset. Consequently, asymptotic statistics can fail to detect precisely the exceptional event that invalidates a universal theorem.

There are also two distinct limiting regimes:
\[
T\to\infty,\qquad \varepsilon\to0.
\]
An asymptotic proved by taking the first limit before the second does not automatically control gaps with \(\varepsilon=\varepsilon(T)\), much less gaps along a parameterized trajectory approaching a collision.

**The missing object is a uniform, deterministic estimate—not merely stronger evidence for GUE.**

---

## 1.3 The zero-flow equation has a normalization error

Suppose
\[
\partial_t H_t(z)=-\frac14\partial_z^2H_t(z),
\]
and \(z_j(t)\) is a simple zero. Differentiating
\[
H_t(z_j(t))=0
\]
gives
\[
z_j'(t)=\frac14\frac{H_t''(z_j(t))}{H_t'(z_j(t))}.
\]

For a polynomial with simple roots,
\[
\frac{H_t''(z_j)}{H_t'(z_j)}
=2\sum_{k\ne j}\frac1{z_j-z_k}.
\]
Therefore,
\[
\boxed{z_j'(t)=\frac12\sum_{k\ne j}\frac1{z_j-z_k}.}
\]

The coefficient in the blueprint is inconsistent with its stated PDE.

For the actual entire function, the root expansion also requires a justified product representation and summation convention. One cannot simply transplant a finite-particle formula into an infinite zero set.

This is repairable. The next problem is fatal to the proposed argument.

---

## 1.4 The Coulomb barrier works in the wrong time direction

For a finite real configuration, define
\[
V(z)=-\sum_{j<k}\log|z_j-z_k|.
\]
Then
\[
\frac{\partial V}{\partial z_j}
=-\sum_{k\ne j}\frac1{z_j-z_k},
\]
so the correctly normalized dynamics are
\[
z'=-\frac12\nabla V.
\]

Consequently,
\[
\frac{dV}{dt}
=-\frac12\|\nabla V\|^2\le0.
\]

Thus forward time is gradient descent for \(V\). The divergent collision barrier is useful in that direction.

**Decreasing \(t\) reverses the dynamics. The energy increases, and its divergence does not prevent a finite backward-time collision.**

### An exact counterexample

Consider
\[
H_t(x)=x^2-\frac{t-a}{2},
\]
where \(a>0\).

It satisfies exactly
\[
\partial_tH_t=-\frac12
=-\frac14H_t''.
\]

Its zeros are
\[
z_\pm(t)=\pm\sqrt{\frac{t-a}{2}}.
\]

Therefore:

- for \(t>a\), both zeros are real and simple;
- at \(t=a\), they collide;
- for \(t<a\), they become nonreal.

Their separation is
\[
d(t)=\sqrt{2(t-a)},
\]
and hence
\[
V(t)=-\log d(t)
=-\frac12\log\bigl(2(t-a)\bigr)\longrightarrow+\infty
\]
as \(t\downarrow a\).

**The divergent barrier and a finite backward-time collision coexist in the same exact solution.**

This does not refute RH. It refutes the claim that the proposed heat equation plus logarithmic repulsion supplies a general backward noncollision principle. A successful zeta-specific argument would need an additional property that excludes this mechanism.

Calling the dynamics “Dyson Brownian motion” also obscures matters. The displayed equation is deterministic. Dyson Brownian motion includes stochastic terms, and its noncollision theorems depend on a specified stochastic process, parameter regime, and forward-time interpretation.

---

## 1.5 The infinite Coulomb potential is not defined as written

For an infinite zero set,
\[
-\sum_{j<k}\log|z_j-z_k|
\]
is not automatically a finite, well-defined energy.

A rigorous treatment must specify, for example:

- finite-volume truncation;
- background subtraction or renormalization;
- paired or principal-value summation;
- convergence of the differentiated expressions;
- uniform bounds as the truncation grows.

Moreover, “the minimum gap” over infinitely many zeros may not exist. In the unnormalized zeta scale, average spacings shrink at increasing height. Even in the unit-intensity sine process, arbitrarily small gaps are compatible with almost-sure simplicity.

Thus
\[
\inf_{j\ne k}|z_j-z_k|=0
\]
need not mean any pair has collided.

The project must separate:

1. collision of a specified pair;
2. small gaps at arbitrarily high indices;
3. a uniform lower bound over all pairs;
4. divergence of a renormalized energy.

These are different mathematical claims.

---

## 1.6 The de Bruijn–Newman logic needs correction

In the standard setup,
\[
H_t\text{ has only real zeros}\quad\Longleftrightarrow\quad t\ge\Lambda,
\]
and
\[
\mathrm{RH}\quad\Longleftrightarrow\quad \Lambda\le0.
\]

Rodgers–Tao proves
\[
\Lambda\ge0.
\]

Combining these yields
\[
\mathrm{RH}\quad\Longleftrightarrow\quad\Lambda=0.
\]

But Rodgers–Tao gives no positive-time interval of real-rootedness extending all the way down to zero. Assuming real zeros throughout \(t>0\) would already assume the decisive missing conclusion.

There is another useful correction: **one does not need to prove simplicity at \(t=0\) to prove RH.** RH permits multiple zeros on the critical line.

If all \(H_t\), \(t>0\), were known to have only real zeros, suitable locally uniform convergence to nonzero \(H_0\) would preserve the absence of nonreal zeros. Collisions occurring exactly at the endpoint would not themselves invalidate RH.

The key obstacle is excluding loss of real-rootedness at a **positive** parameter—not proving that all endpoint gaps remain positive.

### Mathematical verdict

The present bridge is not a nearly completed proof. It contains:

- an unproved statistical premise;
- an unjustified transition from averaged statistics to universal control;
- a normalization mismatch;
- an undefined infinite energy;
- a reversed-time barrier argument;
- and a potentially circular starting assumption.

The connection between zero statistics and heat-flow dynamics is nevertheless substantive. Rodgers–Tao itself illustrates its power. But obtaining the opposite inequality \(\Lambda\le0\) requires new mathematics, not merely reinterpreting forward repulsion.

---

# 2. Curriculum and dataset assessment

## 2.1 Correct count, limited inference

The total is indeed
\[
528+423+570=1{,}521.
\]

This is enough to influence output format, terminology, tool behavior, and perhaps a narrow proof style. It is not, by itself, evidence that a 27B model will acquire research-level analytic number theory.

The effective amount of information depends on:

- mathematical diversity;
- correctness;
- independence of examples;
- difficulty relative to the base model;
- training-token count;
- coverage of failure modes;
- and evaluation contamination.

Hundreds of paraphrases of one argument can have less value than a handful of independently verified, structurally different examples.

## 2.2 Module 3 is currently a serious training hazard

Training 110 examples that celebrate the invalid bridge risks teaching the model to reproduce a systematic error with increased confidence.

**Quarantine those examples immediately.**

Rebuild the module around:

- the exact two-root counterexample above;
- forward versus backward dynamics;
- conditional versus unconditional theorems;
- two-point statistics versus nearest-neighbor laws;
- pointwise versus uniform estimates;
- divergent sums and renormalization;
- failed arguments and their minimal valid repairs.

The correct answer to many training examples should be:

> “This claim does not follow. Here is the first invalid inference, and here is an explicit obstruction.”

Do not then force every example to end in a successful proof. Sometimes the scientifically correct endpoint is an unresolved lemma or an abandoned conjecture.

---

## 2.3 “Pristine reasoning traces” are weak quality control

Well-formed `<think>` tags, nonrepetition, and a correct boxed answer do not certify the intervening mathematics.

Synthetic comparative reasoning can also become theatrical:

- Path A contains an obvious error;
- Path B gives the intended solution;
- the model imitates “self-critique” without learning robust error detection.

More valuable records contain inspectable artifacts:

- exact problem and assumptions;
- explicit proof or proof sketch;
- theorem dependencies;
- first invalid step in rejected solutions;
- counterexamples;
- executable checks;
- Lean source and build results where available;
- reviewer identity and provenance.

Long introspective-looking text should not be treated as ground truth merely because it resembles deliberation.

## 2.4 Rebalance toward prerequisites and proof hygiene

The specialization should include more than famous RH-adjacent topics:

- canonical products and entire-function theory;
- Hurwitz-type arguments;
- analytic dependence of zeros;
- multiple-root singularities;
- justified differentiation of infinite sums;
- asymptotic uniformity;
- functional analysis;
- deterministic and stochastic particle systems;
- spectral theory and operator domains;
- proof-assistant engineering.

Olympiad training is useful but insufficient preparation for the main risks here. A model can be excellent at finite algebraic manipulations while repeatedly mishandling an interchange of limits.

The historical landscape module should explicitly distinguish what celebrated results do **not** prove:

- finite-height verification does not imply RH;
- eventual hyperbolicity at each fixed degree is not unrestricted hyperbolicity of all relevant Jensen polynomials;
- refuting Mertens does not refute RH;
- computational checks of an RH equivalent do not establish its universal quantifier.

Every research claim should carry a source, date, hypotheses, normalization, and exact conclusion. Attribute the lower-bound theorem to **Rodgers–Tao**, not Tao alone.

## 2.5 Build evaluation before generating more data

Recommended held-out suites:

| Suite | What it measures |
|---|---|
| Conditionality audit | Detection of hidden RH assumptions |
| Quantifier audit | “Typical” versus “every”; pointwise versus uniform |
| Time-direction audit | Correct reasoning under reversed dynamics |
| Counterexample search | Ability to falsify plausible false lemmas |
| Entire-function analysis | Convergence, products, multiplicity |
| Lean completion | End-to-end checked proofs without placeholders |
| Long-horizon tool use | Progress under bounded search budgets |
| False-proof rejection | Resistance to persuasive but invalid arguments |

Split by mathematical structure and source family, not merely by random example.

**Critical metric:** how often does the system accept a false claim? Final-answer accuracy alone is inadequate.

---

# 3. Base model and quantization

## 3.1 Verify the named artifacts before evaluating them

The exact identifiers—Qwen 3.8 27B, Bonsai 2, the specified generator, and the named ternary GGUF—should be treated as unverified project inputs unless accompanied by accessible model cards and artifacts.

I cannot establish their capabilities, availability, licenses, or runtime properties from the names alone.

The procurement checklist should include:

- exact repository and revision;
- architecture and actual parameter count;
- base versus instruction-tuned status;
- context-window behavior;
- tokenizer;
- license;
- supported quantization kernels;
- reproducible benchmark commands.

## 3.2 A 27B model can help without being intrinsically trustworthy

A sufficiently capable model of this scale may contribute substantially to:

- lemma proposal;
- proof decomposition;
- local counterexample generation;
- literature navigation;
- Lean tactic generation;
- interpreting compiler feedback.

But mathematical confidence should come from the evidence attached to its output, not parameter count or apparent sophistication.

The right architecture is:
\[
\text{fallible proposer}
+\text{independent checks}
+\text{explicit dependencies}
+\text{formal verification where feasible}.
\]

A smaller model with excellent tool integration can outperform a larger unsupported model on certified tasks. Conversely, a formally trained model can still formalize the wrong statement.

## 3.3 QLoRA is not a substitute for missing mathematical capability

QLoRA can teach useful task behavior economically. With only 1,521 examples, however, likely benefits include:

- vocabulary;
- formatting;
- preferred workflows;
- response style;
- some local skill adaptation.

Acquiring substantially new, deep mathematical competence is a stronger claim and must be demonstrated experimentally.

A particularly dangerous outcome is improved RH fluency without improved false-proof rejection.

## 3.4 Ternary inference requires an ablation, not an assurance

Low-bit deployment may degrade:

- long-range hypothesis tracking;
- exact symbolic manipulation;
- rare theorem distinctions;
- syntactically fragile Lean output;
- confidence calibration.

The extent is model- and implementation-dependent. It cannot be inferred reliably from a generic statement that quantization “usually preserves quality.”

Crucially:

> A model trained natively with ternary weights is not equivalent to a conventional model post-quantized into a nominal two-bit format.

The QLoRA-to-ternary pipeline introduces a deployment shift. Merging adapter updates and then aggressively quantizing can attenuate the updates that mattered most.

### Required comparison

Evaluate the same tasks with:

1. the high-precision reference;
2. a higher-bit quantized baseline;
3. four-bit deployment;
4. proposed two-bit/ternary deployment.

Measure:

- proof success at fixed compute;
- false-claim acceptance;
- hidden-assumption detection;
- end-to-end Lean success;
- successful tasks per GPU-hour;
- latency and peak memory.

Select the runtime using the **scientific quality–cost frontier**, not raw tokens per second.

### Memory and throughput reality

For 27 billion parameters, ideal weight storage alone is approximately:

| Precision | Weight storage |
|---|---:|
| 16 bit | 54 GB |
| 4 bit | 13.5 GB |
| 2 bit | 6.75 GB |

These omit scales, metadata, higher-precision components, KV cache, and runtime workspace.

The claimed 50+ tokens/second is hardware- and workload-specific. Long-context agent conversations and multiple concurrent contexts can materially change performance. Five role prompts sharing one model also do not create five independent intelligences.

A sensible compromise is inexpensive quantized generation, with higher-quality escalation for difficult audits, and the ordinary trusted Lean toolchain for final proof checking.

---

# 4. Multi-agent swarm dynamics

## 4.1 The roles are sensible; consensus is not certification

The proposed division of labor is useful. But agents sharing a model, curriculum, and context will have correlated errors.

A common false premise can survive unanimous review.

Improve independence through:

- blind adversarial review before showing the proposed rationale;
- different model families where practical;
- independently retrieved sources;
- different solution methods;
- symbolic and numerical tools;
- theorem-specific counterexample generators.

Require disagreement to produce an artifact: a counterexample, failed obligation, missing dependency, or exact disputed inference.

## 4.2 Replace free-form confidence with evidence states

A score of 97/100 can conceal an unsupported universal quantifier.

Use categorical states such as:

- `CONJECTURE`
- `HEURISTIC_SUPPORT`
- `CONDITIONAL_PROOF`
- `INFORMAL_PROOF_AUDITED`
- `COUNTEREXAMPLE_FOUND`
- `FORMALIZED_KERNEL_CHECKED`
- `BLOCKED_ON_LEMMA`

Attach:

- assumptions;
- dependencies;
- unresolved obligations;
- source references;
- checkable artifacts.

Numerical scores are useful for scheduling only if their meaning is defined and empirically calibrated.

## 4.3 Make the proof DAG a dependency ledger

Each claim node should contain:

- an immutable statement and version;
- explicit hypotheses;
- dependencies;
- status;
- proposed proof;
- objections;
- tool outputs;
- formal artifact, if any.

When a hypothesis or dependency changes, invalidate dependent nodes automatically.

Conditional proofs must retain their conditions. An unproved node cannot silently become a theorem because several agents have cited it.

## 4.4 Stop loops by requiring new evidence

A productive review transition should do at least one of the following:

- discharge an obligation;
- introduce a new checkable objection;
- produce a counterexample;
- change the statement;
- supply a new source or formal artifact;
- narrow the unresolved subproblem.

Repeating “needs more rigor” should not trigger another unlimited round.

Use:

- per-node budgets;
- duplicate-objection detection;
- novelty requirements;
- escalation thresholds;
- explicit abandonment conditions.

Budget exhaustion should produce `UNRESOLVED`, not consensus.

**No protocol can guarantee both successful resolution of arbitrary mathematical claims and finite termination.** It can guarantee bounded execution and disciplined treatment of unresolved claims.

## 4.5 Lean verification needs dependency and statement auditing

“Lean compiled it” is insufficient if the theorem relies on:

- `sorry`;
- a custom axiom equivalent to the conclusion;
- inconsistent assumptions;
- a weakened or mistranslated statement;
- an imported unproved bridge.

For each result:

- pin Lean and Mathlib versions;
- disallow placeholders in certified artifacts;
- inspect transitive axiom dependencies;
- whitelist the intended foundational assumptions;
- review the formal statement against the mathematical claim;
- isolate and document any extended trust boundary;
- preserve reproducible build artifacts.

The verifier should participate early, while definitions and hypotheses are being designed. Translating an elaborate informal argument only after the team has accepted it is inefficient and increases sunk-cost pressure.

Full formalization of advanced analytic number theory is a major infrastructure project. “Lean skeletons” are useful planning tools, but should never be counted as completed verification.

---

# 5. The three highest-leverage actions

## 1. Repair the scientific objective and quarantine the invalid bridge

**Immediate deliverable:** a short, independently reviewed mathematical specification.

It should include:

- the exact \(H_t\) normalization;
- the derived root ODE;
- the polynomial backward-collision counterexample;
- the correct RH–\(\Lambda\) equivalence;
- a theorem dependency graph;
- explicit separation of conjectural GUE inputs from established results.

Rewrite Module 3 as adversarial training.

Then ask the right research question:

> What rigorously stated property special to the zeta heat-flow family could exclude positive-time backward collisions, despite their occurrence for general heat-flow polynomials?

That is an open research direction—not an existing lemma.

## 2. Build the evaluation and certification harness before further scaling

**Immediate deliverable:** a reproducible experiment comparing the untuned model, fine-tuned model, and deployment quantizations on held-out mathematical tasks.

Include deliberately attractive false proofs, hidden assumptions, time reversal, infinite-sum failures, and complete Lean tasks.

Track false-positive proof acceptance prominently.

Do not adopt the ternary runtime unless it survives this evaluation. Do not generate thousands more synthetic examples until the pipeline can distinguish useful training data from polished mathematical misinformation.

## 3. Pursue a bounded research ladder with independently valuable outputs

**Immediate deliverable:** one end-to-end result with a checked statement, reproducible proof, and external mathematical review.

Suitable initial targets include:

- polynomial root-flow identities;
- forward noncollision under explicit finite-dimensional hypotheses;
- formalized backward-collision examples;
- quantitative local estimates with explicit boundary terms;
- certified numerical calculations for a carefully delimited quantity;
- compact-uniform limits and preservation of real-rootedness;
- small supporting lemmas extracted from a published argument.

Select tasks for which success and failure are objectively recognizable.

A sequence of such achievements would build the mathematics, tooling, and calibration needed for harder work. Another collection of persuasive RH narratives would not.

---

## Final assessment

The strongest part of REINMANN is its proposed combination of conjecture generation, adversarial scrutiny, dependency tracking, and formal verification.

The weakest part is making an invalid RH argument the organizing center of the curriculum.

**The highest-value pivot is from “train a swarm to complete our bridge” to “build a system that reliably tells us whether any proposed bridge survives scrutiny.”**

If REINMANN becomes unusually good at finding the first false step, preserving conditionality, producing counterexamples, and certifying modest new results, it will have genuine scientific value—and a far better foundation for eventual breakthroughs.