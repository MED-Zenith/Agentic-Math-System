**The pipeline is a reasonable experiment, but it does not support the two strongest claims in your mandate: that FP16 merging “completely solves” adapter loss, or that subsequent ternary conversion can have “zero precision leakage.”** Merging avoids one specific problem—quantizing the adapter separately—but aggressive quantization can still erase the effects of fine-tuning.

Also, I cannot independently verify the exact **`Qwen/Qwen3.8-27B` checkpoint**, **Prism ML `PQ2_0` specification**, or corresponding converter/runtime support here. Treat those as dependencies to verify, not established capabilities. GGUF is a container; it does not itself guarantee support for a particular quantization scheme.

## 1. What merging before ternary conversion actually solves

Let

\[
\Delta W=\frac{\alpha}{r}BA,
\qquad
W_{\mathrm{adapted}}=W_{\mathrm{base}}+\Delta W.
\]

Your proposed route computes

\[
\widehat W = Q(W_{\mathrm{base}}+\Delta W),
\]

rather than independently quantizing the base and adapter, or adding the adapter to an already quantized base.

**The benefit:** the quantizer sees the adapted weights as one object. It can choose scales, assignments, and—if supported—decomposition factors based on the adapted model. You avoid independently forcing a small adapter into a coarse low-bit representation.

**The limitation:** quantization remains many-to-one. It is entirely possible that

\[
Q(W_{\mathrm{base}}+\Delta W)=Q(W_{\mathrm{base}}).
\]

For a simple fixed-scale ternary quantizer with values \(\{-s,0,+s\}\), nearest-neighbor thresholds are at \(\pm s/2\). A weight changing from \(0.10s\) to \(0.15s\) still maps to zero. **The adapter update was merged, but its effect was lost.**

With blockwise scales or matrix decompositions, the behavior is more complicated, but the conclusion remains: **merging does not guarantee preservation of small or task-critical updates.**

The meaningful preservation target is functional, not merely elementwise:

\[
f_{Q(W+\Delta W)}(x)\approx f_{W+\Delta W}(x)
\]

on the intended workload.

### FP16/BF16 merging also introduces rounding

“Complete fine-tuning knowledge signal without any discrete rounding loss” is not technically correct:

- FP16 and BF16 have finite precision.
- Small updates can disappear when summed into a larger base value.
- BF16 has a wider exponent range but fewer significand bits than FP16.
- Computing the merge in FP32 reduces avoidable arithmetic error; casting the result to FP16/BF16 still rounds it.

A stronger implementation is:

\[
W_{\mathrm{merge,FP32}}
=
\operatorname{FP32}(W_{\mathrm{base}})
+
\frac{\alpha}{r}\operatorname{FP32}(B)\operatorname{FP32}(A),
\]

followed by an explicit, validated cast if required.

### QLoRA introduces another distinction

QLoRA trains the adapter against a quantized/dequantized base representation:

\[
W_{\mathrm{train,eff}}=D(Q_{\mathrm{train}}(W_{\mathrm{base}})).
\]

Merging that adapter into the original high-precision base produces a slightly different effective model from the one used during training. This is common practice, but equivalence is not automatic.

**Compare the actual training-time model, the high-precision base-plus-adapter model, and the merged checkpoint before proceeding.**

## 2. Critical calibration and quantization parameters

The exact knobs depend on the actual `PQ2_0` implementation. Do not assume it exposes generic GPTQ, AWQ, or ternary-decomposition parameters.

| Area | What must be established |
|---|---|
| **Representation** | Exact codebook, scale representation, packing, metadata overhead, and whether “1.71-bit” means payload or total effective bits per weight. |
| **Decomposition** | Whether weights use one ternary matrix or multiple scaled factors; ranks, residual components, and optimization procedure, if applicable. |
| **Granularity** | Per-tensor, per-channel, or groupwise scaling; group size and treatment of outliers. |
| **Assignment rule** | Zero thresholds, clipping, scale fitting, and any supported refinement passes. |
| **Optimization objective** | Weight reconstruction versus activation-weighted layer-output reconstruction; downstream logit or task preservation. |
| **Precision exceptions** | Support for higher-precision embeddings, output head, norms, attention projections, or selected sensitive layers. |
| **Calibration distribution** | Real mathematical prompts, proof states, failed tactic contexts, long contexts, and the exact deployed prompt template. |
| **Runtime compatibility** | Converter/runtime versions, model architecture support, tokenizer fidelity, RoPE handling, and quantization kernels. |

A useful calibration objective is

\[
\min_{\widehat W\in\mathcal Q}
\mathbb E_{x\sim\mathcal D_{\mathrm{cal}}}
\left[\|(W_{\mathrm{adapted}}-\widehat W)x\|_2^2\right].
\]

This can protect important directions better than minimizing weight error alone. It still provides no universal preservation guarantee.

### Calibration data requirements

“Mathematical and Lean 4 tokens” is insufficiently specific. Calibration needs **representative sequences and activations**, not just a specialized vocabulary.

Include:

- Natural-language mathematics and symbolic expressions.
- Actual Lean proof states and tactic-completion contexts.
- Imports, namespaces, definitions, and identifiers from the pinned library version.
- Error messages and proof-repair interactions.
- The context lengths and prompt structure used in deployment.
- Some general-language material to detect broader degradation.

Keep calibration data separate from held-out evaluation. With only 1,521 training samples, contamination and memorization can easily make results look stronger than they are.

