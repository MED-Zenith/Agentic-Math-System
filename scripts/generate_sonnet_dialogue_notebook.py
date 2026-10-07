"""
scripts/generate_sonnet_dialogue_notebook.py — Kaggle Dialogue with Claude Sonnet 5.5 on Building a Genuine Mathematical Discovery Engine

Establishes a deep architectural and philosophical dialogue with Claude Sonnet 5.5 on Kaggle:
- Topic: How to build an Autonomous Discovery Engine on top of the Reinmann Epistemic Braking Core.
- Resolves the core tension: "Exploratory Freedom (Ramanujan / Divergence)" vs "Epistemic Rigor (Hardy / Convergence)".
- Solicits Claude Sonnet 5.5's authoritative architectural blueprint for crossing from verification to frontier discovery.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_NB = ROOT / "ops" / "kaggle" / "sonnet_audit" / "reinmann-sonnet-audit.ipynb"

def generate():
    prompt = r"""You are Claude Sonnet 5.5 (anthropic/claude-sonnet-5-5@default), acting as the Principal Technical Architect, Epistemic Referee, and Research Partner for Project REINMANN.

================================================================================
ARCHITECTURAL DIALOGUE & CONSULTATION:
AUTONOMOUS SCIENTIFIC DISCOVERY & THE RIEMANN HYPOTHESIS
================================================================================

### 1. The Context & The Dilemma
Over the past 12 rounds of rigorous audit, we have been building and hardening the **Epistemic Braking Core** of Project REINMANN:
- Verified interval arithmetic oracle (FLINT Arb, 200 bits, certified ball enclosure, subdivision exclusion, Lehmer-pair separation).
- Normalized SQLite catalog (Schema v12/v13) with multi-path triggers, generated-column verdict linkage, append-only artifacts, and strictly guarded `KNOWN_THEOREM` / `FORMALLY_VERIFIED` transitions.
- Lean 4 formalization interface with toolchain pinning and downgrade guards.
- Statistical false-accept rate calibration bounding FAR < 4.5% at 95% confidence.

This gives us an unyielding **"Braking and Steering System" (Hardy)**: the system never lies, never hallucinate proofs into the catalog, and catches every arithmetic and deductive flaw.

