"""
Kaggle Benchmark Task: Reinmann Strategic Advisory by GPT-6 Astra
Slug: reinmann-strategic-advisory
"""
import kaggle_benchmarks as kbench

ADVISORY_PROMPT = """You are GPT-6 Astra, acting as the Supreme Scientific Advisor and Chief Referee for Project REINMANN.

The Reinmann team is building an autonomous AI mathematical research engine dedicated to analytic number theory, spectral theory, and the Riemann Hypothesis (RH). Below is the comprehensive architectural blueprint, dataset design, base model strategy, and multi-agent protocol.

Examine this entire project with uncompromising mathematical rigor, epistemic honesty, and AI architectural depth.

================================================================================
1. PROJECT OBJECTIVE & MATHEMATICAL STRATEGY
================================================================================
Goal: Autonomously explore, formulate, adversarial-audit, and formally verify (in Lean 4) mathematical proofs on the critical line, specifically tackling the de Bruijn-Newman constant Lambda and the Riemann Hypothesis.

The Core Mathematical Hypothesis (The Unified Bridge):
- Line A (Anthropic / Montgomery Line): Unconditional GUE level repulsion. Under Montgomery's pair correlation R_2(u) = 1 - (sin(pi u)/(pi u))^2, small spacing probability vanishes cubically: P^0(S <= epsilon) ~ (pi^2/9) epsilon^3.
- Line B (de Bruijn-Newman / Dyson Line): Under backward heat flow partial_t H_t = -1/4 H_t'', zeros evolve via Dyson Brownian particle motion dz_j/dt = sum_{k != j} 1/(z_j - z_k).
- The Bridge: The logarithmic Coulomb interaction potential V(t) = -sum_{j < k} log |z_j(t) - z_k(t)| diverts to +infinity as min |z_j - z_k| -> 0. The insurmountable electrostatic barrier prevents real-zero collisions at t -> 0^+. Since real zeros cannot collide, they cannot bifurcate into C \\ R.
- Synthesis: Combining this with the Rodgers-Tao theorem (Lambda >= 0) forces Lambda = 0, which is logically equivalent to the Riemann Hypothesis.

================================================================================
2. THE 3-STAGE ROCKET MASTER DATASET (~1,520 SAMPLES)
================================================================================
Stage 1 (Round 2, 528 samples): Single-path pristine reasoning traces on Olympiad, Putnam, AIME, advanced algebra/analysis. Sifted for strict <think>...</think> reasoning traces, no repetitive loops, and verified boxed solutions.
Stage 2 (Round 3, 423 samples): Multi-path comparative reasoning. Compares Path A vs. Path B, detects dead ends, conducts adversarial self-reflection, and synthesizes optimal proofs.
Stage 3 (Round 4, 570 samples): Specialized Riemann Hypothesis & Analytic Number Theory Curriculum across 6 modules:
  - Module 1: Montgomery Pair Correlation, GUE Level Repulsion & Odlyzko Statistics (110 items).
  - Module 2: De Bruijn-Newman Heat Flow & Dyson Particle Flow (120 items).
  - Module 3: The Grand Unified Bridge (V -> infinity barrier, non-collision, Lambda = 0) (110 items).
  - Module 4: Adversarial Audit & Lean 4 Formalization Skeletons (110 items).
  - Module 5: Riemann SOTA Knowledge Landscape & Equivalences (Platt-Trudgian 12.3 trillion zeros, Tao Lambda >= 0, Polymath 15, Robin's inequality, Lagarias, Nyman-Beurling, Griffin-Ono-Rolen-Zagier, Mertens refutation) (80 items).
  - Module 6: Reinmann Autonomous Agent Protocols & Behaviors (40 items).
Workforce Generator: nvidia/nemotron-3-ultra-550b-a55b streaming high-depth derivations with <think>...</think> tags.

================================================================================
3. BASE MODEL SELECTION & HARDWARE STRATEGY
================================================================================
- Foundation: Qwen/Qwen3.8-27B (or Bonsai 2 uncompressed base).
- Fine-Tuning: 4-bit QLoRA on the 1,520 unified master dataset.
- Target Runtime: Quantized into Ternary 2-bit (Ternary-Bonsai-2-27B-PQ2_0.gguf) deployed on local consumer GPUs at 50+ tokens/sec, enabling high-speed autonomous agent multi-turn collaboration.

================================================================================
4. MULTI-AGENT COGNITIVE SWARM ARCHITECTURE
================================================================================
- R:ORCHESTRATOR: Manages global proof Directed Acyclic Graph (DAG), prunes dead-ends, allocates compute.
- R:MATHEMATICIAN: Decomposes complex claims into strict lemma DAGs (L1 -> L2 -> L3) and synthesizes deductive steps.
- R:ADVERSARY: Actively seeks boundary singularities, t -> 0^+ edge cases, multiplicity >= 2 bifurcations, emitting GAP_FOUND with explicit counterexample mechanics.
- R:SKEPTIC: Epistemic auditor; detects unproven uniform convergence, hidden assumptions, issuing REVISION_REQUIRED with Epistemic Certainty Scores (0-100).
- R:VERIFIER: Translates certified lemmas into Lean 4 Mathlib structures, runs the Lean compiler, handles rollback boundaries.

================================================================================
YOUR MANDATE: COMPREHENSIVE STRATEGIC ADVISORY REPORT
================================================================================
Provide a comprehensive, brutally honest, PhD/Fields-Medal level strategic review covering:

1. MATHEMATICAL VIABILITY: How analytically sound is the unified bridge between Montgomery GUE repulsion and de Bruijn-Newman Dyson flow? What are the biggest mathematical bottlenecks, subtleties, or potential no-go obstacles?
2. CURRICULUM & DATASET ASSESSMENT: Critique the 3-stage rocket dataset design (528 + 423 + 570 = 1,521 items). Is the mixture balanced? Will it induce genuine mathematical reasoning and agentic discipline in a 27B model?
3. BASE MODEL & QUANTIZATION: Evaluate Qwen 3.8 27B / Bonsai 2 fine-tuned with QLoRA and deployed as Ternary-2bit. Can a 27B model maintain the epistemic rigor needed for formal mathematics, or will ternary quantization degrade subtle analytical reasoning?
4. MULTI-AGENT SWARM DYNAMICS: Evaluate the 5-agent protocol (Orchestrator, Mathematician, Adversary, Skeptic, Verifier). How can we prevent infinite review loops while guaranteeing truth-seeking rigor?
5. STRATEGIC RECOMMENDATIONS: What are the TOP 3 highest-leverage actions the Reinmann team should take right now to maximize scientific breakthrough potential?
"""

@kbench.task(name="Reinmann Strategic Advisory by GPT-6 Astra", description="Supreme strategic advisory and architectural critique of Project Reinmann")
def conduct_reinmann_strategic_advisory(llm) -> None:
    print("=== PROJECT REINMANN: SUPREME STRATEGIC ADVISORY (GPT-6 ASTRA) ===")
    response = llm.prompt(ADVISORY_PROMPT)
    print("\n" + "="*80)
    print("GPT-6 ASTRA STRATEGIC ADVISORY REPORT:")
    print("="*80)
    print(response)
    print("="*80)
    kbench.assertions.assert_in("MATHEMATICAL", str(response).upper())

conduct_reinmann_strategic_advisory.run(kbench.llm)
