"""
Kaggle Benchmark Task: Reinmann Qwen 3.8 27B Fine-Tuning & Direct Ternary Conversion Pipeline
Slug: reinmann-qwen-to-ternary-pipeline
"""
import kaggle_benchmarks as kbench

PIPELINE_PROMPT = """You are GPT-6 Astra, Supreme Scientific Advisor to Project REINMANN.

The Reinmann team has finalized their exact training and deployment pipeline:

================================================================================
THE REINMANN PIPELINE SPECIFICATION
================================================================================
Step 1: Fine-Tune Base Model in High Precision / QLoRA
  - Base: Qwen/Qwen3.8-27B (full uncompressed foundation model).
  - Training Data: The 1,521-sample Unified Master Dataset (General Math + Multi-Path Reasoning + Riemann SOTA & Adversarial Audit).
  - Method: Fine-tune using LoRA / QLoRA on Kaggle / cloud GPUs with uncompressed/continuous target weights.

Step 2: Full Precision Merge
  - Merge the trained LoRA adapter directly into the high-precision base weights in FP16/BF16:
    W_merged = W_base + (alpha / r) * B * A
  - Result: A single, fully adapted monolithic FP16 checkpoint containing the complete fine-tuning knowledge signal without any discrete rounding loss.

Step 3: Direct Monolithic Ternary Conversion (PQ2_0 / 1.71-bit)
  - Take the monolithic merged FP16 checkpoint W_merged and convert it directly into the 1.71-bit Ternary representation (Prism ML PQ2_0 format / GGUF).
  - Use calibration on domain-specific mathematical and Lean 4 tokens during the ternary matrix decomposition.
  - Deploy the resulting ~8.5 GB Ternary model locally for high-speed (50-80 tok/s) multi-agent swarm and Lean MCTS exploration.

================================================================================
YOUR MANDATE: EVALUATION OF THIS EXACT PIPELINE
================================================================================
1. Validate why merging LoRA in FP16 before ternary conversion (Route B) completely solves the adapter truncation issue (where delta W << gamma).
2. What are the critical calibration and quantization parameters when converting an adapted FP16 27B model into Ternary PQ2_0?
3. How will Qwen 3.8 27B's architecture (attention mechanisms, RoPE scaling, SwiGLU FFNs) interact with ternary quantization after fine-tuning?
4. Provide a definitive step-by-step checklist for the team to execute this training-merge-quantize pipeline with zero precision leakage.
"""

@kbench.task(name="Reinmann Qwen to Ternary Pipeline Review", description="Evaluation of fine-tuning Qwen 3.8 27B in FP16 and converting directly to Ternary PQ2_0")
def conduct_qwen_to_ternary_review(llm) -> None:
    print("=== REINMANN: QWEN TO TERNARY PIPELINE REVIEW (GPT-6 ASTRA) ===")
    response = llm.prompt(PIPELINE_PROMPT)
    print("\n" + "="*80)
    print("GPT-6 ASTRA PIPELINE REVIEW:")
    print("="*80)
    print(response)
    print("="*80)
    kbench.assertions.assert_in("TERNARY", str(response).upper())

conduct_qwen_to_ternary_review.run(kbench.llm)
