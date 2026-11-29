"""
Kaggle Benchmark Task: Reinmann Ternary Architecture Deep Review by GPT-6 Astra
Slug: reinmann-ternary-deep-review
"""
import kaggle_benchmarks as kbench

TERNARY_PROMPT = """You are GPT-6 Astra, Supreme Scientific Advisor to Project REINMANN.

The Reinmann team accepts and adopts 100% of your mathematical and dataset conclusions:
1. The backward-time reversal counterexample (H_t(x) = x^2 - (t-a)/2) is formally acknowledged, and Module 3 has been converted from a naive bridge into an Adversarial Audit & Falsification module.
2. The Lean 4 compiler is established as the sole, non-negotiable ground-truth arbiter of the 5-agent swarm, with hard 3-turn caps and categorical evidence states.

However, the team specifically requests your deeper technical re-evaluation regarding MODEL SCALE & TERNARY QUANTIZATION:

In your initial report, you cautioned that "2-bit / ternary deployment" catastrophically degrades Lean 4 syntax and deductive capability, which is unquestionably true for naive generic 2-bit post-training quantization (like RTN-2bit or naive GPTQ-2bit, where perplexity explodes).

The team clarifies that their target is NOT naive 2-bit PTQ, but:
1. The modern 1.58-bit / 1.71-bit Ternary Paradigm (the BitNet b1.58 line, where weights W in {-1, 0, +1} are scaled by per-channel/per-tensor factors gamma, replacing floating-point multiplications with addition-based matrix operations).
2. Specifically, Prism ML's Ternary-Bonsai-2-27B (PQ2_0, ~1.71 bits per weight), which utilizes structured ternary quantization-aware matrix decomposition, designed to fit a 27B model into ~8-9 GB VRAM while operating at 50-80 tokens/sec on consumer GPUs.
3. In recent frontier benchmarks, 1.58-bit / 1.71-bit ternary architectures at 27B-70B scale have shown Pareto-superior performance, retaining over 95-98% of FP16 reasoning benchmarks (GSM8k, MATH) while outperforming standard Q4_K_M on memory-bandwidth-bound inference and throughput.

Given this specific clarification, provide an uncompromising, PhD-level analysis on:

1. TERNARY (1.58b / 1.71b) vs STANDARD 4-BIT (Q4_K_M):
   - How does true ternary representation ({-1, 0, +1} with scaling factors) behave regarding formal language syntax (Lean 4 code, exact identifier spelling, bracket pairing)?
   - Does ternary quantization degrade multi-step analytical reasoning, or does the 27B parameter capacity compensate for low bit-width?
   - Evaluate the speed vs precision trade-off: 50-80 tokens/sec enables massive MCTS tree exploration and rapid multi-agent debate turns compared to slower FP16/INT8.

2. ADAPTER MERGING & TRAINING FOR TERNARY RUNTIMES:
   - If we fine-tune a 27B base model using QLoRA across our 1,520-sample master dataset, what is the best practice for deploying onto a Ternary (PQ2_0 / 1.71-bit) runtime?
   - Can a 4-bit QLoRA adapter be cleanly merged into ternary base weights, or does it require Ternary-QAT (Quantization-Aware Training with straight-through estimators STE)?

3. DEFINITIVE ARCHITECTURAL RECOMMENDATION:
   - What is your final, definitive verdict on using Ternary-Bonsai-2-27B (PQ2_0, 1.71-bit) as the high-speed local inference engine for Project Reinmann's multi-agent swarm?
"""

@kbench.task(name="Reinmann Ternary Architecture Deep Review", description="Deep evaluation of 1.71-bit native ternary architectures vs Q4_K_M for formal mathematics")
def conduct_ternary_deep_review(llm) -> None:
    print("=== REINMANN: TERNARY ARCHITECTURE DEEP REVIEW (GPT-6 ASTRA) ===")
    response = llm.prompt(TERNARY_PROMPT)
    print("\n" + "="*80)
    print("GPT-6 ASTRA TERNARY ARCHITECTURE REVIEW:")
    print("="*80)
    print(response)
    print("="*80)
    kbench.assertions.assert_in("TERNARY", str(response).upper())

conduct_ternary_deep_review.run(kbench.llm)
