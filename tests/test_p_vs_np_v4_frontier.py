"""Verification tests for REINMANN V4: exact rational Gate-Elimination LP,
semantic Lean 4 theorems over B2Circuit/V4Semantics, Strategist anti-loop governance,
and end-to-end V4 multi-wave execution.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import time
import unittest
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
SCRIPTS_DIR = ROOT / "scripts"
for _p in (str(SRC_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from reinmann.core.response import Extracted, ParseStatus
from reinmann.experiments.p_vs_np_frontier_governance import (
    _V4_FOUNDATIONS_SYMBOLS,
    CompositionalLeanLibrary,
    FrontierGoalTree,
    _v4_semantic_frontier_nodes,
    check_trivial_bound_saturation,
    verify_kernel_axiom_output,
)
from reinmann.experiments.p_vs_np_gate_elim_lp import (
    EliminationCase,
    PotentialSpec,
    canonical_reference_case_systems,
    coerce_transition_system,
    solve_gate_elim_potential_lp,
)
from reinmann.experiments.p_vs_np_hypothesis_engine import (
    FrontierHypothesis,
    evaluate_workbench_hypothesis,
)
from reinmann.experiments.p_vs_np_strategist import (
    STRATEGY_MODES,
    FrontierStrategist,
    classify_failure_cause,
)
from reinmann.llm.base import Request, Usage
from reinmann.llm.providers.nvidia_nim import NvidiaNimModel
from scripts.run_p_vs_np_frontier_research import reconcile_frontier_state, run_frontier_research


# ---------------------------------------------------------------------------
# Sorry-free Lean 4 proofs matching V4 locked semantic theorem contracts
# ---------------------------------------------------------------------------

PROOF_V4_B2_TRICHOTOMY = """\
import FrontierLean.B2Circuit
import FrontierLean.V4Semantics

open FrontierLean.B2Circuit
open FrontierLean.V4Semantics

theorem v4_b2_gate_trichotomy (fn : Fin 16) :
    isDegenerateOp fn = true ∨
    (isAffineOp fn = true ∧ (fn = xorOp false ∨ fn = xorOp true)) ∨
    (isAffineOp fn = false ∧
      (∃ b : Bool, ∀ y : Bool, evalOp fn b y = evalOp fn b false) ∧
      (∃ b : Bool, ∀ x : Bool, evalOp fn x b = evalOp fn false b)) := by
  revert fn
  decide
"""

PROOF_V4_EVALGATES_UNUSED_WIRE = """\
import FrontierLean.B2Circuit
import FrontierLean.V4Semantics

open FrontierLean.B2Circuit
open FrontierLean.V4Semantics

theorem v4_evalGates_unused_wire
    (w : Nat) (gs : List B2Gate) (ws1 ws2 : List Bool)
    (hlen : ws1.length = ws2.length)
    (hout : outDegreeAux w gs = 0)
    (hagree : ∀ k, k ≠ w → ws1.getD k false = ws2.getD k false) :
    ∀ k, k ≠ w → (evalGates ws1 gs).getD k false = (evalGates ws2 gs).getD k false := by
  induction gs generalizing ws1 ws2 with
  | nil =>
      simp only [evalGates]
      exact hagree
  | cons g gs ih =>
      simp only [outDegreeAux] at hout
      have hl : g.lhs ≠ w := by
        intro h
        simp [h] at hout
      have hr : g.rhs ≠ w := by
        intro h
        simp [h] at hout
      have hout_tail : outDegreeAux w gs = 0 := by
        have hbl : (g.lhs == w) = false := beq_false_of_ne hl
        have hbr : (g.rhs == w) = false := beq_false_of_ne hr
        simp [hbl, hbr] at hout
        exact hout
      simp only [evalGates]
      have hva : ws1.getD g.lhs false = ws2.getD g.lhs false := hagree g.lhs hl
      have hvb : ws1.getD g.rhs false = ws2.getD g.rhs false := hagree g.rhs hr
      rw [hva, hvb]
      apply ih
      · simp [List.length_append, hlen]
      · exact hout_tail
      · intro k hk
        by_cases hkl : k < ws1.length
        · have hkl2 : k < ws2.length := hlen ▸ hkl
          have hka := hagree k hk
          simp only [List.getD] at hka ⊢
          rw [List.getElem?_append_left hkl, List.getElem?_append_left hkl2]
          exact hka
        · have hge1 : ws1.length ≤ k := Nat.le_of_not_lt hkl
          have hge2 : ws2.length ≤ k := hlen ▸ hge1
          simp only [List.getD]
          rw [List.getElem?_append_right hge1, List.getElem?_append_right hge2, hlen]
"""

PROOF_V4_FIX_WIRE_IN_GATE_EVAL = """\
import FrontierLean.B2Circuit
import FrontierLean.V4Semantics

open FrontierLean.B2Circuit
open FrontierLean.V4Semantics

theorem v4_fixWireInGate_eval
    (target : Nat) (val : Bool) (g : B2Gate) (ws1 ws2 : List Bool)
    (ht : ws2.getD target false = val)
    (hagree : ∀ k, k ≠ target → ws1.getD k false = ws2.getD k false) :
    evalOp (fixWireInGate target val g).fn (ws1.getD g.lhs false) (ws1.getD g.rhs false) =
    evalOp g.fn (ws2.getD g.lhs false) (ws2.getD g.rhs false) := by
  simp only [fixWireInGate]
  by_cases hl : g.lhs = target <;> by_cases hr : g.rhs = target
  · have hbl : (g.lhs == target) = true := beq_iff_eq.mpr hl
    have hbr : (g.rhs == target) = true := beq_iff_eq.mpr hr
    simp only [hbl, hbr, ↓reduceIte, evalOp_fixRhsOp, evalOp_fixLhsOp]
    rw [hl, hr, ht]
  · have hbl : (g.lhs == target) = true := beq_iff_eq.mpr hl
    have hbr : (g.rhs == target) = false := beq_false_of_ne hr
    simp only [hbl, hbr, ↓reduceIte, Bool.false_eq_true, evalOp_fixLhsOp]
    rw [hl, ht, hagree g.rhs hr]
  · have hbl : (g.lhs == target) = false := beq_false_of_ne hl
    have hbr : (g.rhs == target) = true := beq_iff_eq.mpr hr
    simp only [hbl, hbr, ↓reduceIte, Bool.false_eq_true, evalOp_fixRhsOp]
    rw [hr, ht, hagree g.lhs hl]
  · have hbl : (g.lhs == target) = false := beq_false_of_ne hl
    have hbr : (g.rhs == target) = false := beq_false_of_ne hr
    simp only [hbl, hbr, ↓reduceIte, Bool.false_eq_true]
    rw [hagree g.lhs hl, hagree g.rhs hr]
"""

PROOF_V4_INDUCTIVE_DROP = """\
import FrontierLean.B2Circuit
import FrontierLean.V4Semantics

open FrontierLean.B2Circuit
open FrontierLean.V4Semantics