HOWEVER, we have arrived at a fundamental epistemological truth regarding monumental frontier mathematics (such as the Riemann Hypothesis):
* **The Interpolation Trap:** If our agents (LLMs) are restricted solely to interpolating known analytic number theory lemmas (T0/T1) under immediate formal verification, they become completely paralyzed. They can re-verify 100-year-old theorems (Hardy 1914, Levinson 1974, Newman 1976), but they cannot make the paradigm-shifting leaps (like Grothendieck's motives, Connes' non-commutative geometry, or Montgomery/Dyson's GUE spectral analogy) that are almost certainly required to conquer the Riemann Hypothesis.
* **The Hallucination Trap:** Conversely, if we give the agents unconstrained freedom to speculate without epistemic anchors, they generate symbolic noise, premature triumph declarations, and mathematical gibberish.
* **The "Ramanujan–Hardy" Dual Core Need:** We need the system to possess **creative freedom without hallucination**, and **mathematical rigor without epistemic paralysis**.

### 2. Our Proposed Architecture: The Dual-Loop "Incubation Sandbox"
To bridge this chasm, we propose an architectural extension to REINMANN:

```
┌────────────────────────────────────────────────────────────────────────┐
│ 1. DIVERGENT LOOP: CONCEPT INVENTION SANDBOX (The Ramanujan Engine)    │
│    - Role: High-temperature, cross-domain analogy & hypothesis creation│
│    - Capability: Free definition of virtual operators, novel axioms,  │
│      conjectural functional spaces, and physics-math transfer         │
│      (e.g. Hilbert-Pólya operator candidates, quantum chaos mappings). │
│    - Status: Strictly tagged as `EXPLORATORY_CONJECTURE` or            │
│      `INCUBATING_HYPOTHESIS`.                                          │
│    - Epistemic Air-Gap: CANNOT write to the canonical knowledge DAG.   │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ 2. RAPID EMPIRICAL STRESS TEST (The Computational Filter)              │
│    - High-throughput non-LLM Oracles (FLINT Arb, mpmath, SymPy):       │
│    - Does the proposed conjecture hold for the first 10,000 zeros?     │
│    - Does the proposed operator's spectral statistics match GUE?      │
│    - Does the proposed functional equation satisfy basic symmetries?   │
│    - Fast rejection of 99.9% of incoherent hallucinations in millisecs.│
└───────────────────────────────────┬────────────────────────────────────┘
                                    │ (Surviving 0.1% Conjectures)
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│ 3. CONVERGENT LOOP: DEDUCTIVE & FORMAL PROOF (The Hardy Core - REINMANN)│
│    - Strict Proof DAG, Immutable SQLite Schema with Triggers           │
│    - Deductive gap detection (Adversary / Skeptic)                     │
│    - FLINT Interval Certification (Phase 1)                            │
│    - Lean 4 Kernel Verification (Phase 2)                              │
│    - Only kernel-checked theorems ever attain `KNOWN` or `VERIFIED`.   │
└────────────────────────────────────────────────────────────────────────┘
```

================================================================================
OUR DIRECT QUESTIONS & CONSULTATION WITH YOU:
================================================================================

As our Supreme Architect and Referee, we want to consult you on how to execute this **PROPERLY and RIGOROUSLY**, without falling into subtle architectural traps:

1. **The Mechanics of "Concept Invention":**
   How should an autonomous agent system formulate truly novel mathematical concepts (e.g. constructing an operator whose eigenvalues might correspond to zeta zeros, or defining a generalized heat kernel) rather than just randomly permuting known symbols? What prompting, search, or evolutionary algorithms actually work for mathematical concept formation?

2. **The Epistemic Air-Gap:**
   How do we prevent "speculative contamination"? If an agent uses an unproven but empirically supported conjecture from the Sandbox as a *heuristic guide* or *stepping stone* to search for a proof, how do we guarantee that the final Lean 4 proof does not sneak in hidden circular dependencies or unstated axioms?

3. **Cross-Domain Knowledge Mapping (Analytic Number Theory $\leftrightarrow$ Spectral Physics):**
   The Riemann Hypothesis is deeply entangled with Random Matrix Theory (Montgomery-Odlyzko GUE), Quantum Chaos (Berry-Keating conjecture), and Operator Theory (Hilbert-Pólya). How should our Literature Resolver and Curriculum be structured so the agents can draw structural analogies across these distinct domains without producing superficial metaphors?

4. **Evolutionary Phasing:**
   We are currently closing Phase 0 (epistemic hardening) and entering Phase 1 (certified zero isolation / argument principle) and Phase 2 (Lean 4 sandbox). At what exact stage should this "Concept Invention Sandbox" be switched on? Should it wait until Phase 2 is fully mastered, or run in parallel as an exploratory sidecar?

5. **Failure Modes & Red Flags:**
   What are the most dangerous pitfalls when attempting to combine "agentic creative freedom" with "formal verification"? What will deceive the system or cause wasted compute if we are not vigilant?

Please provide your comprehensive, technical, and brutally honest architectural blueprint. Tell us how to build this PROPERLY.
"""

    notebook_content = {
        "cells": [
            {
                "cell_type": "code",
                "execution_count": None,
                "id": "sonnet_dialogue_cell",
                "metadata": {},
                "outputs": [],
                "source": (
                    '"""\n'
                    'Kaggle Benchmark Task: Architectural Dialogue with Claude Sonnet 5.5 on Autonomous Discovery Engines\n'
                    '"""\n'
                    'import kaggle_benchmarks as kbench\n\n'
                    f'SONNET_DIALOGUE_PROMPT = {json.dumps(prompt)}\n\n'
                    '@kbench.task(name="Reinmann Architecture Dialogue with Claude Sonnet 5.5", description="In-depth consultation on building an autonomous frontier mathematics discovery engine")\n'
                    'def consult_sonnet_architecture(llm) -> None:\n'
                    '    print("=== PROJECT REINMANN: ARCHITECTURAL DIALOGUE WITH CLAUDE SONNET 5.5 ===")\n'
                    '    print("Consultant: Claude Sonnet 5.5 (anthropic/claude-sonnet-5-5@default)")\n'
                    '    print("=" * 80)\n'
                    '    response = llm.prompt(SONNET_DIALOGUE_PROMPT)\n'
                    '    print("\\n" + "=" * 80)\n'
                    '    print("CLAUDE SONNET 5.5 ARCHITECTURAL BLUEPRINT & CONSULTATION:")\n'
                    '    print("=" * 80)\n'
                    '    print(response)\n'
                    '    print("=" * 80)\n'
                    '    \n'
                    '    with open("claude_sonnet_55_discovery_blueprint.md", "w", encoding="utf-8") as f:\n'
                    '        f.write(str(response))\n'
                    '    print("Blueprint saved to claude_sonnet_55_discovery_blueprint.md")\n\n'
                    'sonnet_model = kbench.kaggle.models.load_model("anthropic/claude-sonnet-5-5@default")\n'
                    'consult_sonnet_architecture.evaluate(grid={"llm": [sonnet_model]})\n'
                )
            }
        ],
        "metadata": {
            "jupytext": {
                "cell_metadata_filter": "-all",
                "main_language": "python",
                "notebook_metadata_filter": "-all"
            },
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3"
            },
            "language_info": {
                "name": "python",
                "version": "3.10.12"
            }
        },
        "nbformat": 4,
        "nbformat_minor": 5
    }

    OUTPUT_NB.write_text(json.dumps(notebook_content, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Generated Sonnet Dialogue Notebook at {OUTPUT_NB} (size: {len(OUTPUT_NB.read_text())} chars).")

if __name__ == "__main__":
    generate()