### Size and speed claims

For exactly 27 billion parameters at 1.71 effective bits per weight:

\[
27\times10^9\times1.71/8
\approx 5.77\text{ GB}.
\]

An 8.5 GB artifact could reflect mixed precision, scales, metadata, padding, or a different effective bit rate. If 8.5 GB is weight-storage size alone, it corresponds to roughly **2.52 bits per parameter**.

Likewise, **50–80 tokens/s is a benchmark target, not a property of ternary encoding**. It depends on hardware, optimized kernels, context length, concurrency, KV-cache precision, and whether inference avoids expensive unpacking/dequantization.

## 3. Architecture interactions

These observations apply to the architecture features you listed; the actual checkpoint configuration must be inspected.

### Attention

Quantization errors in query and key projections perturb attention logits:

\[
S=\frac{QK^\top}{\sqrt{d}}.
\]

Softmax can amplify some of these changes, shifting which tokens receive attention. Value and output projection errors then affect what information is propagated.

- If the model uses grouped-query attention, shared K/V representations serve multiple query heads; measure their sensitivity explicitly.
- Weight quantization and KV-cache quantization are separate changes. Evaluate them separately.
- Do not assume all attention projections tolerate the same bit width.

### RoPE and long-context behavior

RoPE is generally applied to activations, not ternarized as a learned weight matrix. Nevertheless:

- Q/K quantization errors remain relevant after positional rotation.
- Incorrect RoPE configuration can cause failures independent of quantization.
- Short calibration sequences cannot establish long-context reliability.

Preserve the checkpoint’s exact positional settings and evaluate the context range you intend to use.

### SwiGLU feed-forward networks

A typical SwiGLU block has the form

\[
y=W_{\mathrm{down}}
\left[
\operatorname{SiLU}(W_{\mathrm{gate}}x)
\odot
(W_{\mathrm{up}}x)
\right].
\]

Errors in the gate and up projections interact multiplicatively. Small changes can alter feature gating, especially around sensitive operating regions.

FFNs offer large storage savings, but their projections should not automatically receive identical quantization settings. Use measured layer sensitivity.

### Embeddings and output head

Proof generation can be sensitive to small changes in token ranking. An invalid identifier or punctuation token can break a Lean proof even if average language-model loss changes little.

Test higher-precision embeddings/output heads if the format allows it, preserving tied-weight behavior where applicable.

## 4. Execution checklist

There is no honest **zero-loss checklist** for general FP16-to-ternary conversion. The achievable goal is **minimizing avoidable conversion error and enforcing measured acceptance gates**.

### A. Verify the toolchain

- [ ] Pin the exact model repository, revision, parameter count, tokenizer, configuration, and license.
- [ ] Verify training-framework support for that architecture.
- [ ] Verify that the converter accepts this checkpoint and emits the actual intended `PQ2_0` representation.
- [ ] Verify that the target runtime has compatible kernels—not merely GGUF loading support.
- [ ] Pin Lean, library dependencies, converter, runtime, and hardware versions.

### B. Establish baselines

- [ ] Evaluate the unadapted high-precision model.
- [ ] Create held-out mathematics, Lean, adversarial, and long-context tests.
- [ ] Predefine acceptable quality loss, memory limits, latency targets, and proof-search budgets.
- [ ] Keep test problems out of training and calibration.

### C. Train and validate the adapter

- [ ] Record target modules, rank, scaling convention, dropout, optimizer, and training precision.
- [ ] For QLoRA, record base quantization settings and compute dtype.
- [ ] Confirm held-out improvement; training loss alone is insufficient.
- [ ] Save all adapted state, including any trained non-LoRA modules.

### D. Merge with controlled arithmetic

- [ ] Reload the exact intended base revision.
- [ ] Merge in FP32 where feasible, using the adapter implementation’s actual scaling rules.
- [ ] Avoid repeated merge/unmerge cycles and unnecessary dtype conversions.
- [ ] Save the reference merged checkpoint before ternary conversion.
- [ ] Compare logits and task metrics against the unmerged model.
- [ ] For QLoRA, separately measure the change from replacing the training-time quantized base.

### E. Quantize and validate

- [ ] Build representative, disjoint calibration sequences.
- [ ] Quantize the **adapted** checkpoint using supported calibration controls.
- [ ] Measure per-layer reconstruction error and end-to-end degradation.
- [ ] Test precision exceptions if available.
- [ ] Re-run held-out mathematical and Lean evaluations.
- [ ] If the quality gate fails, increase precision, change settings, or revise the pipeline. Ternary-aware training is a possible fallback, but it is no longer the exact pipeline specified.

### F. Test the deployed system

- [ ] Verify tokenizer, special tokens, prompt template, stop behavior, and RoPE settings.
- [ ] Benchmark prefill, decoding, peak memory, and concurrent-agent throughput.
- [ ] Measure **Lean-verified proof success per unit time and compute**, not just tokens/s.
- [ ] Verify proofs under a controlled trust policy, rejecting `sorry` and unauthorized axioms.
- [ ] Archive artifact hashes and reproducible evaluation reports.

**Recommendation:** proceed with Route B as a measured post-training quantization experiment. It removes the need to quantize an adapter independently; it does **not** ensure that the merged adapter’s contribution survives ternary conversion. The decisive result is preserved held-out capability and verified proof throughput—not the merge order alone.