## Executive verdict

**The distinction you draw is technically important: a blanket warning that “2-bit deployment catastrophically damages formal reasoning” is too broad.** Naive 2-bit post-training quantization, ternary-aware training, and structured low-bit decompositions are materially different approaches.

However, **that correction does not establish that the specific Ternary-Bonsai-2-27B checkpoint is suitable for Lean 4 theorem proving.** I cannot independently verify the named checkpoint, its PQ2_0 implementation, or the reported benchmark and throughput figures from the information provided. I therefore treat those as claims to validate, not established measurements.

My recommendation is:

> **Treat the ternary 27B model as a serious candidate for the swarm’s high-throughput proposal engine—not as an already validated replacement for a stronger reference model. Approve deployment only after matched, compiler-checked Lean evaluations and end-to-end throughput measurements.**

The key question is not “Can ternary models reason?” They can. It is:

> **Does this particular model produce more valid, relevant Lean proofs per unit of wall-clock time and hardware budget?**

---

## 1. Ternary versus standard 4-bit

### 1.1 Three technologies must not be conflated

| Approach | What changes | Principal risk |
|---|---|---|
| Naive ultra-low-bit PTQ | A pretrained floating-point model is rounded into a severely restricted representation | Large, uncompensated representation error |
| Ternary-aware training | Training adapts weights and representations to a ternary forward pass | Training quality, optimization, architecture, and task coverage |
| Structured ternary decomposition | A matrix is represented through constrained factors or components | Approximation quality, factorization overhead, kernel support, and adaptation procedure |

These approaches can have the same nominal storage rate while behaving very differently.

For a simple ternary layer,

\[
\widehat W=\Gamma\odot T,\qquad T_{ij}\in\{-1,0,+1\},
\]

where \(\Gamma\) represents appropriately broadcast scales.

For a structured decomposition, the effective weight might instead have a form such as

\[
\widehat W=\sum_{k=1}^{K} A_kB_k,
\]

with restrictions on some factors. That is only an illustrative form—not a claim about the named model’s implementation.

**A decomposition-based model is not automatically equivalent to a directly trained BitNet-style model.** Its deployment and fine-tuning rules depend on its actual parameterization.

Also:

- \(\log_2 3\approx1.585\) bits is the coding limit for a uniformly distributed ternary symbol, not necessarily the complete runtime storage cost.
- A reported 1.71 bits/weight needs an accounting definition: scales, metadata, unquantized layers, and factorization overhead may or may not be included.
- Ternary weights can replace some weight multiplications with signed additions and zero-skipping. They do **not** eliminate scaling, attention arithmetic, normalization, or other floating-point operations.

### 1.2 Formal syntax: no special immunity, no inevitable collapse

Lean generation involves several distinct capabilities:

1. **Lexical fidelity:** identifiers, namespace components, Unicode symbols.
2. **Structural fidelity:** delimiters, indentation-sensitive constructs, tactic blocks.
3. **Elaboration:** inferred types, implicit arguments, coercions, typeclass resolution.
4. **Proof search:** selecting useful lemmas and composing valid deductions.

Ternary representation does not directly alter the tokenizer or prohibit exact symbols. A well-trained ternary model can generate perfectly valid Lean.

The danger is indirect: quantization changes hidden states and next-token logits.

Let the correct token have a logit margin

\[
m=z_{\mathrm{correct}}-\max_{j\neq\mathrm{correct}}z_j.
\]

If a conversion perturbs every relevant logit by at most \(\epsilon\), the correct token remains the argmax whenever

\[
m>2\epsilon.
\]

This is a useful conceptual result—not a practical bound on a large deployed model. It explains why fragile, low-margin choices are vulnerable:

- two nearly identical theorem names;
- a namespace qualifier that appears rarely;
- selecting the correct implicit argument;
- a tactic that works only under a particular goal shape.

Ternary-aware training can increase robustness to the constrained representation. It does not guarantee preservation of those choices.

**Bracket pairing may remain excellent while elaboration success deteriorates.** Consequently, syntactic validity and natural-language reasoning scores are insufficient acceptance tests.

### 1.3 Does parameter count compensate for bit width?

**Sometimes empirically; not automatically or by a general theorem.**

A 27B ternary model can outperform a smaller 4-bit model because it has more representational degrees of freedom, better training, or better task coverage. Conversely, it can lose because:

- the representation constraint is too severe for its training procedure;
- important layers are poorly approximated;
- its Lean training coverage is weak;
- its long-context behavior is worse;
- quantization disproportionately damages low-margin proof decisions.