theorem v4_inductive_gate_drop_to_rational_bound
    (P : ∀ n : Nat, (List Bool → Bool) → Prop)
    (num den n0 : Nat)
    (hstep : ∀ n : Nat, n0 < n → ∀ f : List Bool → Bool, P n f → ∀ c : B2Circuit n, ValidCircuit c → Computes c f →
      ∃ n' : Nat, ∃ f' : List Bool → Bool, ∃ c' : B2Circuit n',
        n0 ≤ n' ∧ n' < n ∧ P n' f' ∧ ValidCircuit c' ∧ Computes c' f' ∧
        den * c.gates.length + num * n' ≥ den * c'.gates.length + num * n) :
    ∀ n : Nat, ∀ f : List Bool → Bool, P n f → RationalB2LowerBound n num den (num * n0) f := by
  intro n
  induction n using Nat.strongRecOn with
  | ind n ih =>
      intro f hP c hval hcomp
      by_cases hle : n ≤ n0
      · have hmul : num * n ≤ num * n0 := Nat.mul_le_mul_left num hle
        omega
      · have hn0 : n0 < n := by omega
        obtain ⟨n', f', c', _, hlt, hP', hval', hcomp', hineq⟩ := hstep n hn0 f hP c hval hcomp
        have hrec := ih n' hlt f' hP' c' hval' hcomp'
        omega
"""


def _build_essential_outdegree_proof(dep_unused_module: str) -> str:
    return f"""\
import FrontierLean.B2Circuit
import FrontierLean.V4Semantics
import {dep_unused_module}

open FrontierLean.B2Circuit
open FrontierLean.V4Semantics

theorem v4_essential_var_outdegree_pos
    {{n : Nat}} (c : B2Circuit n) (f : List Bool → Bool) (i : Nat)
    (hcomp : Computes c f) (hi : i < n) (hess : essentialVar n f i) :
    outDegree c i ≥ 1 := by
  obtain ⟨xs, hxs, hneq⟩ := hess
  by_cases hpos : outDegree c i ≥ 1
  · exact hpos
  · have hout0 : outDegree c i = 0 := by omega
    unfold outDegree at hout0
    have hco : c.output ≠ i := by
      intro h
      simp [h] at hout0
    have hbc : (c.output == i) = false := beq_false_of_ne hco
    rw [hbc] at hout0
    simp only [Bool.false_eq_true, ↓reduceIte, Nat.zero_add] at hout0
    let ws1 := xs.set i false
    let ws2 := xs.set i true
    have hlen1 : ws1.length = n := by simp [ws1, hxs]
    have hlen2 : ws2.length = n := by simp [ws2, hxs]
    have hlen : ws1.length = ws2.length := by rw [hlen1, hlen2]
    have hagree : ∀ k, k ≠ i → ws1.getD k false = ws2.getD k false := by
      intro k hk
      have hik : i ≠ k := hk.symm
      simp only [ws1, ws2, List.getD]
      rw [List.getElem?_set_ne (l := xs) (h := hik), List.getElem?_set_ne (l := xs) (h := hik)]
    have heq_out := v4_evalGates_unused_wire i c.gates ws1 ws2 hlen hout0 hagree c.output hco
    have h1 : evalCircuit c ws1 = f ws1 := hcomp ws1 hlen1
    have h2 : evalCircuit c ws2 = f ws2 := hcomp ws2 hlen2
    have hce : evalCircuit c ws1 = evalCircuit c ws2 := heq_out
    rw [h1, h2] at hce
    exact False.elim (hneq hce)
