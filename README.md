# AMS (Agentic Math System) — Zero-Escape Lean 4.34 Proof-DAG Engine

**AMS (Agentic Math System)** is an autonomous, kernel-verified **Lean 4.34.1 + Mathlib** Proof-DAG research engine designed for formalizing computational complexity theory (`P`, `NP`, `P/poly`, `SAT ∈ NP`, `P ⊆ P/poly`, Shannon counting bounds, Cook–Levin reductions, and circuit lower bounds) with strict anti-reward-hacking guarantees.

## Key Guarantees (Zero-Escape Architecture)

1. **Cryptographic Target Immutability:**
   - [Statement.lean](proofs/pvsnp_v6_lean/Statement.lean) (defining `P`, `NP`, `P/poly`, `ComputesB2`, `P_ne_NP`, `P_eq_NP` over Mathlib's `Turing.TM2ComputableInPolyTime`) and [lakefile.toml](proofs/pvsnp_v6_lean/lakefile.toml) are SHA-256 verified before and during every submission.
2. **Zero-Sorry Complexity Spine (`0` `sorry`, standard axioms only):**
   - [Problems.lean](proofs/pvsnp_v6_lean/PvsNP/Problems.lean): concrete 2-bit CNF-SAT language (`satLang`) and witness characterization.
   - [Bridge.lean](proofs/pvsnp_v6_lean/PvsNP/Bridge.lean): kernel-verified bridge connecting `satLang` circuit lower bounds to `Statement.P_ne_NP` (`p_ne_np_of_sat_spine`).
   - [TM2Lib.lean](proofs/pvsnp_v6_lean/PvsNP/TM2Lib.lean): polynomial output-length bounds (`tm2_polytime_output_length_bound`), sequential composition (`compTM2ComputableInPolyTime`), and closure combinators for `FinTM2`.
3. **Gate 1–6 Submission Wall & Gate 4.5 Anti-Vacuity:**
   - Unanchored side lemmas are rejected at Gate 4 (`DIRECT_CLOSE` or 2–4 subgoal `VERIFIED_REDUCTION` only).
   - **Gate 4.5 Anti-Vacuity** runs kernel refutation probes (`__Falsify`), tautological subgoal checks (`__TautProbe`), and definitional restatement checks (`__TrivProbe`) on every subgoal.
   - Automated Modus Ponens closure (`try_propagate_closures`) propagates verified leaf closures up the Proof DAG inside Lean 4.
4. **Barrier-Aware Discovery Loop:**
   - Anti-surrender prompt discipline, `[BARRIER_CHECK]` (Relativization / Natural Proofs / Algebrization), `[PYTHON_SCRATCHPAD]` small-`n` empirical falsification, and automatic injection of referenced verified `def`/`abbrev`/`structure` bodies from promoted `PvsNP.Verified.*` modules.

## Repository Layout

```text
proofs/pvsnp_v6_lean/          # Lean 4.34.1 + Mathlib formal complexity project
  Statement.lean               # SHA-256 locked P, NP, P/poly, ComputesB2 definitions
  Challenge.lean               # Unconditional target theorems
  PvsNP/Core.lean              # Base circuit & TM2 helper lemmas
  PvsNP/Problems.lean          # Concrete CNF-SAT (`satLang`) specification
  PvsNP/Bridge.lean            # `satLang` lower-bound -> `P_ne_NP` spine
  PvsNP/TM2Lib.lean            # Polytime FinTM2 composition & output bounds
  PvsNP/Verified/              # Autonomously promoted, kernel-verified Lean 4 modules
src/reinmann/experiments/
  p_vs_np_v6_kernel_engine.py  # Gate 1–6 + Gate 4.5 Lean 4 kernel submission wall
  p_vs_np_v7_proof_dag.py      # ProofDAG scheduler, explorer, and anti-lobbying feedback
scripts/
  run_p_vs_np_v7_focused.py    # Focused multi-worker V7 runner & dev digest generator
  run_p_vs_np_v7_24x7.ps1      # 24/7 watchdog supervisor
tests/
  test_p_vs_np_v7_zero_escape.py
  test_formal_verification_gate.py
```

## Verification

### Build the Lean 4 Spine
```powershell
cd proofs\pvsnp_v6_lean
lake build Statement PvsNP Challenge
```

### Run the Verification & Anti-Vacuity Test Suite
```powershell
.venv\Scripts\python.exe -m pytest tests/test_p_vs_np_v7_zero_escape.py tests/test_formal_verification_gate.py -v
```

## Current Verified Status

| Metric | Value |
| --- | --- |
| Lean Toolchain | `Lean 4.34.1` + `Mathlib` |
| Core Spine (`0 sorry`, standard axioms) | `Statement.lean`, `Problems.lean`, `Bridge.lean`, `TM2Lib.lean` |
| Autonomously Promoted Lean Modules | `26` (`PvsNP/Verified/V_V7_*.lean`) |
| Proof-DAG Nodes (`closed` / `total`) | `7` / `46` |
| Kernel & Anti-Vacuity Pytest Suite | `13 passed, 0 failed` |
| License | [MIT](LICENSE) |