Parameter count alone cannot establish compensation. Neither can the informal calculation “parameters × bits”: storage capacity is not a direct measure of useful reasoning capacity.

Reported retention of “95–98% of FP16 performance” also needs clarification:

- Is that relative score retention or percentage-point loss?
- Is the comparison to the same parent model?
- Are decoding settings and inference budgets matched?
- Are reasoning benchmarks averaged?
- Does retention hold on long formal proofs?

For illustration, a drop from 80% to 76% accuracy retains 95% of the score, but increases the failure rate from 20% to 24%—a **20% relative increase in failures**. Repeated dependent decisions can amplify such differences.

**GSM8k and MATH are supporting evidence for mathematical competence, not validation of Lean proof synthesis.**

### 1.4 Memory and speed: plausible advantage, implementation-dependent

At the stated average bit rate, the nominal weight storage is

\[
27\times10^9\times\frac{1.71}{8}
\approx 5.77\ \text{GB}
\approx 5.38\ \text{GiB}.
\]

That makes an 8–9 GB runtime footprint conceivable, but not guaranteed. Additional memory includes:

- KV cache;
- temporary buffers and activations;
- scales and any excluded metadata;
- higher-precision layers;
- runtime workspace.

For comparison, 27B parameters at exactly four bits require approximately **13.5 GB** for weights alone. Q4_K_M is a mixed quantization format with block overhead, not a universal exactly-four-bit representation.

In bandwidth-bound decoding, the rough ceiling is

\[
\text{tokens/s}\lesssim
\frac{\text{effective memory bandwidth}}
{\text{bytes transferred per decoded token}}.
\]

Reducing weight traffic can therefore produce a substantial benefit. But actual speed depends on packing, unpacking, kernel fusion, matrix shapes, batch size, and context length. A compact ternary format with weak kernels can lose to a mature 4-bit implementation.

**The claimed 50–80 tokens/sec must specify hardware, context, batch size, backend, and whether it measures prefill or decoding.**

### 1.5 More tokens do not automatically mean better MCTS

For Reinmann, the objective should be something like

\[
\frac{\text{held-out theorems solved}}
{\text{wall-clock budget}},
\]

with memory and energy as additional constraints.

The search loop includes more than generation:

\[
T_{\mathrm{search}}
=
T_{\mathrm{generation}}
+
T_{\mathrm{Lean}}
+
T_{\mathrm{orchestration}}
+
T_{\mathrm{state\ handling}}.
\]

Once Lean checking or orchestration dominates, faster decoding produces diminishing returns.

For independent attempts of success probability \(p\),

\[
P(\text{at least one success in }N\text{ attempts})
=1-(1-p)^N.
\]

This illustrates why more attempts can compensate for somewhat lower per-attempt quality. **Actual proof attempts are strongly correlated**, especially when five agents share one model and merely receive different role prompts.

For MCTS, errors in evaluating proof states can also waste entire subtrees. Fast invalid continuations are not useful exploration.

Measure:

- valid tactic proposals per second;
- successful proof-state transitions per second;
- unique useful states explored;
- theorem solve rate at fixed wall time;
- compiler and elaborator latency;
- concurrency-related KV-cache growth.

A single GPU serving five agents does not generally deliver five times its single-stream throughput.

---

## 2. QLoRA adaptation and ternary deployment

### 2.1 What QLoRA actually learns

For a standard LoRA update,

\[
\Delta W=\frac{\alpha}{r}BA.
\]

QLoRA typically trains these adapter parameters while accessing a frozen, quantized approximation \(Q_4(W)\) of the base:

\[
y=\left(Q_4(W)+\Delta W\right)x.
\]

The adapter itself is generally not “4-bit” simply because QLoRA was used.

The critical issue is **the base representation seen during training**. An adapter trained against \(Q_4(W)\) need not behave identically when attached to a different ternary reconstruction \(Q_T(W)\).

### 2.2 Can the adapter be cleanly merged into ternary weights?

**Not in general, if “cleanly” means exact merging while retaining the original ternary format and footprint.**

For a ternary base,

\[
W_T+\Delta W
\]

will ordinarily no longer belong to the permitted ternary representation. With shared scales, arbitrary LoRA updates cannot usually be absorbed into those scales either.

Reconversion produces

\[
W_{\mathrm{deploy}}=Q_T(W+\Delta W),
\]

and generally,

\[
Q_T(W+\Delta W)\neq Q_T(W)+\Delta W.
\]

Small but valuable updates may disappear during rounding. Other updates may change discrete assignments abruptly.