"""


def _lp_31_10_workbench_test() -> dict:
    return {
        "tool": "gate_elim_lp",
        "potentials": [
            {"name": "credit_31", "kind": "zero_at_start", "init_per_gate": 0.0, "max_weight": 2.0}
        ],
        "cases": [
            {
                "case_id": "c1",
                "description": "4 gates eliminated while borrowing 9 units of credit",
                "delta_gates": 4,
                "delta_vars": 1,
                "delta_potentials": {"credit_31": -9.0},
            },
            {
                "case_id": "c2",
                "description": "3 gates eliminated while releasing 1 unit of credit",
                "delta_gates": 3,
                "delta_vars": 1,
                "delta_potentials": {"credit_31": 1.0},
            },
            {
                "case_id": "c3",
                "description": "4 gates eliminated with zero net credit transfer",
                "delta_gates": 4,
                "delta_vars": 1,
                "delta_potentials": {"credit_31": 0.0},
            },
        ],
        "metric": "optimal_rate",
        "relation": "ge",
        "predicted": 3.1,
    }


def _lp_10_3_gate_bounded_workbench_test() -> dict:
    return {
        "tool": "gate_elim_lp",
        "potentials": [
            {"name": "p_bounded", "kind": "gate_bounded", "init_per_gate": 0.5, "max_weight": 2.0}
        ],
        "cases": [
            {
                "case_id": "gb_c1",
                "description": "Upper stress probe consuming 1 unit of gate-bounded potential",
                "delta_gates": 4,
                "delta_vars": 1,
                "delta_potentials": {"p_bounded": -1.0},
            },
            {
                "case_id": "gb_c2",
                "description": "Upper stress probe creating 3 units of gate-bounded potential",
                "delta_gates": 3,
                "delta_vars": 1,
                "delta_potentials": {"p_bounded": 3.0},
            },
            {
                "case_id": "gb_c3",
                "description": "Upper stress probe neutral 4-gate elimination",
                "delta_gates": 4,
                "delta_vars": 1,
                "delta_potentials": {"p_bounded": 0.0},
            },
        ],
        "metric": "optimal_rate",
        "relation": "ge",
        "predicted": 3.3,
    }


class _V4MockModel:
    model_id = "mock-v4-nim"

    def health(self) -> dict:
        return {"ok": True, "model_id": self.model_id}

    def generate(self, req: Request) -> tuple[Extracted, Usage]:
        sys_t = req.system or ""
        prompt_t = req.prompt or ""

        if "You are R:ADVERSARY" in sys_t:
            txt = (
                "VERDICT: PASS\n"
                "CRITIQUE: Exact semantic Lean 4 proof and rational LP inequalities verified.\n"
                "BARRIERS: RELATIVIZING=PASS; NATURAL_PROOFS=PASS; ALGEBRIZING=PASS"
            )
            return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(30, 30)

        if "GOAL-DIRECTED TREE MODE" in sys_t:
            requested_ids = re.findall(r'goal_node_id:\s*"([^"]+)"', prompt_t)
            hyps = []
            for nid in requested_ids:
                if nid == "V4_T3_CERTIFY_3N_LP_TRANSITION_SYSTEM":
                    ref = canonical_reference_case_systems()["amortized_credit_demo"]
                    hyps.append({
                        "goal_node_id": nid,
                        "track": "GATE_ELIM_LP",
                        "title": "Exact 7/2 B2 Gate-Elimination Potential Transition Certificate",
                        "claim": (
                            "An amortized B2 gate-elimination transition system with delayed quadratic credit "
                            "certifies exact rational lower bound rate 7/2 via Charnes-Cooper LP."
                        ),
                        "barrier_analysis": "NC-17..NC-22: Explicit amortized gate-elimination potential proof over B2 circuits.",
                        "workbench_test": {
                            "tool": "gate_elim_lp",
                            "potentials": ref["potentials"],
                            "cases": ref["cases"],
                            "metric": "optimal_rate",
                            "relation": "ge",
                            "predicted": 3.5,
                        },
                    })
                elif nid == "V4_T1_EVALGATES_UNUSED_WIRE":
                    hyps.append({
                        "goal_node_id": nid,
                        "track": "SYMBOLIC_AND_LEAN4",
                        "title": "evalGates Preservation Across Unused Wires",
                        "claim": "Whenever wire w has zero outDegreeAux across gs, modifying wire w preserves evalGates at all wires k != w.",
                        "barrier_analysis": "NC-17..NC-22: Structural induction on B2Circuit gate lists.",
                        "workbench_test": None,
                    })
                elif nid == "V4_T1_FIX_WIRE_IN_GATE_EVAL":
                    hyps.append({
                        "goal_node_id": nid,
                        "track": "SYMBOLIC_AND_LEAN4",
                        "title": "fixWireInGate Semantic Equivalence Under Restriction",
                        "claim": "Replacing references to target wire with fixLhsOp/fixRhsOp preserves gate output when target equals val.",
                        "barrier_analysis": "NC-17..NC-22: Exhaustive boolean specialization soundness lemma.",
                        "workbench_test": None,
                    })
                elif nid == "V4_T1_B2_EXHAUSTIVE_CLASSIFICATION":
                    hyps.append({
                        "goal_node_id": nid,
                        "track": "SYMBOLIC_AND_LEAN4",
                        "title": "Exhaustive 16-Op B2 Gate Trichotomy",
                        "claim": "Every B2 operator is degenerate, affine XOR/XNOR, or genuinely non-affine quadratic with killing inputs on both sides.",
                        "barrier_analysis": "NC-17..NC-22: Explicit finite classification of all 16 binary Boolean operators.",
                        "workbench_test": None,
                    })
                elif nid == "V4_T2_INDUCTIVE_DROP_TO_RATIONAL_BOUND":
                    hyps.append({
                        "goal_node_id": nid,
                        "track": "SYMBOLIC_AND_LEAN4",
                        "title": "Strong Induction From Rational Potential Step to Universal B2 Lower Bound",
                        "claim": "Any step lemma dropping denominator-scaled size + potential yields RationalB2LowerBound universally over all n.",
                        "barrier_analysis": "NC-17..NC-22: Universal well-founded induction schema over valid B2 circuits.",
                        "workbench_test": None,
                    })
                elif nid == "V4_T2_ESSENTIAL_VAR_OUTDEGREE_POS":
                    hyps.append({
                        "goal_node_id": nid,
                        "track": "SYMBOLIC_AND_LEAN4",
                        "title": "Essential Variable Must Have Positive Fan-Out in Any B2 Circuit",
                        "claim": "If coordinate i is essential for f and c computes f validly, then outDegree c i >= 1.",
                        "barrier_analysis": "NC-17..NC-22: Compositional proof importing v4_evalGates_unused_wire.",
                        "workbench_test": None,
                    })
                elif nid == "V4_T2_RESTRICT_CIRCUIT_SEMANTICS":
                    hyps.append({
                        "goal_node_id": nid,
                        "track": "SYMBOLIC_AND_LEAN4",
                        "title": "Input Restriction Preserves Circuit Semantics",
                        "claim": "Restricting primary input i to constant val produces restrictCircuitInput computing restrictFunc f i val.",
                        "barrier_analysis": "NC-17..NC-22: Structural wire restriction over B2 circuits.",
                        "workbench_test": None,
                    })
                else:
                    hyps.append({
                        "goal_node_id": nid,
                        "track": "SYMBOLIC_AND_LEAN4",
                        "title": f"Constant Gate Elimination Shrink Lemma for {nid}",
                        "claim": f"Removing a constant gate indexed within valid B2 gates reduces length by one ({nid}).",
                        "barrier_analysis": "NC-17..NC-22: Structural gate list elimination over B2 circuits.",
                        "workbench_test": None,
                    })
            txt = json.dumps({"hypotheses": hyps})
            return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(50, 60)

        if "REINMANN V4 FRONTIER ATTACK MODE" in sys_t:
            is_upper = "[WING ROLE]: UPPER_WING" in prompt_t
            m_wave = re.search(r"\[WAVE\]:\s*(\d+)", prompt_t)
            w_num = int(m_wave.group(1)) if m_wave else 1
            if is_upper:
                hyps = [{
                    "track": "GATE_ELIM_LP",
                    "title": f"Upper Wing Stress Probe on Gate-Bounded Potential Wave {w_num}",
                    "claim": f"Upper-wing gate-bounded potential stress test achieves certified rate 10/3 >= 3.3 at wave {w_num}.",
                    "barrier_analysis": "NC-17..NC-22: Exact rational adversarial Charnes-Cooper LP audit.",
                    "workbench_test": _lp_10_3_gate_bounded_workbench_test(),
                }]
            else:
                hyps = [{
                    "track": "GATE_ELIM_LP",
                    "title": f"Amortized 31/10 Charnes-Cooper Potential System Wave {w_num}",
                    "claim": f"Balanced delayed credit transition rules certify exact rational gate-elimination rate 31/10 >= 3.1 at wave {w_num}.",
                    "barrier_analysis": "NC-17..NC-22: Explicit potential conservation and rational LP verification.",
                    "workbench_test": _lp_31_10_workbench_test(),
                }]
            txt = json.dumps({"hypotheses": hyps})
            return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(45, 55)

        if "You are R:MATHEMATICIAN" in sys_t:
            m_cid = re.search(r"\[CLAIM_ID\]:\s*([^\s<\r\n]+)", sys_t)
            cid = m_cid.group(1) if m_cid else "MOCK_CLAIM"
            ch_tag = "[CHALLENGE_TO_LOWER_WING]" if "[CHALLENGE_TO_LOWER_WING]" in sys_t else "[CHALLENGE_TO_UPPER_WING]"
            imported_mods = re.findall(r"(FrontierLean\.Verified\.[A-Za-z0-9_]+)", sys_t + "\n" + prompt_t)
            m_leaf = re.search(r"\[GOAL TREE LEAF\]:\s*([A-Za-z0-9_]+)", prompt_t)
            leaf_id = m_leaf.group(1) if m_leaf else ""

            lean_block = ""
            if leaf_id == "V4_T1_B2_EXHAUSTIVE_CLASSIFICATION":
                lean_block = PROOF_V4_B2_TRICHOTOMY
            elif leaf_id == "V4_T1_EVALGATES_UNUSED_WIRE":
                lean_block = PROOF_V4_EVALGATES_UNUSED_WIRE
            elif leaf_id == "V4_T1_FIX_WIRE_IN_GATE_EVAL":
                lean_block = PROOF_V4_FIX_WIRE_IN_GATE_EVAL
            elif leaf_id == "V4_T2_INDUCTIVE_DROP_TO_RATIONAL_BOUND":
                lean_block = PROOF_V4_INDUCTIVE_DROP
            elif leaf_id == "V4_T2_ESSENTIAL_VAR_OUTDEGREE_POS":
                dep_mod = imported_mods[0] if imported_mods else "FrontierLean.B2Circuit"
                lean_block = _build_essential_outdegree_proof(dep_mod)

            lean_section = f"[LEAN4_PROOF]:\n```lean\n{lean_block.strip()}\n```\n" if lean_block else ""
            txt = (
                f"[CLAIM_ID]: {cid}\n"
                "[STATEMENT]: Verified B2 circuit semantic lemma or exact Charnes-Cooper LP inequality.\n"
                "[ARGUMENT]: Exact symbolic potential check and formal semantic deduction hold.\n"
                "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
                "mu, w = sp.symbols('mu w')\n"
                "res = sp.simplify((4 - 9*w) - (3 + w))\n"
                "sol = sp.solve(res, w)\n"
                "RESULT_VALUE = sp.Rational(31, 10) if sol else sp.Rational(7, 2)\n"
                "VERIFIED = bool(len(sol) == 1)\n```\n"
                f"{lean_section}"
                f"{ch_tag}: Verify independent dual bottleneck tightness.\n"
                "[CONCLUSION]: \\boxed{VERIFIED}"
            )
            return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(80, 120)

        # Fallback for repair pass (return minimal valid code block so fast fail on unsupported T2 leaves)
        txt = "[LEAN4_PROOF]:\n```lean\n-- no repair available\n```"
        return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(20, 10)


class TestPvsNPV4Frontier(unittest.TestCase):
    def test_01_gate_elim_lp_exact_rational_and_anti_cheating(self) -> None:
        canonical = canonical_reference_case_systems()

        res_2n = solve_gate_elim_potential_lp(
            canonical["schnorr_2n_baseline"]["potentials"],
            canonical["schnorr_2n_baseline"]["cases"],
        )
        self.assertTrue(res_2n.sound)
        self.assertEqual(res_2n.optimal_rate_exact, "2/1")
        self.assertEqual(res_2n.alpha_exact, "1/1")

        res_3n = solve_gate_elim_potential_lp(
            canonical["dk_3n_baseline"]["potentials"],
            canonical["dk_3n_baseline"]["cases"],
        )
        self.assertTrue(res_3n.sound)
        self.assertEqual(res_3n.optimal_rate_exact, "3/1")
        self.assertEqual(res_3n.alpha_exact, "1/1")

        amortized = solve_gate_elim_potential_lp(
            canonical["amortized_credit_demo"]["potentials"],
            canonical["amortized_credit_demo"]["cases"],
        )
        self.assertTrue(amortized.sound)
        self.assertEqual(amortized.optimal_rate_exact, "7/2")
        self.assertEqual(amortized.alpha_exact, "1/1")
        self.assertEqual(amortized.weights_exact["delayed_quad_credit"], "1/2")

        # gate_bounded test: init_per_gate = 1/2, r = 1/4 => alpha = 8/9, w = 2/9, mu = 10/3
        gb_res = solve_gate_elim_potential_lp(
            [PotentialSpec(name="p_bounded", kind="gate_bounded", init_per_gate=0.5, max_weight=2.0)],
            [
                EliminationCase("c1", "drop 4 consume 1", 4, 1, {"p_bounded": -1.0}),
                EliminationCase("c2", "drop 3 create 3", 3, 1, {"p_bounded": 3.0}),
                EliminationCase("c3", "drop 4 neutral", 4, 1, {"p_bounded": 0.0}),
            ],
        )
        self.assertTrue(gb_res.sound)
        self.assertTrue(gb_res.certified_exact_rational)
        self.assertEqual(gb_res.optimal_rate_exact, "10/3")
        self.assertEqual(gb_res.alpha_exact, "8/9")
        self.assertEqual(gb_res.weights_exact["p_bounded"], "2/9")
        self.assertEqual(Fraction(gb_res.optimal_num, gb_res.optimal_den), Fraction(10, 3))

        # Exact 31/10 rational frontier test
        f31_pots = [PotentialSpec(name="credit_31", kind="zero_at_start", init_per_gate=0.0, max_weight=2.0)]
        f31_cases = [
            EliminationCase("c1", "drop 4 spend 9", 4, 1, {"credit_31": -9.0}),
            EliminationCase("c2", "drop 3 earn 1", 3, 1, {"credit_31": 1.0}),
            EliminationCase("c3", "drop 4 zero", 4, 1, {"credit_31": 0.0}),
        ]
        f31_res = solve_gate_elim_potential_lp(f31_pots, f31_cases)
        self.assertTrue(f31_res.sound)
        self.assertEqual(f31_res.optimal_rate_exact, "31/10")
        tight_ids = {c["case_id"] for c in f31_res.tight_bottleneck_cases}
        self.assertTrue({"c1", "c2"}.issubset(tight_ids))

        # Anti-cheating audits (each invalid condition uses >=3 valid-metadata cases unless testing <3)
        too_few = solve_gate_elim_potential_lp(
            f31_pots, [EliminationCase("only1", "single case", 4, 1, {"credit_31": 0.0})]
        )
        self.assertFalse(too_few.sound)
        self.assertEqual(too_few.rejection_code, "UNSOUND_TOO_FEW_CASES")

        bad_dv = solve_gate_elim_potential_lp(
            f31_pots,
            [
                EliminationCase("dv1", "zero vars", 3, 0, {"credit_31": -1.0}),
                EliminationCase("dv2", "ok vars A", 3, 1, {"credit_31": 1.0}),
                EliminationCase("dv3", "ok vars B", 4, 1, {"credit_31": 0.0}),
            ],
        )
        self.assertFalse(bad_dv.sound)
        self.assertEqual(bad_dv.rejection_code, "UNSOUND_DELTA_VARS_RANGE")

        bad_dg = solve_gate_elim_potential_lp(
            f31_pots,
            [
                EliminationCase("dg1", "huge gates", 25, 1, {"credit_31": -1.0}),
                EliminationCase("dg2", "ok gates A", 3, 1, {"credit_31": 1.0}),
                EliminationCase("dg3", "ok gates B", 4, 1, {"credit_31": 0.0}),
            ],
        )
        self.assertFalse(bad_dg.sound)
        self.assertEqual(bad_dg.rejection_code, "UNSOUND_DELTA_GATES_RANGE")

        zero_init_gb = solve_gate_elim_potential_lp(
            [PotentialSpec(name="zero_gb", kind="gate_bounded", init_per_gate=0.0, max_weight=2.0)],
            [
                EliminationCase("zg1", "case 1", 4, 1, {"zero_gb": -1.0}),
                EliminationCase("zg2", "case 2", 3, 1, {"zero_gb": 1.0}),
                EliminationCase("zg3", "case 3", 4, 1, {"zero_gb": 0.0}),
            ],
        )
        self.assertFalse(zero_init_gb.sound)
        self.assertEqual(zero_init_gb.rejection_code, "UNSOUND_ZERO_INIT_GATE_BOUNDED")

        monotone_free = solve_gate_elim_potential_lp(
            [PotentialSpec(name="free_money", kind="zero_at_start", init_per_gate=0.0, max_weight=2.0)],
            [
                EliminationCase("mf1", "always gain 1", 3, 1, {"free_money": 1.0}),
                EliminationCase("mf2", "always gain 2", 3, 1, {"free_money": 2.0}),
                EliminationCase("mf3", "gain zero", 4, 1, {"free_money": 0.0}),
            ],
        )
        self.assertFalse(monotone_free.sound)
        self.assertEqual(monotone_free.rejection_code, "UNSOUND_MONOTONE_FREE_POTENTIAL")

        # evaluate_workbench_hypothesis GATE_ELIM_LP dispatch
        hyp_ok = FrontierHypothesis(
            hypothesis_id="V4_LP_TEST_OK",
            wave=1,
            track="GATE_ELIM_LP",
            wing="LOWER_WING",
            title="Exact 31/10 Gate Elimination Potential LP",
            claim="Certifies amortized gate-elimination potential drop of exact rational rate 31/10.",
            convention_id="B2_CHARNES_COOPER_LP",
            workbench_test=_lp_31_10_workbench_test(),
        )
        wb_ok = evaluate_workbench_hypothesis(hyp_ok)
        self.assertTrue(wb_ok.executed, msg=wb_ok.witness_summary)
        self.assertEqual(wb_ok.status, "CONFIRMED", msg=wb_ok.counterexample or wb_ok.witness_summary)
        self.assertEqual(wb_ok.artifact_payload["optimal_rate_exact"], "31/10")

        hyp_bad = FrontierHypothesis(
            hypothesis_id="V4_LP_TEST_BAD",
            wave=1,
            track="GATE_ELIM_LP",
            wing="LOWER_WING",
            title="Unsound Single-Case LP",
            claim="Attempts to bypass anti-cheating check with only one elimination case.",
            convention_id="B2_CHARNES_COOPER_LP",
            workbench_test={
                "tool": "gate_elim_lp",
                "potentials": [{"name": "credit_31", "kind": "zero_at_start", "init_per_gate": 0.0, "max_weight": 2.0}],
                "cases": [
                    {"case_id": "only1", "description": "drop 5", "delta_gates": 5, "delta_vars": 1, "delta_potentials": {"credit_31": 0.0}},
                ],
                "metric": "optimal_rate",
                "relation": "ge",
                "predicted": 5.0,
            },
        )
        wb_bad = evaluate_workbench_hypothesis(hyp_bad)
        self.assertEqual(wb_bad.status, "REFUTED")
        self.assertIn("UNSOUND_TOO_FEW_CASES", wb_bad.counterexample)

    def test_02_v4_semantics_and_real_lean4_proofs_with_contract(self) -> None:
        v4_nodes = {n.node_id: n for n in _v4_semantic_frontier_nodes()}
        lean_nodes = [n for n in v4_nodes.values() if n.track == "SYMBOLIC_AND_LEAN4" and n.target_lean_signature]
        self.assertEqual(len(lean_nodes), 7)

        with tempfile.TemporaryDirectory() as tmpdir:
            lib_root = Path(tmpdir) / "lean_v4"
            lean_lib = CompositionalLeanLibrary(lib_root, include_v4_semantics=True)
            lean_lib.ensure_initialized()

            ok_sem, _, out_sem = lean_lib._run_lake_build("FrontierLean.V4Semantics", timeout_s=180)
            self.assertTrue(ok_sem, msg=f"FrontierLean.V4Semantics failed to build:\n{out_sem}")

            # 1) Reject vacuous Nat theorem against locked V4 contract
            n_unused = v4_nodes["V4_T1_EVALGATES_UNUSED_WIRE"]
            vacuous_nat_code = "theorem nat_triv : (2 : Nat) + 2 = 4 := rfl\n"
            res_vac = lean_lib.verify_candidate_module(
                "V4VacuousNat",
                vacuous_nat_code,
                require_b2_grounding=True,
                target_lean_signature=n_unused.target_lean_signature,
                target_theorem_name=n_unused.target_theorem_name,
            )
            self.assertFalse(res_vac.kernel_verified)

            # 2) Real sorry-free proof 1: v4_b2_gate_trichotomy
            n_tri = v4_nodes["V4_T1_B2_EXHAUSTIVE_CLASSIFICATION"]
            res_tri = lean_lib.verify_candidate_module(
                "V4TriProof",
                PROOF_V4_B2_TRICHOTOMY,
                require_b2_grounding=True,
                target_lean_signature=n_tri.target_lean_signature,
                target_theorem_name=n_tri.target_theorem_name,
            )
            self.assertTrue(res_tri.kernel_verified, msg=f"v4_b2_gate_trichotomy failed:\n{res_tri.output}")
            self.assertFalse(res_tri.contains_sorry)

            # 3) Real sorry-free proof 2: v4_evalGates_unused_wire + promote to library
            res_unused = lean_lib.verify_candidate_module(
                "V4UnusedWireProof",
                PROOF_V4_EVALGATES_UNUSED_WIRE,
                require_b2_grounding=True,
                target_lean_signature=n_unused.target_lean_signature,
                target_theorem_name=n_unused.target_theorem_name,
            )
            self.assertTrue(res_unused.kernel_verified, msg=f"v4_evalGates_unused_wire failed:\n{res_unused.output}")
            self.assertFalse(res_unused.contains_sorry)
            promo_unused = lean_lib.promote_verified_module(
                module_stem="V4UnusedWireProof",
                lean_code=PROOF_V4_EVALGATES_UNUSED_WIRE,
                claim_id="CLM_V4_UNUSED",
                goal_node_id=n_unused.node_id,
                title=n_unused.title,
            )
            mod_unused = str(promo_unused["module_name"])

            # 4) Real sorry-free proof 3: v4_fixWireInGate_eval
            n_fix = v4_nodes["V4_T1_FIX_WIRE_IN_GATE_EVAL"]
            res_fix = lean_lib.verify_candidate_module(
                "V4FixWireProof",
                PROOF_V4_FIX_WIRE_IN_GATE_EVAL,
                require_b2_grounding=True,
                target_lean_signature=n_fix.target_lean_signature,
                target_theorem_name=n_fix.target_theorem_name,
            )
            self.assertTrue(res_fix.kernel_verified, msg=f"v4_fixWireInGate_eval failed:\n{res_fix.output}")
            self.assertFalse(res_fix.contains_sorry)

            # 5) Real sorry-free proof 4: v4_inductive_gate_drop_to_rational_bound
            n_ind = v4_nodes["V4_T2_INDUCTIVE_DROP_TO_RATIONAL_BOUND"]
            res_ind = lean_lib.verify_candidate_module(
                "V4InductiveDropProof",
                PROOF_V4_INDUCTIVE_DROP,
                require_b2_grounding=True,
                target_lean_signature=n_ind.target_lean_signature,
                target_theorem_name=n_ind.target_theorem_name,
            )
            self.assertTrue(res_ind.kernel_verified, msg=f"v4_inductive_gate_drop_to_rational_bound failed:\n{res_ind.output}")
            self.assertFalse(res_ind.contains_sorry)

            # 6) Real sorry-free proof 5: v4_essential_var_outdegree_pos (importing promoted Tier-1 module!)
            n_ess = v4_nodes["V4_T2_ESSENTIAL_VAR_OUTDEGREE_POS"]
            ess_code = _build_essential_outdegree_proof(mod_unused)
            res_ess = lean_lib.verify_candidate_module(
                "V4EssOutdegreeProof",
                ess_code,
                require_b2_grounding=True,
                target_lean_signature=n_ess.target_lean_signature,
                target_theorem_name=n_ess.target_theorem_name,
                required_dep_modules=[mod_unused],
            )
            self.assertTrue(res_ess.kernel_verified, msg=f"v4_essential_var_outdegree_pos failed:\n{res_ess.output}")
            self.assertFalse(res_ess.contains_sorry)

    def test_03_strategist_anti_loop_parking_and_phase_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            tree = FrontierGoalTree(tmp / "goal_tree.json", program_name="v4")
            self.assertEqual(tree.program_name, "B2_FRONTIER_V4_SEMANTIC")
            self.assertEqual(len(tree.nodes), 8)
            for nid in (
                "V4_T1_EVALGATES_UNUSED_WIRE",
                "V4_T1_FIX_WIRE_IN_GATE_EVAL",
                "V4_T1_B2_EXHAUSTIVE_CLASSIFICATION",
                "V4_T2_INDUCTIVE_DROP_TO_RATIONAL_BOUND",
            ):
                self.assertEqual(tree.nodes[nid].status, "OPEN")

            strategist = FrontierStrategist(tmp / "strategist_state.json", cooldown_waves=4)
            target_node = "V4_T1_EVALGATES_UNUSED_WIRE"
            dummy_hyp = FrontierHypothesis(
                hypothesis_id="H_PARK_TEST",
                wave=1,
                track="SYMBOLIC_AND_LEAN4",
                wing="LOWER_WING",
                title="Test V4 theorem attempt",
                claim="Proves unused wire preservation lemma in V4Semantics.",
                convention_id="B2_V4_SEMANTIC",
                goal_node_id=target_node,
            )

            out1 = strategist.record_attempt_outcome(1, dummy_hyp, "ADVERSARY_REJECTED_GAP", None, goal_tree=tree, reason="missing witness")
            self.assertIsNone(out1["parked_node"])
            out2 = strategist.record_attempt_outcome(2, dummy_hyp, "ADVERSARY_REJECTED_GAP", None, goal_tree=tree, reason="missing witness")
            self.assertIsNone(out2["parked_node"])
            out3 = strategist.record_attempt_outcome(3, dummy_hyp, "ADVERSARY_REJECTED_GAP", None, goal_tree=tree, reason="missing witness")
            self.assertEqual(out3["parked_node"], target_node)
            self.assertEqual(tree.nodes[target_node].status, "PARKED")
            self.assertEqual(tree.nodes[target_node].cooldown_until_wave, 7)
            self.assertGreaterEqual(tree.summary_dict()["parked_nodes"], 1)

            selected_w4 = [n.node_id for n in tree.select_next_open_leaves(count=4)]
            self.assertNotIn(target_node, selected_w4)

            unparked = tree.unpark_ready_nodes(current_wave=7)
            self.assertIn(target_node, unparked)
            self.assertEqual(tree.nodes[target_node].status, "OPEN")

            # Park all SYMBOLIC_AND_LEAN4 nodes (Tier 3 LP node remains dep-locked) -> Phase 2 LP Frontier Attack
            for nid, node in tree.nodes.items():
                if node.track == "SYMBOLIC_AND_LEAN4":
                    tree.park_node(nid, until_wave=99, reason="test handoff")

            plan = strategist.plan_wave(wave_idx=8, workers=4, goal_tree=tree)
            self.assertEqual(plan.phase, "PHASE_2_LP_FRONTIER_ATTACK")
            self.assertEqual(plan.goal_leaf_slots, 0)
            self.assertEqual(plan.lp_frontier_lower_slots + plan.lp_frontier_upper_slots, 4)

            lp_hyp = FrontierHypothesis(
                hypothesis_id="H_LP_31_10",
                wave=8,
                track="GATE_ELIM_LP",
                wing="LOWER_WING",
                title="Exact 31/10 LP Upgrade",
                claim="Achieves exact rational amortized rate 31/10 via Charnes-Cooper LP.",
                convention_id="B2_CHARNES_COOPER_LP",
                workbench_test=_lp_31_10_workbench_test(),
            )
            wb_lp_31 = SimpleNamespace(
                status="CONFIRMED",
                artifact_payload={
                    "certified_exact_rational": True,
                    "optimal_rate_exact": "31/10",
                    "alpha_exact": "1/1",
                    "weights_exact": {"credit_31": "1/10"},
                    "tight_bottleneck_cases": [{"case_id": "c1"}],
                },
            )

            # Soundness check: ADVERSARY_REJECTED_GAP MUST NOT promote LP rate even if wb_status == CONFIRMED
            rej_out = strategist.record_attempt_outcome(
                8, lp_hyp, "ADVERSARY_REJECTED_GAP", wb_lp_31, goal_tree=tree, reason="deductive gap"
            )
            self.assertFalse(rej_out["lp_improved"])
            self.assertEqual(strategist.best_certified_rate_exact, "0/1")

            # Confirmed hypothesis upgrades rate to 31/10
            lp_out = strategist.record_attempt_outcome(8, lp_hyp, "HYPOTHESIS_CONFIRMED", wb_lp_31, goal_tree=tree)
            self.assertTrue(lp_out["lp_improved"])
            self.assertEqual(lp_out["new_rate_exact"], "31/10")
            self.assertEqual(strategist.best_certified_rate_exact, "31/10")

            # 3-wave stagnation strategy rotation
            mode0 = strategist.strategy_mode
            fail_lp = FrontierHypothesis(
                hypothesis_id="H_LP_FAIL",
                wave=9,
                track="GATE_ELIM_LP",
                wing="UPPER_WING",
                title="Failed LP attempt",
                claim="Non-improving upper wing LP test.",
                convention_id="B2_CHARNES_COOPER_LP",
            )
            for w in (9, 10, 11):
                strategist.plan_wave(wave_idx=w, workers=2, goal_tree=tree)
                strategist.record_attempt_outcome(
                    w, fail_lp, "HYPOTHESIS_REFUTED", SimpleNamespace(status="REFUTED", artifact_payload={}), goal_tree=tree, reason="suboptimal"
                )
            strategist.plan_wave(wave_idx=12, workers=2, goal_tree=tree)
            self.assertNotEqual(strategist.strategy_mode, mode0)
            self.assertIn(strategist.strategy_mode, STRATEGY_MODES)

            self.assertEqual(classify_failure_cause("LEAN_KERNEL_REJECTED", "type mismatch"), "LEAN_SYNTAX_OR_TACTIC")
            self.assertEqual(classify_failure_cause("UNVERIFIED_OPEN", "REJECT_VACUOUS_GOAL_THEOREM"), "CONTRACT_OR_VACUOUS")

    def test_04_end_to_end_v4_multiwave_runner_with_mock_llm(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            reports_dir = tmp / "reports_v4"
            lean_lib_dir = tmp / "lean_v4"
            db_path = reports_dir / "frontier.db"
            kb_path = reports_dir / "p_vs_np_kb.json"

            out = run_frontier_research(
                duration_minutes=10,
                max_waves=2,
                hypotheses_per_wing=0,
                workers=5,
                stagger_s=0.0,
                enable_adversary_review=True,
                enable_literature_check=False,
                enable_inductive_bridge=False,
                inductive_per_wave=0,
                enable_trivial_filter=True,
                enable_goal_tree=True,
                goal_leaves_per_wave=4,
                goal_program="v4",
                lean_lib_dir=lean_lib_dir,
                db_path=db_path,
                reports_dir=reports_dir,
                kb_path=kb_path,
                preverify_v4_foundations=False,
                seed_literature_baseline=False,
                model_override=_V4MockModel(),
            )

            self.assertEqual(out["status"], "COMPLETED")
            self.assertEqual(out["completed_waves"], 2)
            self.assertGreaterEqual(out["outcome_counts"].get("HYPOTHESIS_CONFIRMED", 0), 6)

            self.assertTrue((reports_dir / "frontier_research_report.json").exists())
            self.assertTrue((reports_dir / "frontier_research_live.md").exists())
            self.assertTrue((reports_dir / "strategist_state.json").exists())
            self.assertTrue((reports_dir / "goal_tree.json").exists())
            self.assertTrue((lean_lib_dir / "library_index.json").exists())

            strat_data = json.loads((reports_dir / "strategist_state.json").read_text(encoding="utf-8"))
            self.assertEqual(strat_data["best_certified_rate_exact"], "7/2")

            tree_data = json.loads((reports_dir / "goal_tree.json").read_text(encoding="utf-8"))
            raw_nodes = tree_data["nodes"]
            nodes_map = raw_nodes if isinstance(raw_nodes, dict) else {n["node_id"]: n for n in raw_nodes}
            for req_nid in (
                "V4_T1_B2_EXHAUSTIVE_CLASSIFICATION",
                "V4_T1_EVALGATES_UNUSED_WIRE",
                "V4_T1_FIX_WIRE_IN_GATE_EVAL",
                "V4_T2_INDUCTIVE_DROP_TO_RATIONAL_BOUND",
                "V4_T2_ESSENTIAL_VAR_OUTDEGREE_POS",
                "V4_T3_CERTIFY_3N_LP_TRANSITION_SYSTEM",
            ):
                self.assertEqual(nodes_map[req_nid]["status"], "VERIFIED", msg=f"{req_nid}: {nodes_map[req_nid]}")

            lib_idx = json.loads((lean_lib_dir / "library_index.json").read_text(encoding="utf-8"))
            mods = lib_idx.get("modules") if isinstance(lib_idx, dict) else lib_idx
            self.assertGreaterEqual(len(mods), 5)

    def test_05_canonical_lp_systems_exact_calibration(self) -> None:
        canonical = canonical_reference_case_systems()
        expected = {
            "schnorr_2n_baseline": "2/1",
            "dk_3n_baseline": "3/1",
            "fghk_259_86_baseline": "259/86",
            "li_yang_31_10_baseline": "31/10",
            "amortized_credit_demo": "7/2",
        }
        for name, exp_rate in expected.items():
            self.assertIn(name, canonical)
            res = solve_gate_elim_potential_lp(canonical[name]["potentials"], canonical[name]["cases"])
            self.assertTrue(res.sound, msg=f"{name} rejected: {res.rejection_code} {res.rejection_reason}")
            self.assertTrue(res.certified_exact_rational)
            self.assertEqual(res.optimal_rate_exact, exp_rate, msg=f"{name}: {res}")
            self.assertTrue(res.tight_bottleneck_cases, msg=f"{name} should report tight bottleneck cases")

        with self.assertRaises(ValueError) as ctx:
            coerce_transition_system([], [{"case_id": "bad", "delta_vars": 1}])
        err_s = str(ctx.exception)
        self.assertIn("INVALID_SCHEMA", err_s)
        for req_k in ("description", "delta_gates", "delta_potentials"):
            self.assertIn(req_k, err_s)

    def test_06_v4_foundations_real_lean4_build_and_axioms(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            lib = CompositionalLeanLibrary(tmp / "lean_v4f", include_v4_semantics=True)
            lib.ensure_initialized()
            v4f_olean = lib.lib_root / ".lake" / "build" / "lib" / "lean" / "FrontierLean" / "V4Foundations.olean"
            self.assertTrue(v4f_olean.exists(), msg="Expected V4Foundations.olean compiled by lake build")

            thms = [s for s in _V4_FOUNDATIONS_SYMBOLS if s != "FrontierLean.V4Foundations"]
            self.assertEqual(len(thms), 18)
            ax_src = (
                "import FrontierLean.V4Foundations\n"
                "open FrontierLean.V4Foundations\n"
                + "\n".join(f"#print axioms {t}" for t in thms)
                + "\n"
            )
            tmp_file = lib.candidates_dir / "test_v4f_axioms.lean"
            try:
                tmp_file.write_text(ax_src, encoding="utf-8")
                ok, rc, out = lib._run_lake_build("FrontierLean.Candidates.test_v4f_axioms", timeout_s=120)
                self.assertTrue(ok, msg=f"rc={rc}\n{out}")
                ax_ok, bad_axs, ax_msg = verify_kernel_axiom_output(out, thms)
                self.assertTrue(ax_ok, msg=f"{ax_msg} (bad={bad_axs})\n{out}")
            finally:
                lib._cleanup_candidate_artifacts("test_v4f_axioms", tmp_file)

            downstream_src = """\
import FrontierLean.B2Circuit
import FrontierLean.V4Semantics
import FrontierLean.V4Foundations

open FrontierLean.B2Circuit
open FrontierLean.V4Semantics
open FrontierLean.V4Foundations

theorem downstream_li_yang_bridge_check
    (P : Nat → (List Bool → Bool) → Prop) (Phi : ∀ n : Nat, B2Circuit n → Nat) (n0 : Nat)
    (hphi_le : ∀ _n : Nat, ∀ c : B2Circuit _n, ValidCircuit c → Phi _n c ≤ c.gates.length)
    (hstep : ∀ n : Nat, n0 < n → ∀ f : List Bool → Bool, P n f → ∀ c : B2Circuit n, ValidCircuit c → Computes c f →
      ∃ n' : Nat, ∃ f' : List Bool → Bool, ∃ c' : B2Circuit n',
        n0 ≤ n' ∧ n' < n ∧ P n' f' ∧ ValidCircuit c' ∧ Computes c' f' ∧
        9 * c.gates.length + 1 * Phi n c + 31 * n' ≥ 9 * c'.gates.length + 1 * Phi n' c' + 31 * n) :
    ∀ n : Nat, ∀ f : List Bool → Bool, P n f → RationalB2LowerBound n 31 10 (31 * n0) f :=
  v4_li_yang_31_10_step_bridge P Phi n0 hphi_le hstep