For structured ternary decompositions, conversion may require refitting factors—not simply rounding merged weights.

### 2.3 Three defensible deployment routes

**Route A — Keep the adapter separate.**

Execute

\[
y=W_Tx+\frac{\alpha}{r}B(Ax).
\]

Advantages:

- preserves the trained update without ternary rounding;
- supports multiple specializations;
- permits rapid rollback and comparison.

Costs:

- requires backend support;
- adds memory traffic and arithmetic;
- may reduce some of the throughput advantage.

This is often the safest first deployment route, **provided the adapter is trained or at least validated against the actual ternary base**.

**Route B — Merge, then reconvert using the model’s supported pipeline.**

Where compatible high-precision weights are available:

1. merge the adapter into those weights;
2. run the supported ternary conversion or decomposition procedure;
3. calibrate on representative Lean and mathematical text;
4. compare the converted model with the unconverted adapted model.

This route does **not logically require QAT**, but quality retention is an empirical question. If the native model has no supported merge-and-reconversion path, it may not be feasible.

**Route C — Deployment-aware adaptation.**

Train adapters or other permitted parameters while the forward pass uses the deployment representation.

If discrete weights themselves are optimized, an STE or another surrogate-gradient method is commonly used. If only LoRA parameters are trained around a frozen ternary base, gradients can update the adapters **without requiring an STE to update the frozen weights**.

Thus:

> **Ternary-QAT is not universally mandatory. Matching the training forward pass to deployment is the important principle.**

### 2.4 What I recommend for the 1,520-sample dataset

That sample count alone says little about coverage. Theorem diversity, proof length, correctness, and contamination matter more.

Recommended sequence:

1. **Evaluate the unadapted ternary model first.**
2. Pin Lean, mathlib, imports, and execution settings.
3. Validate training proofs and reject placeholder-dependent examples.
4. Split by theorem family or source—not merely by random rows.
5. Train conservative adapters using the actual deployment base if supported.
6. Compare separate-adapter deployment against merged-and-reconverted deployment.
7. Accept only held-out gains under the swarm’s real three-turn constraint.

With 1,520 examples, I would prioritize **adapter adaptation and deployment-aware validation**, not assume full-model ternary QAT is warranted. A dataset this size can teach workflow and formatting; it does not establish broad new mathematical competence.

---

## 3. Definitive architectural recommendation

### Decision: conditional approval as the local proposal engine

**Yes to a controlled pilot. No to unconditional adoption based on bit width, parameter count, or advertised benchmarks.**

I recommend the following architecture:

| Component | Recommended function |
|---|---|
| Ternary 27B engine | Fast conjecture, tactic, proof, and repair proposals |
| Shared inference service | Serve agent roles without unnecessary model duplication |
| Lean workers | Isolated elaboration and proof checking with resource limits |
| Audit layer | Check the intended statement, assumptions, dependencies, and counterexamples |
| Reference model | Optional escalation and a baseline for measuring local-engine quality |
| Scheduler | Allocate compiler calls and wall time; enforce the three-turn cap |

One qualification to “the compiler is the sole arbiter” is essential:

> **Acceptance must mean a kernel-checked proof of the intended proposition, under an approved environment and axiom policy—not merely a successful Lean process exit.**

Lean can accept declarations using `sorry`, custom axioms, or assumptions that trivialize the intended theorem. Successful checking also does not establish that a formal statement faithfully represents the original mathematical claim.

### Deployment gate

Run two complementary comparisons:

1. **Matched-parent comparisons**, where possible, to isolate quantization effects.
2. **Best-engine-under-budget comparisons**, to choose the actual deployment winner.

On held-out Lean tasks, evaluate:

- parsing and elaboration rates;
- complete proof success within three turns;
- success at fixed wall-clock budgets;
- approved-axiom compliance and absence of placeholders;
- long-context performance;
- aggregate throughput and peak memory with five active roles;
- degradation introduced by adapter merging or reconversion.

**Promote the ternary engine if it wins on verified theorem-solving productivity under the target hardware budget.** Prefer a 4-bit alternative if its higher success rate outweighs slower decoding.

### Bottom line

Your clarification invalidates a blanket rejection of ultra-low-bit inference. **Well-trained ternary models can be capable and highly efficient, and a 27B ternary engine is a credible option for compiler-guided search.**

What it does not justify is transferring general reasoning benchmark claims into guarantees about Lean.

**For Reinmann: use ternary for potentially cheaper proposals, Lean for proof validity, and controlled measurements for the deployment decision.**