"""
            res_ds = lib.verify_candidate_module(
                "downstream_ly_check",
                downstream_src,
                require_b2_grounding=True,
                target_theorem_name="downstream_li_yang_bridge_check",
            )
            self.assertTrue(res_ds.kernel_verified, msg=res_ds.output)
            self.assertFalse(res_ds.contains_sorry)

    def test_07_v4_preverified_foundations_reconcile_and_immediate_phase2(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            lib = CompositionalLeanLibrary(tmp / "lean_v4", include_v4_semantics=True)
            lib.ensure_initialized()
            # Pre-seed one NIM-verified module and make sure reconcile preserves it alongside V4Foundations
            promoted = lib.promote_verified_module(
                module_stem="PVSNP_HYP_W01_G_02_FF79A22C",
                lean_code=PROOF_V4_B2_TRICHOTOMY,
                claim_id="HYP_W01_G_02_FF79A22C",
                goal_node_id="V4_T1_B2_EXHAUSTIVE_CLASSIFICATION",
                title="Pre-existing NIM classification module",
            )
            tree_path = tmp / "goal_tree.json"
            # Initialize unverified first, mark one verified by NIM, then upgrade via preverify_foundations=True + reconcile
            raw_tree = FrontierGoalTree(tree_path, program_name="v4", preverify_foundations=False)
            raw_tree.record_attempt(
                "V4_T1_B2_EXHAUSTIVE_CLASSIFICATION",
                "HYP_W01_G_02_FF79A22C",
                "HYPOTHESIS_CONFIRMED",
                lean_module=promoted["module_name"],
            )

            gt = FrontierGoalTree(tree_path, program_name="v4", preverify_foundations=True)
            rec = reconcile_frontier_state(gt, lib)
            self.assertEqual(rec["orphaned_reset"], [])
            sm = gt.summary_dict()
            self.assertEqual(sm["verified_nodes"], 8)
            self.assertEqual(sm["total_nodes"], 8)
            self.assertEqual(sm["ready_open_leaves"], 0)
            self.assertEqual(
                gt.nodes["V4_T1_B2_EXHAUSTIVE_CLASSIFICATION"].verified_lean_module,
                "FrontierLean.Verified.PVSNP_HYP_W01_G_02_FF79A22C",
            )
            self.assertEqual(
                gt.nodes["V4_T1_EVALGATES_UNUSED_WIRE"].verified_lean_module,
                "FrontierLean.V4Foundations",
            )

            strat = FrontierStrategist(tmp / "strategist_state.json", seed_literature_baseline=True)
            self.assertEqual(strat.best_certified_rate_exact, "31/10")
            self.assertTrue(strat.active_bottleneck_cases)
            plan = strat.plan_wave(wave_idx=1, workers=4, goal_tree=gt)
            self.assertEqual(plan.phase, "PHASE_2_LP_FRONTIER_ATTACK")
            self.assertEqual(plan.goal_leaf_slots, 0)
            self.assertEqual(plan.lp_frontier_lower_slots + plan.lp_frontier_upper_slots, 4)

    def test_08_operational_routing_timeout_cap_and_live_heartbeat(self) -> None:
        roles_cfg = yaml.safe_load((ROOT / "src" / "reinmann" / "llm" / "roles.yaml").read_text(encoding="utf-8"))
        for role_name in ("R:FORMALIZER", "R:PROOF_ENGINEER", "R:FORMATTER", "R:CLAIM_EXTRACTOR", "R:REPORTER"):
            self.assertNotEqual(
                roles_cfg["roles"][role_name]["slot"],
                "glm-5.3-flash",
                msg=f"{role_name} should no longer route primary slot to glm-5.3-flash",
            )

        manifest_cfg = yaml.safe_load((ROOT / "models" / "MANIFEST.yaml").read_text(encoding="utf-8"))
        glm_entry = next(m for m in manifest_cfg["slots"] if m.get("id") == "glm-5.3-flash")
        self.assertLessEqual(int(glm_entry["timeout"]), 60)

        calls = [0]

        def _timeout_create(client, kwargs, cancel_event=None):
            calls[0] += 1
            raise TimeoutError("Read timed out waiting for NIM gateway")

        nim = NvidiaNimModel(
            model_id="z-ai/glm-5.3-flash",
            family="glm",
            max_context=32768,
            timeout=45,
            max_num_predict=4096,
            max_rpm=0,
        )
        nim._get_client = lambda: object()
        nim._create = _timeout_create
        with patch("reinmann.llm.providers.nvidia_nim.time.sleep", return_value=None):
            ex, _u = nim.generate(Request(system="sys", prompt="hi", num_predict=512))
        self.assertEqual(ex.status, ParseStatus.REFUSED)
        self.assertLessEqual(calls[0], 2)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            reports_dir = tmp / "reports_v4_phase2"
            lean_lib_dir = tmp / "lean_v4_phase2"
            out = run_frontier_research(
                duration_minutes=10,
                max_waves=1,
                hypotheses_per_wing=0,
                workers=2,
                stagger_s=0.0,
                enable_adversary_review=True,
                enable_literature_check=False,
                enable_inductive_bridge=False,
                inductive_per_wave=0,
                enable_trivial_filter=True,
                enable_goal_tree=True,
                goal_leaves_per_wave=2,
                goal_program="v4",
                lean_lib_dir=lean_lib_dir,
                db_path=reports_dir / "frontier.db",
                reports_dir=reports_dir,
                kb_path=reports_dir / "p_vs_np_kb.json",
                model_override=_V4MockModel(),
            )
            self.assertEqual(out["status"], "COMPLETED")
            self.assertEqual(out["completed_waves"], 1)
            self.assertTrue((reports_dir / "heartbeat_frontier.txt").exists())
            self.assertTrue((reports_dir / "runner_state.json").exists())
            rstate = json.loads((reports_dir / "runner_state.json").read_text(encoding="utf-8"))
            self.assertEqual(rstate["wave_idx"], 1)
            self.assertGreaterEqual(rstate["global_round_idx"], 2)
            strat_data = json.loads((reports_dir / "strategist_state.json").read_text(encoding="utf-8"))
            self.assertEqual(strat_data["best_certified_rate_exact"], "10/3")

    def test_09_repeating_decimal_lp_eq_and_redundant_foundation_filter(self) -> None:
        ly_sys = canonical_reference_case_systems()["li_yang_31_10_baseline"]
        stress_cases = list(ly_sys["cases"]) + [
            {
                "case_id": "LY22_REF_F_FRAGMENTED_QUAD_CREDIT",
                "description": "Two-variable resolution drops 6 gates and discharges 1 unit credit, pinning rate at 58/19.",
                "delta_gates": 6,
                "delta_vars": 2,
                "delta_potentials": {"li_yang_quad_credit": 1.0},
            }
        ]

        def _eval_pred(pred_val):
            hyp = FrontierHypothesis(
                hypothesis_id="H_58_19_TEST",
                wave=1,
                track="GATE_ELIM_LP",
                wing="UPPER_WING",
                title="Exact 58/19 stress probe",
                claim="Charnes-Cooper rate equals 58/19 under fragmented quadratic credit.",
                convention_id="B2_CHARNES_COOPER_LP",
                workbench_test={
                    "tool": "gate_elim_lp",
                    "potentials": ly_sys["potentials"],
                    "cases": stress_cases,
                    "metric": "optimal_rate",
                    "relation": "eq",
                    "predicted": pred_val,
                },
            )
            return evaluate_workbench_hypothesis(hyp)

        res_float = _eval_pred(58 / 19)
        self.assertEqual(res_float.status, "CONFIRMED", msg=res_float.counterexample)
        res_frac_str = _eval_pred("58/19")
        self.assertEqual(res_frac_str.status, "CONFIRMED", msg=res_frac_str.counterexample)
        res_bad_round = _eval_pred(3.052632)
        self.assertEqual(res_bad_round.status, "REFUTED")
        res_wrong = _eval_pred(3.100001)
        self.assertEqual(res_wrong.status, "REFUTED")

        blocked = check_trivial_bound_saturation(
            title="Compositional Restriction Soundness for Chained Gate Elimination",
            claim=(
                "For any valid B2 circuit c computing f and any input restriction, the restricted circuit "
                "computes the restricted function; this follows from v4_restrict_circuit_computes and v4_restrict_circuit_compose."
            ),
            track="SYMBOLIC_AND_LEAN4",
            workbench_test=None,
            goal_tree_mode=False,
        )
        self.assertTrue(blocked.is_blocked)
        self.assertEqual(blocked.reason_code, "REDUNDANT_PREPROVED_FOUNDATION")

        allowed = check_trivial_bound_saturation(
            title="Quadratic Substitution Drops 4 Gates Under Fanout-2 Bottleneck Above 3.1n",
            claim=(
                "Whenever a fanout-2 symmetric gate feeds an rdq bottleneck, quadratic substitution eliminates "
                "at least 4 gates while discharging deferred credit, compatible with v4_li_yang_31_10_step_bridge."
            ),
            track="SYMBOLIC_AND_LEAN4",
            workbench_test=None,
            goal_tree_mode=False,
        )
        self.assertFalse(allowed.is_blocked, msg=allowed.reason)


if __name__ == "__main__":
    unittest.main()
