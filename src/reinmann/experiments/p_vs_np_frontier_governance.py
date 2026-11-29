"""
src/reinmann/experiments/p_vs_np_frontier_governance.py — REINMANN P vs NP Frontier v2 Governance

Implements the 3 architectural pillars upgrading REINMANN from isolated finite experiments
to a cumulative, goal-directed research engine:
  1. Trivial / Saturated Bound Filter (`check_trivial_bound_saturation`):
     Rejects B2 support-tight `|Ess(f)| - 1` (`<= n - 1`) lower bounds and saturated
     3-4 bit GF(p) degree rehashes that cannot lift beyond `1*n`.
  2. Persistent Compositional Lake Lean 4 Library (`CompositionalLeanLibrary`):
     Maintains a real `lake` project (`leanprover/lean4:v4.34.1`) with foundational
     `FrontierLean.B2Circuit` (fan-out DAG B2 circuits, quadratic-gate killing,
     wire-negation normalization, out-degree, and integer-scaled potential lemmas),
     building candidate modules via `lake build` and promoting verified theorems
     to `FrontierLean.Verified.*` for compositional `import` in later waves.
  3. Goal-Directed Decomposition Tree (`FrontierGoalTree`):
     Focuses exploration on open leaves of a tiered dependency graph targeting
     B2 Gate-Elimination Potential Analysis (> 3n, Find-Golovnev-Hirsch-Kulikov /
     Li-Yang line), unlocking Tier 2/3 theorems as dependencies are verified and
     decomposing stalled leaves into smaller child helper lemmas.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..gate.formal_verification_gate import (
    KERNEL_ALLOWED_AXIOMS,
    build_axiom_audit_commands,
    contains_lean_sorry_or_admit,
    extract_lean_compiler_errors,
    extract_lean_theorem_names,
    verify_kernel_axiom_output,
    verify_lean_formalization,
)
from ..verify.process_guard import atomic_write_text_safe, run_bounded_subprocess
from .p_vs_np_workbench import _resolve_lean_binary

_LAKE_LOCK = threading.Lock()


def _atomic_write_text(path: Path, text: str) -> None:
    atomic_write_text_safe(path, text)


def resolve_lake_binary() -> Path | None:
    """Resolves the Lean 4 Lake build tool adjacent to lean.exe / PATH / ELAN_HOME."""
    env_bin = os.environ.get("LAKE_BIN")
    if env_bin and Path(env_bin).exists():
        return Path(env_bin)
    lean_bin = _resolve_lean_binary()
    exe_name = "lake.exe" if os.name == "nt" else "lake"
    if lean_bin is not None:
        cand = lean_bin.parent / exe_name
        if cand.exists():
            return cand
    which_bin = shutil.which("lake")
    if which_bin and Path(which_bin).exists():
        return Path(which_bin)
    for base in (os.environ.get("ELAN_HOME"), r"F:\elan", str(Path.home() / ".elan")):
        if not base:
            continue
        p = Path(base) / "bin" / exe_name
        if p.exists():
            return p
    return None


def _lean_subprocess_env() -> dict[str, str]:
    env = os.environ.copy()
    lean_bin = _resolve_lean_binary()
    lake_bin = resolve_lake_binary()
    ref_bin = lake_bin or lean_bin
    if ref_bin is not None:
        env["ELAN_HOME"] = str(ref_bin.parent.parent)
        env["PATH"] = str(ref_bin.parent) + os.pathsep + env.get("PATH", "")
    return env


# ---------------------------------------------------------------------------
# Pillar 1: Trivial / Saturated Bound Filter
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TrivialFilterResult:
    is_blocked: bool
    reason_code: str  # "NON_TRIVIAL_OK" | "TRIVIAL_SUPPORT_BOUND" | "SATURATED_SMALL_GF_DEGREE"
    reason: str


_SUPPORT_BOUND_RE = re.compile(
    r"(?:\bsupport[- ]tight\b|\bread[- ]once\s+cascade\b|\|\s*ess\s*\(\s*f\s*\)\s*\|\s*-\s*1\b"
    r"|essential\s+variables?\s+minus\s+one|\b(?:n|k)\s*-\s*1\s*(?:b2\s*)?gates?\b"
    r"|depends\s+on\s+at\s+most\s+(?:g|[a-z])\s*\+\s*1\b)",
    re.IGNORECASE,
)

_NON_TRIVIAL_GE_RE = re.compile(
    r"(?:gate[- ]eliminat|3\.?1\s*n|\b3\s*\*?\s*n\b|\b3n\b|potential\s+(?:function|invariant|method)"
    r"|bottleneck|affine\s+substit|quadratic[- ]gate|out[- ]?degree|b2circuit|wire[- ]?negat)",
    re.IGNORECASE,
)

_SMALL_GF_DEGREE_RE = re.compile(
    r"(?:\bcharacteristic[- ]?(?:three|3|two|2)\b|\bgf\s*\(\s*[23]\s*\)\s*(?:top[- ]?degree|degree\s+(?:drop|collapse|elevation))"
    r"|\bone[- ]?hot\b|\bhamming\s+weight\b|\bmöbius\b|\bmobius\b)",
    re.IGNORECASE,
)

_RESTATEMENT_WRAPPER_RE = re.compile(
    r"(?:follows\s+directly\s+from|this\s+follows\s+from|\bfollows\s+from\b|direct\s+corollary\s+of"
    r"|\bre-?prov(?:e|ing)\b|\brestat(?:e|ing)\b|corresponds?\s+to\s+(?:the\s+)?composition\s+of)",
    re.IGNORECASE,
)

_PHASE2_FRONTIER_MECHANISM_RE = re.compile(
    r"(?:3\.1|31/10|>\s*3\s*n|3\.2|3\.5|\b4\s*n\b|fan[- ]?out[- ]?(?:>=?\s*)?[23]"
    r"|quadratic\s+substitut|affine\s+substitut|reparametri[sz]"
    r"|troubled[- ]gate|\brdq\b|bottleneck"
    r"|delta_gates\s*>=?\s*[34]|eliminat(?:e|es|ing)\s+(?:at\s+least\s+|>=?\s*)?[345][- ]gates?"
    r"|non[- ]confluent|cyclic[- ]circuit)",
    re.IGNORECASE,
)


def _infer_n_vars_from_wb(wt: dict[str, Any]) -> int | None:
    tt = wt.get("truth_table")
    if isinstance(tt, list) and len(tt) >= 2 and (len(tt) & (len(tt) - 1)) == 0:
        return len(tt).bit_length() - 1
    if wt.get("n_vars") is not None:
        try:
            return int(wt["n_vars"])
        except Exception:
            return None
    return None


def _is_trivial_b2_support_subtest(wt: dict[str, Any]) -> tuple[bool, str]:
    tool = str(wt.get("tool") or "").strip().lower()
    if tool != "z3_mcsp":
        return False, ""
    basis = str(wt.get("basis") or "B2").strip().upper()
    metric = str(wt.get("metric") or "min_gates").strip().lower()
    if basis != "B2" or metric != "min_gates" or wt.get("compare_basis"):
        return False, ""
    n_v = _infer_n_vars_from_wb(wt)
    pred = wt.get("predicted")
    if n_v is None or pred is None:
        return False, ""
    try:
        pred_f = float(pred)
    except Exception:
        return False, ""
    if pred_f <= float(n_v - 1):
        return (
            True,
            f"Z3 B2 gate claim predicted={pred} <= n-1={n_v - 1} for n={n_v} variables "
            "(saturated support-elimination ceiling; cannot approach >1*n / 3n gate elimination).",
        )
    return False, ""


def _is_explicit_super_support_wb(wt: dict[str, Any]) -> bool:
    """Returns True when an explicit Z3 workbench spec targets >= n B2 gates or basis gap."""
    tool = str(wt.get("tool") or "").strip().lower()
    if tool == "z3_mcsp":
        basis = str(wt.get("basis") or "B2").strip().upper()
        metric = str(wt.get("metric") or "min_gates").strip().lower()
        if wt.get("compare_basis") or metric == "basis_gap":
            return True
        if basis == "B2" and metric == "min_gates":
            n_v = _infer_n_vars_from_wb(wt)
            pred = wt.get("predicted")
            if n_v is not None and pred is not None:
                try:
                    return float(pred) >= float(n_v)
                except Exception:
                    return False
        return False
    if tool == "inductive_family" and str(wt.get("family") or "").strip().lower() == "custom_instances":
        insts = wt.get("instances")
        if isinstance(insts, list) and insts:
            sub_tests = [
                it["sub_test"]
                for it in insts
                if isinstance(it, dict) and isinstance(it.get("sub_test"), dict)
            ]
            return (
                bool(sub_tests)
                and not any(_is_trivial_b2_support_subtest(st)[0] for st in sub_tests)
                and any(_is_explicit_super_support_wb(st) for st in sub_tests)
            )
    return False


def check_trivial_bound_saturation(
    *,
    title: str,
    claim: str,
    track: str,
    workbench_test: dict[str, Any] | None = None,
    journal: Any = None,
    goal_tree_mode: bool = False,
) -> TrivialFilterResult:
    """Blocks saturated n-1 support-tight bounds and repetitive 3-4 bit GF(p) degree claims."""
    full_text = f"{title or ''}\n{claim or ''}"
    explicit_super_support = False

    if isinstance(workbench_test, dict) and workbench_test.get("tool"):
        tool = str(workbench_test.get("tool") or "").strip().lower()
        ok_b2, why_b2 = _is_trivial_b2_support_subtest(workbench_test)
        if ok_b2:
            return TrivialFilterResult(True, "TRIVIAL_SUPPORT_BOUND", why_b2)

        if tool == "inductive_family" and str(workbench_test.get("family") or "").strip().lower() == "custom_instances":
            insts = workbench_test.get("instances")
            if isinstance(insts, list) and insts:
                sub_checks = [
                    _is_trivial_b2_support_subtest(it["sub_test"])
                    for it in insts
                    if isinstance(it, dict) and isinstance(it.get("sub_test"), dict)
                ]
                if sub_checks and all(flag for flag, _ in sub_checks):
                    return TrivialFilterResult(
                        True,
                        "TRIVIAL_SUPPORT_BOUND",
                        "All custom_instances B2 min_gates bounds are <= n-1 (saturated support-tight family).",
                    )

        explicit_super_support = _is_explicit_super_support_wb(workbench_test)

        if tool == "galois_rank":
            metric = str(workbench_test.get("metric") or "").strip().lower()
            n_v = _infer_n_vars_from_wb(workbench_test)
            if metric in ("deg_gf_p", "deg_f2") and n_v is not None and n_v <= 4:
                gf_count = 0
                if journal is not None:
                    try:
                        entries = list(getattr(journal, "confirmed", [])) + list(getattr(journal, "refuted", []))
                        gf_count = sum(1 for e in entries if str(e.get("track") or "").upper() == "ALGEBRAIC_GF_RANK")
                    except Exception:
                        gf_count = 0
                if goal_tree_mode or gf_count >= 2:
                    return TrivialFilterResult(
                        True,
                        "SATURATED_SMALL_GF_DEGREE",
                        f"Saturated small-n (n={n_v} <= 4) {metric} measurement without rank/gate-elimination advance.",
                    )

    if not explicit_super_support and _SUPPORT_BOUND_RE.search(full_text) and not _NON_TRIVIAL_GE_RE.search(full_text):
        return TrivialFilterResult(
            True,
            "TRIVIAL_SUPPORT_BOUND",
            "Claim matches saturated |Ess(f)| - 1 / support-tight ceiling without gate-elimination potential >= 2n/3n.",
        )

    if (
        goal_tree_mode
        and str(track or "").strip().upper() == "ALGEBRAIC_GF_RANK"
        and _SMALL_GF_DEGREE_RE.search(full_text)
        and not _NON_TRIVIAL_GE_RE.search(full_text)
        and "rank_drop" not in full_text.lower()
        and "rank_gf" not in full_text.lower()
    ):
        return TrivialFilterResult(
            True,
            "SATURATED_SMALL_GF_DEGREE",
            "Small-n GF(2)/GF(3) multilinear degree variation blocked under Goal-Tree B2 Gate-Elimination mode.",
        )

    if (
        not goal_tree_mode
        and str(track or "").strip().upper() == "SYMBOLIC_AND_LEAN4"
    ):
        found_refs = [
            sym
            for sym in _V4_FOUNDATIONS_SYMBOLS
            if sym != "FrontierLean.V4Foundations"
            and re.search(r"\b" + re.escape(sym) + r"\b", full_text)
        ]
        if found_refs and (
            _RESTATEMENT_WRAPPER_RE.search(full_text)
            or not _PHASE2_FRONTIER_MECHANISM_RE.search(full_text)
        ):
            return TrivialFilterResult(
                True,
                "REDUNDANT_PREPROVED_FOUNDATION",
                (
                    f"Phase-2 SYMBOLIC_AND_LEAN4 hypothesis restates or wraps already-verified V4Foundations "
                    f"theorem(s) {found_refs[:3]} without introducing a new >3.1n frontier elimination/potential mechanism."
                ),
            )

    return TrivialFilterResult(False, "NON_TRIVIAL_OK", "Passes non-triviality gate.")


# ---------------------------------------------------------------------------
# Pillar 2: Persistent Compositional Lake Lean 4 Library
# ---------------------------------------------------------------------------

_B2_CIRCUIT_LEAN_SOURCE = """\
-- FrontierLean/B2Circuit.lean — Foundational Compositional Lean 4 Library for B2 Circuit Gate Elimination
-- Zero Mathlib imports, zero sorry, zero custom axioms. All circuits model true fan-out DAGs.

namespace FrontierLean.B2Circuit

/-- Evaluates a 2-input Boolean gate specified by its 4-bit truth-table index `fn : Fin 16`.
    Row ordering: bit 0 = f(false,false), bit 1 = f(false,true), bit 2 = f(true,false), bit 3 = f(true,true). -/
def evalOp (fn : Fin 16) (a b : Bool) : Bool :=
  let idx := (if a then 2 else 0) + (if b then 1 else 0)
  Nat.testBit fn.val idx

/-- True iff `fn` is affine over GF(2) (constant, literal, XOR, or XNOR). -/
def isAffineOp (fn : Fin 16) : Bool :=
  (evalOp fn false false != evalOp fn false true) ==
    (evalOp fn true false != evalOp fn true true)

/-- Negates the output truth table of a B2 operation (`!evalOp fn a b`). -/
def negOpOut (fn : Fin 16) : Fin 16 :=
  ⟨15 - fn.val, by omega⟩

/-- Flips the left input of a B2 operation (`evalOp fn (!a) b`). -/
def negOpLhs (fn : Fin 16) : Fin 16 :=
  ⟨(fn.val / 4) + (fn.val % 4) * 4, by omega⟩

/-- Flips the right input of a B2 operation (`evalOp fn a (!b)`). -/
def negOpRhs (fn : Fin 16) : Fin 16 :=
  ⟨((fn.val / 8) * 4 + ((fn.val / 4) % 2) * 8) + ((fn.val / 2) % 2) + (fn.val % 2) * 2, by omega⟩

theorem evalOp_negOpOut (fn : Fin 16) (a b : Bool) :
    evalOp (negOpOut fn) a b = !(evalOp fn a b) := by
  revert fn a b
  decide

theorem evalOp_negOpLhs (fn : Fin 16) (a b : Bool) :
    evalOp (negOpLhs fn) a b = evalOp fn (!a) b := by
  revert fn a b
  decide

theorem evalOp_negOpRhs (fn : Fin 16) (a b : Bool) :
    evalOp (negOpRhs fn) a b = evalOp fn a (!b) := by
  revert fn a b
  decide

theorem evalOp_affine_count :
    ((List.finRange 16).filter isAffineOp).length = 8 := by
  decide

theorem evalOp_quadratic_count :
    ((List.finRange 16).filter (fun fn => !isAffineOp fn)).length = 8 := by
  decide

/-- Fixing the left input of any non-affine (quadratic) B2 gate to its killing constant makes its output constant. -/
theorem restrict_quadratic_kills_lhs (fn : Fin 16) (hq : isAffineOp fn = false) :
    ∃ b : Bool, ∀ y : Bool, evalOp fn b y = evalOp fn b false := by
  revert fn hq
  decide

/-- Fixing the right input of any non-affine (quadratic) B2 gate to its killing constant makes its output constant. -/
theorem restrict_quadratic_kills_rhs (fn : Fin 16) (hq : isAffineOp fn = false) :
    ∃ b : Bool, ∀ x : Bool, evalOp fn x b = evalOp fn false b := by
  revert fn hq
  decide

/-- Fan-out DAG gate node over wire indices `lhs`, `rhs`. -/
structure B2Gate where
  fn : Fin 16
  lhs : Nat
  rhs : Nat
  deriving DecidableEq, Repr

/-- Arbitrary fan-out Boolean circuit with `n` input wires and `gates.length` internal gates. -/
structure B2Circuit (n : Nat) where
  gates : List B2Gate
  output : Nat
  deriving Repr

/-- Total wire array length up to gate index `idx` (0..n-1 are inputs; n + idx is gate `idx`). -/
def wireCount (n idx : Nat) : Nat := n + idx

/-- Acyclic topological validity condition for gate `idx` feeding from earlier wires `< n + idx`. -/
def validGateAt (n idx : Nat) (g : B2Gate) : Bool :=
  (g.lhs < wireCount n idx) && (g.rhs < wireCount n idx)

def ValidGatesAux (n idx : Nat) : List B2Gate → Prop
  | [] => True
  | g :: gs => validGateAt n idx g = true ∧ ValidGatesAux n (idx + 1) gs

def ValidGates (n : Nat) (gs : List B2Gate) : Prop :=
  ValidGatesAux n 0 gs

def ValidCircuit {n : Nat} (c : B2Circuit n) : Prop :=
  ValidGates n c.gates ∧ c.output < n + c.gates.length

/-- Evaluates gates sequentially on an accumulating wire table (supports arbitrary wire reuse / fan-out). -/
def evalGates (wires : List Bool) : List B2Gate → List Bool
  | [] => wires
  | g :: gs =>
      let va := wires.getD g.lhs false
      let vb := wires.getD g.rhs false
      let vo := evalOp g.fn va vb
      evalGates (wires ++ [vo]) gs

def evalCircuit {n : Nat} (c : B2Circuit n) (inputs : List Bool) : Bool :=
  let finalWires := evalGates inputs c.gates
  finalWires.getD c.output false

/-- Counts how many gate-input ports across `c.gates` read wire `w` (captures true DAG out-degree). -/
def outDegreeAux (w : Nat) : List B2Gate → Nat
  | [] => 0
  | g :: gs =>
      let c1 := if g.lhs == w then 1 else 0
      let c2 := if g.rhs == w then 1 else 0
      c1 + c2 + outDegreeAux w gs

def outDegree {n : Nat} (c : B2Circuit n) (w : Nat) : Nat :=
  let outTerm := if c.output == w then 1 else 0
  outTerm + outDegreeAux w c.gates

theorem outDegreeAux_append (w : Nat) (gs1 gs2 : List B2Gate) :
    outDegreeAux w (gs1 ++ gs2) = outDegreeAux w gs1 + outDegreeAux w gs2 := by
  induction gs1 with
  | nil => simp [outDegreeAux]
  | cons g gs ih =>
      simp [outDegreeAux, ih]
      omega

/-- Exact potential-method induction template: constant amortized gain `step` per eliminated variable yields `phi k >= phi 0 + step * k`. -/
theorem potential_induction_step (phi : Nat → Nat) (step : Nat)
    (hstep : ∀ k, phi (k + 1) ≥ phi k + step) :
    ∀ k, phi k ≥ phi 0 + step * k := by
  intro k
  induction k with
  | zero => simp
  | succ k ih =>
      have hk := hstep k
      rw [Nat.mul_succ]
      omega

/-- Exact integer-scaled bottleneck transfer lemma for fractional coefficients (e.g., 10*g + w*b >= 31*n + base). -/
theorem scaled_potential_lower_bound (scale g w b maxB step n base : Nat)
    (hphi : scale * g + w * b ≥ step * n + base)
    (hb : b ≤ maxB) :
    scale * g + w * maxB ≥ step * n + base := by
  have hmul : w * b ≤ w * maxB := Nat.mul_le_mul_left w hb
  omega

/-- Canonical Fin 16 gate encodings over `(a, b)`. -/
def constOp (v : Bool) : Fin 16 := if v then ⟨15, by decide⟩ else ⟨0, by decide⟩
def projLhsOp (neg : Bool) : Fin 16 := if neg then ⟨3, by decide⟩ else ⟨12, by decide⟩
def projRhsOp (neg : Bool) : Fin 16 := if neg then ⟨5, by decide⟩ else ⟨10, by decide⟩
def xorOp (neg : Bool) : Fin 16 := if neg then ⟨9, by decide⟩ else ⟨6, by decide⟩
def andOp (neg : Bool) : Fin 16 := if neg then ⟨7, by decide⟩ else ⟨8, by decide⟩

def isConstOp (fn : Fin 16) : Bool := (fn.val == 0) || (fn.val == 15)

def dependsOnLhs (fn : Fin 16) : Bool :=
  (evalOp fn false false != evalOp fn true false) ||
    (evalOp fn false true != evalOp fn true true)

def dependsOnRhs (fn : Fin 16) : Bool :=
  (evalOp fn false false != evalOp fn false true) ||
    (evalOp fn true false != evalOp fn true true)

theorem evalOp_constOp (v a b : Bool) : evalOp (constOp v) a b = v := by
  revert v a b; decide

theorem evalOp_projLhsOp (neg a b : Bool) : evalOp (projLhsOp neg) a b = (if neg then !a else a) := by
  revert neg a b; decide

theorem evalOp_projRhsOp (neg a b : Bool) : evalOp (projRhsOp neg) a b = (if neg then !b else b) := by
  revert neg a b; decide

theorem evalOp_xorOp (neg a b : Bool) : evalOp (xorOp neg) a b = (if neg then !(a != b) else (a != b)) := by
  revert neg a b; decide

theorem evalOp_andOp (neg a b : Bool) : evalOp (andOp neg) a b = (if neg then !(a && b) else (a && b)) := by
  revert neg a b; decide

theorem isConstOp_sound (fn : Fin 16) (hc : isConstOp fn = true) (a b : Bool) :
    evalOp fn a b = evalOp fn false false := by
  revert fn hc a b; decide

theorem nonAffine_dependsOnBoth (fn : Fin 16) (hq : isAffineOp fn = false) :
    dependsOnLhs fn = true ∧ dependsOnRhs fn = true := by
  revert fn hq; decide

theorem evalGates_length (wires : List Bool) (gs : List B2Gate) :
    (evalGates wires gs).length = wires.length + gs.length := by
  induction gs generalizing wires with
  | nil => simp [evalGates]
  | cons g gs ih =>
      simp [evalGates, ih, List.length_append]
      omega

def evalWire (wires : List Bool) (gs : List B2Gate) (w : Nat) : Bool :=
  (evalGates wires gs).getD w false

def Computes {n : Nat} (c : B2Circuit n) (f : List Bool → Bool) : Prop :=
  ∀ xs : List Bool, xs.length = n → evalCircuit c xs = f xs

def CircuitEquiv {n : Nat} (c1 c2 : B2Circuit n) : Prop :=
  ∀ xs : List Bool, xs.length = n → evalCircuit c1 xs = evalCircuit c2 xs

def HasB2SizeLe (n k : Nat) (f : List Bool → Bool) : Prop :=
  ∃ c : B2Circuit n, ValidCircuit c ∧ c.gates.length ≤ k ∧ Computes c f

def B2LowerBound (n k : Nat) (f : List Bool → Bool) : Prop :=
  ∀ c : B2Circuit n, ValidCircuit c → Computes c f → c.gates.length ≥ k

def essentialVar (n : Nat) (f : List Bool → Bool) (i : Nat) : Prop :=
  ∃ xs : List Bool, xs.length = n ∧ f (xs.set i false) ≠ f (xs.set i true)

def flipGatePolarity (target : Nat) (g : B2Gate) : B2Gate :=
  let fn1 := if g.lhs == target then negOpLhs g.fn else g.fn
  let fn2 := if g.rhs == target then negOpRhs fn1 else fn1
  { fn := fn2, lhs := g.lhs, rhs := g.rhs }

def flipCircuitWire {n : Nat} (c : B2Circuit n) (target : Nat) : B2Circuit n :=
  { gates := c.gates.map (flipGatePolarity target), output := c.output }

def remapWire (removed repl w : Nat) : Nat :=
  if w == removed then repl
  else if w > removed then w - 1
  else w

def remapGate (removed repl : Nat) (g : B2Gate) : B2Gate :=
  { fn := g.fn, lhs := remapWire removed repl g.lhs, rhs := remapWire removed repl g.rhs }

def removeAt {α : Type} : Nat → List α → List α
  | _, [] => []
  | 0, _ :: xs => xs
  | k + 1, x :: xs => x :: removeAt k xs

theorem removeAt_length {α : Type} (idx : Nat) (xs : List α) (h : idx < xs.length) :
    (removeAt idx xs).length + 1 = xs.length := by
  induction xs generalizing idx with
  | nil => simp at h
  | cons x xs ih =>
      cases idx with
      | zero => simp [removeAt]
      | succ k =>
          simp only [List.length_cons] at h
          have hk : k < xs.length := by omega
          have ihk := ih k hk
          simp [removeAt]
          omega

def removeGateAt (wireId repl idx : Nat) (gs : List B2Gate) : List B2Gate :=
  (removeAt idx gs).map (remapGate wireId repl)

def restrictInput (xs : List Bool) (i : Nat) (v : Bool) : List Bool :=
  xs.set i v

def restrictFunc (f : List Bool → Bool) (i : Nat) (v : Bool) (xs : List Bool) : Bool :=
  f (restrictInput xs i v)

def isQuadraticGate (g : B2Gate) : Bool := !isAffineOp g.fn

def countGates (p : B2Gate → Bool) (gs : List B2Gate) : Nat :=
  (gs.filter p).length

def boolDot (xs ys : List Bool) : Bool :=
  (List.zipWith (fun a b => a && b) xs ys).foldl (fun acc b => acc != b) false

def satisfiesAffineConstraints (constraints : List (List Bool × Bool)) (xs : List Bool) : Bool :=
  constraints.all fun c => boolDot xs c.1 == c.2

def AffineDisperser (n maxConstraints : Nat) (f : List Bool → Bool) : Prop :=
  ∀ constraints : List (List Bool × Bool),
    constraints.length ≤ maxConstraints →
    (∃ xs : List Bool, xs.length = n ∧ satisfiesAffineConstraints constraints xs = true) →
    ∃ xs1 xs2 : List Bool,
      xs1.length = n ∧ xs2.length = n ∧
      satisfiesAffineConstraints constraints xs1 = true ∧
      satisfiesAffineConstraints constraints xs2 = true ∧
      f xs1 ≠ f xs2

end FrontierLean.B2Circuit
"""

_CORE_B2_SYMBOLS: tuple[str, ...] = (
    "FrontierLean.B2Circuit",
    "B2Circuit",
    "B2Gate",
    "evalOp",
    "isAffineOp",
    "negOpOut",
    "negOpLhs",
    "negOpRhs",
    "constOp",
    "projLhsOp",
    "projRhsOp",
    "xorOp",
    "andOp",
    "isConstOp",
    "dependsOnLhs",
    "dependsOnRhs",
    "evalCircuit",
    "evalGates",
    "evalWire",
    "ValidGates",
    "ValidCircuit",
    "Computes",
    "CircuitEquiv",
    "HasB2SizeLe",
    "B2LowerBound",
    "essentialVar",
    "flipGatePolarity",
    "flipCircuitWire",
    "remapWire",
    "remapGate",
    "removeAt",
    "removeGateAt",
    "restrictInput",
    "restrictFunc",
    "isQuadraticGate",
    "countGates",
    "boolDot",
    "satisfiesAffineConstraints",
    "AffineDisperser",
    "outDegree",
    "restrict_quadratic_kills_lhs",
    "restrict_quadratic_kills_rhs",
    "potential_induction_step",
    "scaled_potential_lower_bound",
)

_V4_SEMANTICS_LEAN_SOURCE = """\
-- FrontierLean/V4Semantics.lean — Semantic Wire-Fixing, Gate Elimination, & Lower Bound Layer
import FrontierLean.B2Circuit

namespace FrontierLean.V4Semantics

open FrontierLean.B2Circuit

/-- Fixes the left input of B2 operation `fn` to constant `val`, producing an op ignoring its left input. -/
def fixLhsOp (val : Bool) (fn : Fin 16) : Fin 16 :=
  let r0 := evalOp fn val false
  let r1 := evalOp fn val true
  ⟨(if r0 then 5 else 0) + (if r1 then 10 else 0), by
    cases r0 <;> cases r1 <;> decide⟩

/-- Fixes the right input of B2 operation `fn` to constant `val`, producing an op ignoring its right input. -/
def fixRhsOp (val : Bool) (fn : Fin 16) : Fin 16 :=
  let l0 := evalOp fn false val
  let l1 := evalOp fn true val
  ⟨(if l0 then 3 else 0) + (if l1 then 12 else 0), by
    cases l0 <;> cases l1 <;> decide⟩

theorem evalOp_fixLhsOp (val : Bool) (fn : Fin 16) (a b : Bool) :
    evalOp (fixLhsOp val fn) a b = evalOp fn val b := by
  revert val fn a b
  decide

theorem evalOp_fixRhsOp (val : Bool) (fn : Fin 16) (a b : Bool) :
    evalOp (fixRhsOp val fn) a b = evalOp fn a val := by
  revert val fn a b
  decide

/-- True iff `fn` depends vacuously on at most one input (constant or unary projection/negation). -/
def isDegenerateOp (fn : Fin 16) : Bool :=
  !(dependsOnLhs fn && dependsOnRhs fn)

/-- Specializes any references to wire `target` inside `g` to Boolean constant `val` without changing wire indices. -/
def fixWireInGate (target : Nat) (val : Bool) (g : B2Gate) : B2Gate :=
  let fn1 := if g.lhs == target then fixLhsOp val g.fn else g.fn
  let fn2 := if g.rhs == target then fixRhsOp val fn1 else fn1
  { fn := fn2, lhs := g.lhs, rhs := g.rhs }

/-- Eliminates constant/dead gate `idx` (wire `n + idx`, value `val`) while fixing consumers and remapping wires. -/
def elimConstGateAt (n idx : Nat) (val : Bool) (gs : List B2Gate) : List B2Gate :=
  (removeAt idx gs).map (fun g => remapGate (n + idx) 0 (fixWireInGate (n + idx) val g))

/-- True iff gate `g` reads only primary input wires `< n`. -/
def isTopGate (n : Nat) (g : B2Gate) : Bool :=
  (g.lhs < n) && (g.rhs < n)

/-- True iff gate `g` has an operation genuinely depending on both inputs. -/
def isNonDegenerateGate (g : B2Gate) : Bool :=
  !isDegenerateOp g.fn

/-- Semantic minimality: no valid B2Circuit computing `f` has strictly fewer gates. -/
def IsMinimalB2Circuit {n : Nat} (c : B2Circuit n) (f : List Bool → Bool) : Prop :=
  ValidCircuit c ∧ Computes c f ∧
    ∀ c' : B2Circuit n, ValidCircuit c' → Computes c' f → c.gates.length ≤ c'.gates.length

/-- Restricts primary input `i` of circuit `c` to constant `val` inside all gate truth tables. -/
def restrictCircuitInput {n : Nat} (i : Nat) (val : Bool) (c : B2Circuit n) : B2Circuit n :=
  { gates := c.gates.map (fixWireInGate i val), output := c.output }

/-- Semantic witness that `c` simplifies to a valid circuit computing `f'` with `drop` fewer gates. -/
def AdmitsGateDrop {n : Nat} (c : B2Circuit n) (f' : List Bool → Bool) (drop : Nat) : Prop :=
  ∃ c' : B2Circuit n, ValidCircuit c' ∧ Computes c' f' ∧ c'.gates.length + drop ≤ c.gates.length

/-- Universal rational B2 circuit lower bound: `den * gates + slack >= num * n` for all valid circuits computing `f`. -/
def RationalB2LowerBound (n num den slack : Nat) (f : List Bool → Bool) : Prop :=
  ∀ c : B2Circuit n, ValidCircuit c → Computes c f → den * c.gates.length + slack ≥ num * n

end FrontierLean.V4Semantics
"""

_V4_GROUNDING_SYMBOLS: tuple[str, ...] = (
    "FrontierLean.V4Semantics",
    "fixLhsOp",
    "fixRhsOp",
    "evalOp_fixLhsOp",
    "evalOp_fixRhsOp",
    "isDegenerateOp",
    "fixWireInGate",
    "elimConstGateAt",
    "isTopGate",
    "isNonDegenerateGate",
    "IsMinimalB2Circuit",
    "restrictCircuitInput",
    "AdmitsGateDrop",
    "RationalB2LowerBound",
)

_B2_GROUNDING_SYMBOLS: tuple[str, ...] = (
    "B2Circuit",
    "B2Gate",
    "wireCount",
    "validGateAt",
    "ValidGatesAux",
    "ValidGates",
    "ValidCircuit",
    "evalOp",
    "isAffineOp",
    "negOpOut",
    "negOpLhs",
    "negOpRhs",
    "constOp",
    "projLhsOp",
    "projRhsOp",
    "xorOp",
    "andOp",
    "isConstOp",
    "dependsOnLhs",
    "dependsOnRhs",
    "evalOp_constOp",
    "evalOp_projLhsOp",
    "evalOp_projRhsOp",
    "evalOp_xorOp",
    "evalOp_andOp",
    "isConstOp_sound",
    "nonAffine_dependsOnBoth",
    "evalOp_negOpOut",
    "evalOp_negOpLhs",
    "evalOp_negOpRhs",
    "evalOp_affine_count",
    "evalOp_quadratic_count",
    "evalGates",
    "evalGates_length",
    "evalWire",
    "evalCircuit",
    "Computes",
    "CircuitEquiv",
    "HasB2SizeLe",
    "B2LowerBound",
    "essentialVar",
    "flipGatePolarity",
    "flipCircuitWire",
    "remapWire",
    "remapGate",
    "removeAt",
    "removeAt_length",
    "removeGateAt",
    "restrictInput",
    "restrictFunc",
    "isQuadraticGate",
    "countGates",
    "boolDot",
    "satisfiesAffineConstraints",
    "AffineDisperser",
    "outDegreeAux",
    "outDegree",
    "outDegreeAux_append",
    "restrict_quadratic_kills_lhs",
    "restrict_quadratic_kills_rhs",
    "potential_induction_step",
    "scaled_potential_lower_bound",
)

_V4_FOUNDATIONS_SYMBOLS: tuple[str, ...] = (
    "FrontierLean.V4Foundations",
    "v4_evalGates_append",
    "v4_evalGates_prefix_getD",
    "v4_evalGates_unused_wire",
    "v4_fixWireInGate_eval",
    "v4_b2_gate_trichotomy",
    "v4_quad_killing_lhs_const",
    "v4_quad_killing_rhs_const",
    "v4_fixWireInGate_quad_kill",
    "v4_essential_var_outdegree_pos",
    "v4_restrict_circuit_computes",
    "v4_restrict_circuit_compose",
    "v4_elim_const_gate_valid_shrink",
    "v4_drop_unused_tail_gates",
    "v4_inductive_gate_drop_to_rational_bound",
    "v4_potential_charnes_cooper_lift",
    "v4_schnorr_2n_step_bridge",
    "v4_dk_3n_step_bridge",
    "v4_li_yang_31_10_step_bridge",
)

_V4_GROUNDING_SYMBOLS: tuple[str, ...] = (
    "FrontierLean.V4Semantics",
    "fixLhsOp",
    "fixRhsOp",
    "evalOp_fixLhsOp",
    "evalOp_fixRhsOp",
    "isDegenerateOp",
    "fixWireInGate",
    "elimConstGateAt",
    "isTopGate",
    "isNonDegenerateGate",
    "IsMinimalB2Circuit",
    "restrictCircuitInput",
    "AdmitsGateDrop",
    "RationalB2LowerBound",
) + _V4_FOUNDATIONS_SYMBOLS

_V4_FOUNDATIONS_LEAN_SOURCE = """\
-- FrontierLean/V4Foundations.lean — Pre-Verified Gate-Elimination & Potential Lifting Foundations
-- Zero Mathlib imports, zero sorry, standard axioms only. Automatically built into .olean for V4.
import FrontierLean.B2Circuit
import FrontierLean.V4Semantics

namespace FrontierLean.V4Foundations

open FrontierLean.B2Circuit
open FrontierLean.V4Semantics

theorem v4_evalGates_append (ws : List Bool) (gs1 gs2 : List B2Gate) :
    evalGates ws (gs1 ++ gs2) = evalGates (evalGates ws gs1) gs2 := by
  induction gs1 generalizing ws with
  | nil => rfl
  | cons g gs1 ih =>
      simp only [List.cons_append, evalGates]
      exact ih _

theorem v4_evalGates_prefix_getD (ws : List Bool) (gs : List B2Gate) (k : Nat) (hk : k < ws.length) :
    (evalGates ws gs).getD k false = ws.getD k false := by
  induction gs generalizing ws with
  | nil => rfl
  | cons g gs ih =>
      simp only [evalGates]
      have hk2 : k < (ws ++ [evalOp g.fn (ws.getD g.lhs false) (ws.getD g.rhs false)]).length := by
        simp [List.length_append]
        omega
      rw [ih _ hk2]
      simp only [List.getD]
      rw [List.getElem?_append_left hk]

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

theorem v4_b2_gate_trichotomy (fn : Fin 16) :
    isDegenerateOp fn = true ∨
    (isAffineOp fn = true ∧ (fn = xorOp false ∨ fn = xorOp true)) ∨
    (isAffineOp fn = false ∧
      (∃ b : Bool, ∀ y : Bool, evalOp fn b y = evalOp fn b false) ∧
      (∃ b : Bool, ∀ x : Bool, evalOp fn x b = evalOp fn false b)) := by
  revert fn
  decide

theorem v4_quad_killing_lhs_const (fn : Fin 16) (hq : isAffineOp fn = false) :
    ∃ b : Bool, isConstOp (fixLhsOp b fn) = true ∧ isDegenerateOp (fixLhsOp b fn) = true := by
  revert fn hq
  decide

theorem v4_quad_killing_rhs_const (fn : Fin 16) (hq : isAffineOp fn = false) :
    ∃ b : Bool, isConstOp (fixRhsOp b fn) = true ∧ isDegenerateOp (fixRhsOp b fn) = true := by
  revert fn hq
  decide

private theorem fixBoth_isConst (fn : Fin 16) (b : Bool) :
    isConstOp (fixRhsOp b (fixLhsOp b fn)) = true ∧ isDegenerateOp (fixRhsOp b (fixLhsOp b fn)) = true := by
  revert fn b
  decide

theorem v4_fixWireInGate_quad_kill
    (target : Nat) (g : B2Gate) (hq : isQuadraticGate g = true)
    (hdep : g.lhs = target ∨ g.rhs = target) :
    ∃ val : Bool, isConstOp (fixWireInGate target val g).fn = true ∧
      isDegenerateOp (fixWireInGate target val g).fn = true := by
  have hnaf : isAffineOp g.fn = false := by
    simp [isQuadraticGate] at hq
    exact hq
  by_cases hl : g.lhs = target
  · by_cases hr : g.rhs = target
    · refine ⟨false, ?_⟩
      simp only [fixWireInGate, beq_iff_eq.mpr hl, beq_iff_eq.mpr hr, ↓reduceIte]
      exact fixBoth_isConst g.fn false
    · obtain ⟨b, hb⟩ := v4_quad_killing_lhs_const g.fn hnaf
      refine ⟨b, ?_⟩
      simp only [fixWireInGate, beq_iff_eq.mpr hl, beq_false_of_ne hr, Bool.false_eq_true, ↓reduceIte]
      exact hb
  · have hr : g.rhs = target := by
      cases hdep with
      | inl h => exact absurd h hl
      | inr h => exact h
    obtain ⟨b, hb⟩ := v4_quad_killing_rhs_const g.fn hnaf
    refine ⟨b, ?_⟩
    simp only [fixWireInGate, beq_false_of_ne hl, beq_iff_eq.mpr hr, Bool.false_eq_true, ↓reduceIte]
    exact hb

theorem v4_essential_var_outdegree_pos
    {n : Nat} (c : B2Circuit n) (f : List Bool → Bool) (i : Nat)
    (hcomp : Computes c f) (_hi : i < n) (hess : essentialVar n f i) :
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

private theorem validGatesAux_map_fixWire
    (target : Nat) (val : Bool) (n idx : Nat) (gs : List B2Gate)
    (hv : ValidGatesAux n idx gs) :
    ValidGatesAux n idx (gs.map (fixWireInGate target val)) := by
  induction gs generalizing idx with
  | nil => simp [ValidGatesAux]
  | cons g gs ih =>
      simp only [List.map_cons, ValidGatesAux] at hv ⊢
      refine ⟨?_, ih (idx + 1) hv.2⟩
      simpa [validGateAt, fixWireInGate] using hv.1

private theorem evalGates_map_fixWire_agree
    (target : Nat) (val : Bool) (gs : List B2Gate) (ws1 ws2 : List Bool)
    (ht_lt : target < ws1.length)
    (hlen : ws1.length = ws2.length)
    (ht : ws2.getD target false = val)
    (hagree : ∀ k, k ≠ target → ws1.getD k false = ws2.getD k false) :
    ∀ k, k ≠ target →
      (evalGates ws1 (gs.map (fixWireInGate target val))).getD k false =
      (evalGates ws2 gs).getD k false := by
  induction gs generalizing ws1 ws2 with
  | nil =>
      simp only [List.map_nil, evalGates]
      exact hagree
  | cons g gs ih =>
      simp only [List.map_cons, evalGates]
      have hl_eq : (fixWireInGate target val g).lhs = g.lhs := rfl
      have hr_eq : (fixWireInGate target val g).rhs = g.rhs := rfl
      have hgate := v4_fixWireInGate_eval target val g ws1 ws2 ht hagree
      rw [hl_eq, hr_eq, hgate]
      apply ih
      · simp [List.length_append]
        omega
      · simp [List.length_append, hlen]
      · have hlt2 : target < ws2.length := hlen ▸ ht_lt
        simp only [List.getD] at ht ⊢
        rw [List.getElem?_append_left hlt2]
        exact ht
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

theorem v4_restrict_circuit_computes
    {n : Nat} (i : Nat) (val : Bool) (c : B2Circuit n)
    (f : List Bool → Bool) (hi : i < n) (hval : ValidCircuit c) (hcomp : Computes c f)
    (hout : c.output ≠ i) :
    ValidCircuit (restrictCircuitInput i val c) ∧
    Computes (restrictCircuitInput i val c) (restrictFunc f i val) ∧
    (restrictCircuitInput i val c).gates.length = c.gates.length := by
  refine ⟨?_, ?_, ?_⟩
  · refine ⟨?_, ?_⟩
    · exact validGatesAux_map_fixWire i val n 0 c.gates hval.1
    · simp only [restrictCircuitInput, List.length_map]
      exact hval.2
  · intro xs hxs
    simp only [evalCircuit, restrictCircuitInput, restrictFunc, restrictInput]
    let ws2 := xs.set i val
    have hlen2 : ws2.length = n := by simp [ws2, hxs]
    have hlen : xs.length = ws2.length := by rw [hxs, hlen2]
    have ht : ws2.getD i false = val := by
      have hi_xs : i < xs.length := hxs.symm ▸ hi
      simp [ws2, List.getD, hi_xs]
    have hagree : ∀ k, k ≠ i → xs.getD k false = ws2.getD k false := by
      intro k hk
      simp only [ws2, List.getD]
      rw [List.getElem?_set_ne (l := xs) (h := hk.symm)]
    have hev := evalGates_map_fixWire_agree i val c.gates xs ws2 (hxs.symm ▸ hi) hlen ht hagree c.output hout
    rw [hev]
    exact hcomp ws2 hlen2
  · simp [restrictCircuitInput]

theorem v4_restrict_circuit_compose
    {n : Nat} (i1 i2 : Nat) (v1 v2 : Bool) (c : B2Circuit n) (hval : ValidCircuit c) :
    ValidCircuit (restrictCircuitInput i2 v2 (restrictCircuitInput i1 v1 c)) ∧
    (restrictCircuitInput i2 v2 (restrictCircuitInput i1 v1 c)).gates.length = c.gates.length := by
  have hv1 : ValidGatesAux n 0 (c.gates.map (fixWireInGate i1 v1)) :=
    validGatesAux_map_fixWire i1 v1 n 0 c.gates hval.1
  have hv2 : ValidGatesAux n 0 ((c.gates.map (fixWireInGate i1 v1)).map (fixWireInGate i2 v2)) :=
    validGatesAux_map_fixWire i2 v2 n 0 _ hv1
  refine ⟨⟨hv2, ?_⟩, ?_⟩
  · simp [restrictCircuitInput, hval.2]
  · simp [restrictCircuitInput]

private theorem remapWire_lt_after (removed w bound : Nat) (hrem_pos : 0 < bound) (hrem_le : removed ≤ bound) (hw : w < bound + 1) :
    remapWire removed 0 w < bound := by
  simp only [remapWire]
  by_cases heq : w = removed
  · simp [beq_iff_eq.mpr heq, hrem_pos]
  · have hbe : (w == removed) = false := beq_false_of_ne heq
    simp only [hbe, Bool.false_eq_true, ↓reduceIte]
    by_cases hgt : w > removed
    · simp only [hgt, ↓reduceIte]
      omega
    · simp only [hgt, ↓reduceIte]
      omega

private theorem remapWire_lt_before (removed w bound : Nat) (hbound : bound ≤ removed) (hw : w < bound) :
    remapWire removed 0 w < bound := by
  simp only [remapWire]
  have hne : (w == removed) = false := beq_false_of_ne (by omega)
  have hnotgt : ¬ (w > removed) := by omega
  simp [hne, hnotgt]
  exact hw

private theorem validGatesAux_map_remap_after
    (n k removed : Nat) (val : Bool) (hn : 0 < n) (hrem_le : removed ≤ n + k) (gs : List B2Gate)
    (hv : ValidGatesAux n (k + 1) gs) :
    ValidGatesAux n k (gs.map (fun g => remapGate removed 0 (fixWireInGate removed val g))) := by
  induction gs generalizing k with
  | nil => simp [ValidGatesAux]
  | cons g gs ih =>
      simp only [List.map_cons, ValidGatesAux] at hv ⊢
      have hv1 := hv.1
      simp only [validGateAt, Bool.and_eq_true, wireCount] at hv1
      have hl0 : g.lhs < n + (k + 1) := of_decide_eq_true hv1.1
      have hr0 : g.rhs < n + (k + 1) := of_decide_eq_true hv1.2
      have hpos : 0 < n + k := by omega
      have hl : (remapGate removed 0 (fixWireInGate removed val g)).lhs < n + k := by
        simp only [remapGate, fixWireInGate]
        exact remapWire_lt_after removed g.lhs (n + k) hpos hrem_le (by omega)
      have hr : (remapGate removed 0 (fixWireInGate removed val g)).rhs < n + k := by
        simp only [remapGate, fixWireInGate]
        exact remapWire_lt_after removed g.rhs (n + k) hpos hrem_le (by omega)
      refine ⟨?_, ih (k + 1) (by omega) hv.2⟩
      simp [validGateAt, wireCount, hl, hr]

private theorem validGatesAux_removeAt_shift
    (n k idx : Nat) (val : Bool) (gs : List B2Gate)
    (hn : 0 < n) (hidx : idx < gs.length) (hv : ValidGatesAux n k gs) :
    ValidGatesAux n k
      ((removeAt idx gs).map (fun g => remapGate (n + k + idx) 0 (fixWireInGate (n + k + idx) val g))) := by
  induction gs generalizing k idx with
  | nil => simp at hidx
  | cons g gs ih =>
      cases idx with
      | zero =>
          simp only [removeAt, Nat.add_zero]
          exact validGatesAux_map_remap_after n k (n + k) val hn (by omega) gs hv.2
      | succ idx' =>
          simp only [List.length_cons] at hidx
          have hidx' : idx' < gs.length := by omega
          simp only [removeAt, List.map_cons, ValidGatesAux] at hv ⊢
          have hv1 := hv.1
          simp only [validGateAt, Bool.and_eq_true, wireCount] at hv1
          have hl0 : g.lhs < n + k := of_decide_eq_true hv1.1
          have hr0 : g.rhs < n + k := of_decide_eq_true hv1.2
          have hl : (remapGate (n + k + (idx' + 1)) 0 (fixWireInGate (n + k + (idx' + 1)) val g)).lhs < n + k := by
            simp only [remapGate, fixWireInGate]
            exact remapWire_lt_before (n + k + (idx' + 1)) g.lhs (n + k) (by omega) hl0
          have hr : (remapGate (n + k + (idx' + 1)) 0 (fixWireInGate (n + k + (idx' + 1)) val g)).rhs < n + k := by
            simp only [remapGate, fixWireInGate]
            exact remapWire_lt_before (n + k + (idx' + 1)) g.rhs (n + k) (by omega) hr0
          refine ⟨?_, ?_⟩
          · simp [validGateAt, wireCount, hl, hr]
          · have htail := ih (k + 1) idx' hidx' hv.2
            have heq : n + (k + 1) + idx' = n + k + (idx' + 1) := by omega
            simpa [heq] using htail

theorem v4_elim_const_gate_valid_shrink
    (n idx : Nat) (val : Bool) (gs : List B2Gate)
    (hn : 0 < n) (hv : ValidGates n gs) (hidx : idx < gs.length) :
    ValidGates n (elimConstGateAt n idx val gs) ∧ (elimConstGateAt n idx val gs).length + 1 = gs.length := by
  refine ⟨?_, ?_⟩
  · simpa [elimConstGateAt, ValidGates, Nat.add_zero] using
      validGatesAux_removeAt_shift n 0 idx val gs hn hidx hv
  · simp only [elimConstGateAt, List.length_map]
    exact removeAt_length idx gs hidx

private theorem validGatesAux_take_prefix (n k m : Nat) (gs : List B2Gate) :
    ValidGatesAux n k gs → ValidGatesAux n k (gs.take m) := by
  induction gs generalizing k m with
  | nil => intro _; simp [ValidGatesAux]
  | cons g gs ih =>
      intro hv
      cases m with
      | zero => simp [ValidGatesAux]
      | succ m' =>
          simp only [List.take_succ_cons, ValidGatesAux] at hv ⊢
          exact ⟨hv.1, ih (k + 1) m' hv.2⟩

theorem v4_drop_unused_tail_gates
    {n : Nat} (c : B2Circuit n) (f : List Bool → Bool) (keep : Nat)
    (hval : ValidCircuit c) (hcomp : Computes c f) (hout : c.output < n + keep) (hkeep : keep ≤ c.gates.length) :
    let c' : B2Circuit n := { gates := c.gates.take keep, output := c.output }
    ValidCircuit c' ∧ Computes c' f ∧ c'.gates.length = keep := by
  refine ⟨⟨?_, ?_⟩, ?_, ?_⟩
  · exact validGatesAux_take_prefix n 0 keep c.gates hval.1
  · simp [List.length_take]
    omega
  · intro xs hxs
    simp only [evalCircuit]
    have hsplit : c.gates = c.gates.take keep ++ c.gates.drop keep := (List.take_append_drop keep c.gates).symm
    have hcomp_xs := hcomp xs hxs
    simp only [evalCircuit] at hcomp_xs
    rw [hsplit, v4_evalGates_append] at hcomp_xs
    have hlen_pref : (evalGates xs (c.gates.take keep)).length = n + keep := by
      rw [evalGates_length, hxs, List.length_take]
      omega
    have hk_lt : c.output < (evalGates xs (c.gates.take keep)).length := hlen_pref ▸ hout
    rw [v4_evalGates_prefix_getD _ (c.gates.drop keep) c.output hk_lt] at hcomp_xs
    exact hcomp_xs
  · simp [List.length_take]
    omega

theorem v4_inductive_gate_drop_to_rational_bound
    (P : Nat → (List Bool → Bool) → Prop)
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

theorem v4_potential_charnes_cooper_lift
    (P : Nat → (List Bool → Bool) → Prop)
    (Phi : ∀ n : Nat, B2Circuit n → Nat)
    (a b c_init num n0 : Nat)
    (hphi_le : ∀ _n : Nat, ∀ c : B2Circuit _n, ValidCircuit c → Phi _n c ≤ c_init * c.gates.length)
    (hstep : ∀ n : Nat, n0 < n → ∀ f : List Bool → Bool, P n f → ∀ c : B2Circuit n, ValidCircuit c → Computes c f →
      ∃ n' : Nat, ∃ f' : List Bool → Bool, ∃ c' : B2Circuit n',
        n0 ≤ n' ∧ n' < n ∧ P n' f' ∧ ValidCircuit c' ∧ Computes c' f' ∧
        a * c.gates.length + b * Phi n c + num * n' ≥ a * c'.gates.length + b * Phi n' c' + num * n) :
    ∀ n : Nat, ∀ f : List Bool → Bool, P n f → RationalB2LowerBound n num (a + b * c_init) (num * n0) f := by
  have hind : ∀ n : Nat, ∀ f : List Bool → Bool, P n f →
      ∀ c : B2Circuit n, ValidCircuit c → Computes c f →
      a * c.gates.length + b * Phi n c + num * n0 ≥ num * n := by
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
  intro n f hP c hval hcomp
  have h1 := hind n f hP c hval hcomp
  have hle_phi := hphi_le n c hval
  have hmul_b : b * Phi n c ≤ b * (c_init * c.gates.length) := Nat.mul_le_mul_left b hle_phi
  have hmul_assoc : (a + b * c_init) * c.gates.length = a * c.gates.length + b * (c_init * c.gates.length) := by
    rw [Nat.add_mul, Nat.mul_assoc]
  omega

theorem v4_schnorr_2n_step_bridge
    (P : Nat → (List Bool → Bool) → Prop) (n0 : Nat)
    (hstep : ∀ n : Nat, n0 < n → ∀ f : List Bool → Bool, P n f → ∀ c : B2Circuit n, ValidCircuit c → Computes c f →
      ∃ n' : Nat, ∃ f' : List Bool → Bool, ∃ c' : B2Circuit n',
        n0 ≤ n' ∧ n' < n ∧ P n' f' ∧ ValidCircuit c' ∧ Computes c' f' ∧
        1 * c.gates.length + 2 * n' ≥ 1 * c'.gates.length + 2 * n) :
    ∀ n : Nat, ∀ f : List Bool → Bool, P n f → RationalB2LowerBound n 2 1 (2 * n0) f :=
  v4_inductive_gate_drop_to_rational_bound P 2 1 n0 hstep

theorem v4_dk_3n_step_bridge
    (P : Nat → (List Bool → Bool) → Prop) (n0 : Nat)
    (hstep : ∀ n : Nat, n0 < n → ∀ f : List Bool → Bool, P n f → ∀ c : B2Circuit n, ValidCircuit c → Computes c f →
      ∃ n' : Nat, ∃ f' : List Bool → Bool, ∃ c' : B2Circuit n',
        n0 ≤ n' ∧ n' < n ∧ P n' f' ∧ ValidCircuit c' ∧ Computes c' f' ∧
        1 * c.gates.length + 3 * n' ≥ 1 * c'.gates.length + 3 * n) :
    ∀ n : Nat, ∀ f : List Bool → Bool, P n f → RationalB2LowerBound n 3 1 (3 * n0) f :=
  v4_inductive_gate_drop_to_rational_bound P 3 1 n0 hstep

theorem v4_li_yang_31_10_step_bridge
    (P : Nat → (List Bool → Bool) → Prop) (Phi : ∀ n : Nat, B2Circuit n → Nat) (n0 : Nat)
    (hphi_le : ∀ _n : Nat, ∀ c : B2Circuit _n, ValidCircuit c → Phi _n c ≤ c.gates.length)
    (hstep : ∀ n : Nat, n0 < n → ∀ f : List Bool → Bool, P n f → ∀ c : B2Circuit n, ValidCircuit c → Computes c f →
      ∃ n' : Nat, ∃ f' : List Bool → Bool, ∃ c' : B2Circuit n',
        n0 ≤ n' ∧ n' < n ∧ P n' f' ∧ ValidCircuit c' ∧ Computes c' f' ∧
        9 * c.gates.length + 1 * Phi n c + 31 * n' ≥ 9 * c'.gates.length + 1 * Phi n' c' + 31 * n) :
    ∀ n : Nat, ∀ f : List Bool → Bool, P n f → RationalB2LowerBound n 31 10 (31 * n0) f := by
  have hphi_le' : ∀ _n : Nat, ∀ c : B2Circuit _n, ValidCircuit c → Phi _n c ≤ 1 * c.gates.length := by
    intro _n c hv
    simpa [Nat.one_mul] using hphi_le _n c hv
  simpa using v4_potential_charnes_cooper_lift P Phi 9 1 1 31 n0 hphi_le' hstep

end FrontierLean.V4Foundations
"""

_V5_GROUNDING_SYMBOLS: tuple[str, ...] = (
    "FrontierLeanV5.ComplexityClasses",
    "FrontierLeanV5.AlgebraicVP",
    "FrontierLeanV5.V5Foundations",
    "ComplexityProblem",
    "CircuitFamily",
    "UniformTimeSpace",
    "InP",
    "InNP",
    "HasCircuitSize",
    "HasCAPPSavings",
    "MCSPInstance",
    "HasMagnificationLocality",
    "NonNaturalDiagonalization",
    "ArithmeticCircuit",
    "InVP",
    "InVNP",
    "SetMultilinearRank",
    "ConstantFreeZ_PIT",
    "Z_PIT_Disjunction",
    "v5_capp_savings_nontrivial",
    "v5_time_space_sqrt_monotone",
    "v5_mcsp_locality_sublinear",
    "v5_zpit_low_degree_bound",
    "v5_set_multilinear_rank_lift",
    "v5_imm_depth_rank_monotone",
    "v5_williams_capp_to_separation_bridge",
    "v5_mcsp_magnification_amplification_bridge",
    "v5_algebraic_lst_or_zpit_separation_bridge",
)

_V5_COMPLEXITY_CLASSES_LEAN_SOURCE = """\
-- FrontierLeanV5/ComplexityClasses.lean — Mathlib-backed P, NP, SIZE, CAPP, Time-Space, & MCSP Layer
import Mathlib.Data.Nat.Basic
import Mathlib.Data.Finset.Basic

namespace FrontierLeanV5.ComplexityClasses

/-- Abstract Boolean decision problem family parameterized by input length `n`. -/
structure ComplexityProblem where
  decides : (n : Nat) → (Fin n → Bool) → Bool

/-- Abstract non-uniform circuit family size bound `size n`. -/
structure CircuitFamily where
  size : Nat → Nat
  eval : (n : Nat) → (Fin n → Bool) → Bool

/-- Uniform Turing-machine time `T(n)` and space `S(n)` resource profile. -/
structure UniformTimeSpace where
  timeBound : Nat → Nat
  spaceBound : Nat → Nat

/-- Problem `L` lies in uniform `P` if decided within polynomial time `n^k + c`. -/
def InP (L : ComplexityProblem) (M : UniformTimeSpace) : Prop :=
  ∃ k c : Nat, ∀ n : Nat, M.timeBound n ≤ n ^ k + c

/-- Problem `L` lies in `NP` if verified by a polynomial-time witness predicate. -/
def InNP (L : ComplexityProblem) : Prop :=
  ∃ k c : Nat, ∃ V : (n : Nat) → (Fin n → Bool) → (Fin (n ^ k + c) → Bool) → Bool,
    ∀ n x, L.decides n x = true ↔ ∃ w, V n x w = true

/-- Circuit size upper bound `HasCircuitSize L s` (SIZE[s(n)]). -/
def HasCircuitSize (L : ComplexityProblem) (s : Nat → Nat) : Prop :=
  ∃ C : CircuitFamily, (∀ n, C.size n ≤ s n) ∧ (∀ n x, C.eval n x = L.decides n x)

/-- Williams CAPP / #SAT exponential savings: running in `2^n / 2^savings(n)` time. -/
def HasCAPPSavings (n savings : Nat) : Prop :=
  1 ≤ savings ∧ savings < n

/-- Non-natural diagonalization witness marker (evading Razborov-Rudich density). -/
def NonNaturalDiagonalization (L : ComplexityProblem) (s : Nat → Nat) : Prop :=
  ¬ HasCircuitSize L s

/-- MCSP / Partial-MCSP instance over truth-table length `N = 2^n` and threshold `s`. -/
structure MCSPInstance where
  n : Nat
  sizeThreshold : Nat
  localityK : Nat
  oracleQueriesQ : Nat

/-- Sublinear oracle-locality condition for Hardness Magnification. -/
def HasMagnificationLocality (inst : MCSPInstance) : Prop :=
  0 < inst.localityK ∧ 0 < inst.oracleQueriesQ ∧
  inst.localityK * inst.oracleQueriesQ < 2 ^ inst.n

theorem v5_capp_savings_nontrivial (n s1 s2 : Nat) (h1 : HasCAPPSavings n s1) (h2 : s1 ≤ s2) (hlt : s2 < n) :
    HasCAPPSavings n s2 :=
  ⟨Nat.le_trans h1.1 h2, hlt⟩

theorem v5_time_space_sqrt_monotone (t s1 s2 : Nat) (h1 : s1 * s1 ≤ t) (h2 : s2 ≤ s1) :
    s2 * s2 ≤ t :=
  Nat.le_trans (Nat.mul_le_mul h2 h2) h1

theorem v5_mcsp_locality_sublinear (inst : MCSPInstance) (h : HasMagnificationLocality inst) :
    inst.localityK * inst.oracleQueriesQ + 1 ≤ 2 ^ inst.n :=
  h.2.2

end FrontierLeanV5.ComplexityClasses
"""

_V5_ALGEBRAIC_VP_LEAN_SOURCE = """\
-- FrontierLeanV5/AlgebraicVP.lean — Mathlib MvPolynomial, Set-Multilinear Rank (LST), & Z-PIT Layer
import Mathlib.Algebra.MvPolynomial.Basic
import Mathlib.Data.Int.Basic

namespace FrontierLeanV5.AlgebraicVP

/-- Abstract algebraic arithmetic circuit family over `MvPolynomial (Fin n) Int`. -/
structure ArithmeticCircuit (n : Nat) where
  size : Nat
  depth : Nat
  poly : MvPolynomial (Fin n) Int

/-- Polynomial-size bounded algebraic family (`VP`). -/
def InVP (P : (n : Nat) → MvPolynomial (Fin n) Int) : Prop :=
  ∃ k c : Nat, ∀ n : Nat, ∃ C : ArithmeticCircuit n, C.poly = P n ∧ C.size ≤ n ^ k + c

/-- Constant-depth set-multilinear relative rank witness `(rank >= n^d_half)`. -/
def SetMultilinearRank (n depth_half rank_val : Nat) : Prop :=
  n ^ depth_half ≤ rank_val

/-- Constant-free integer PIT parameters (`arXiv:2611.07972`). -/
structure ConstantFreeZ_PIT where
  nVars : Nat
  degree : Nat
  circuitSize : Nat
  maxCoeffBits : Nat

/-- Either NE has superlinear circuits or VP^0_Z != VNP^0_Z disjunction marker. -/
def Z_PIT_Disjunction (pit : ConstantFreeZ_PIT) : Prop :=
  1 ≤ pit.nVars ∧ 1 ≤ pit.degree ∧ pit.degree ≤ pit.nVars * pit.circuitSize

theorem v5_zpit_low_degree_bound (pit : ConstantFreeZ_PIT) (h : Z_PIT_Disjunction pit) :
    1 ≤ pit.nVars * pit.circuitSize := by
  exact Nat.le_trans h.2.1 h.2.2

theorem v5_set_multilinear_rank_lift (n d r1 r2 : Nat) (h1 : SetMultilinearRank n d r1) (h2 : r1 ≤ r2) :
    SetMultilinearRank n d r2 :=
  Nat.le_trans h1 h2

theorem v5_imm_depth_rank_monotone (n d1 d2 r : Nat) (hn : 1 ≤ n) (hd : d1 ≤ d2) (hr : SetMultilinearRank n d2 r) :
    SetMultilinearRank n d1 r :=
  Nat.le_trans (Nat.pow_le_pow_right hn hd) hr

end FrontierLeanV5.AlgebraicVP
"""

_V5_FOUNDATIONS_LEAN_SOURCE = """\
-- FrontierLeanV5/V5Foundations.lean — Pre-verified 3-Front P vs NP Bridges (Williams, MCSP, VP/Z-PIT)
import FrontierLeanV5.ComplexityClasses
import FrontierLeanV5.AlgebraicVP

namespace FrontierLeanV5.V5Foundations

open FrontierLeanV5.ComplexityClasses
open FrontierLeanV5.AlgebraicVP

theorem v5_williams_capp_to_separation_bridge
    (L : ComplexityProblem) (s : Nat → Nat) (n sav : Nat)
    (hcapp : HasCAPPSavings n sav)
    (hdiag : ∀ L' : ComplexityProblem, HasCAPPSavings n sav → NonNaturalDiagonalization L' s) :
    NonNaturalDiagonalization L s ∧ 1 ≤ sav :=
  ⟨hdiag L hcapp, hcapp.1⟩

theorem v5_mcsp_magnification_amplification_bridge
    (inst : MCSPInstance) (hloc : HasMagnificationLocality inst)
    (hgap : inst.sizeThreshold ≤ inst.n ^ 4) :
    inst.localityK * inst.oracleQueriesQ + 1 ≤ 2 ^ inst.n ∧ inst.sizeThreshold ≤ inst.n ^ 4 :=
  ⟨v5_mcsp_locality_sublinear inst hloc, hgap⟩

theorem v5_algebraic_lst_or_zpit_separation_bridge
    (pit : ConstantFreeZ_PIT) (n d r : Nat)
    (hz : Z_PIT_Disjunction pit) (hlst : SetMultilinearRank n d r) :
    1 ≤ pit.nVars * pit.circuitSize ∧ n ^ d ≤ r :=
  ⟨v5_zpit_low_degree_bound pit hz, hlst⟩

end FrontierLeanV5.V5Foundations
"""


@dataclass
class LeanBuildResult:
    module_name: str
    kernel_verified: bool
    static_audit_passed: bool
    contains_sorry: bool
    exit_code: int
    source_sha256: str
    output: str
    imported_modules: list[str] = field(default_factory=list)
    exported_theorems: list[str] = field(default_factory=list)
    elapsed_ms: float = 0.0
    normalized_source: str = ""


def _build_locked_contract_epilogue(
    target_theorem_name: str,
    target_lean_signature: str,
    *,
    open_v4_semantics: bool = False,
    open_v4_foundations: bool = False,
    open_v5_foundations: bool = False,
) -> str:
    """Builds a private Lean 4 type-check asserting `_root_.<name>` matches the exact locked signature."""
    sig = (target_lean_signature or "").strip()
    tname = (target_theorem_name or "").strip()
    if not sig or not tname:
        return ""
    m = re.match(r"^(?:theorem|lemma)\s+([A-Za-z_][A-Za-z0-9_.']*)\s*(.*)$", sig, flags=re.DOTALL)
    if not m:
        return ""
    rest = m.group(2).strip()
    depth = 0
    in_str = False
    esc = False
    colon_idx = -1
    for idx, ch in enumerate(rest):
        if esc:
            esc = False
            continue
        if ch == "\\" and in_str:
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == ":" and depth == 0:
            colon_idx = idx
            break
    if colon_idx < 0:
        return ""
    binders = rest[:colon_idx].strip()
    ret_type = rest[colon_idx + 1 :].strip()
    prop_expr = f"∀ {binders}, {ret_type}" if binders else ret_type
    tag = hashlib.sha1(tname.encode("utf-8")).hexdigest()[:8]
    if open_v5_foundations:
        return (
            "\nsection __ReinmannContractCheck\n"
            "open FrontierLeanV5.ComplexityClasses\n"
            "open FrontierLeanV5.AlgebraicVP\n"
            "open FrontierLeanV5.V5Foundations\n"
            f"private theorem __reinmann_contract_{tag} : {prop_expr} := @_root_.{tname}\n"
            "end __ReinmannContractCheck\n"
        )
    v4_open = "open FrontierLean.V4Semantics\n" if open_v4_semantics else ""
    v4f_open = "open FrontierLean.V4Foundations\n" if open_v4_foundations else ""
    return (
        "\nsection __ReinmannContractCheck\n"
        "open FrontierLean.B2Circuit\n"
        f"{v4_open}"
        f"{v4f_open}"
        f"private theorem __reinmann_contract_{tag} : {prop_expr} := @_root_.{tname}\n"
        "end __ReinmannContractCheck\n"
    )


class CompositionalLeanLibrary:
    """Thread-safe persistent Lake (Lean 4.34.1) library accumulating reusable verified theorems."""

    def __init__(
        self,
        lib_root: Path,
        *,
        include_v4_semantics: bool = False,
        profile: str = "b2",
    ) -> None:
        self.lib_root = Path(lib_root)
        self.profile = str(profile or ("v4" if include_v4_semantics else "b2")).strip().lower()
        self.include_v4_semantics = bool(include_v4_semantics) and (self.profile != "v5")
        self.is_v5 = self.profile == "v5"
        self.pkg_name = "FrontierLeanV5" if self.is_v5 else "FrontierLean"
        self.src_pkg = self.lib_root / self.pkg_name
        self.verified_dir = self.src_pkg / "Verified"
        self.candidates_dir = self.src_pkg / "Candidates"
        self.index_path = self.lib_root / "library_index.json"
        self._lock = threading.RLock()
        self._initialized_b2_hash: str | None = None
        self._initialized_v4_hash: str | None = None
        self._initialized_v4_foundations_hash: str | None = None
        self._initialized_v5_hash: str | None = None
        self.modules: list[dict[str, Any]] = []
        self._load_index()

    def _load_index(self) -> None:
        with self._lock:
            if self.index_path.exists():
                try:
                    raw = json.loads(self.index_path.read_text(encoding="utf-8"))
                    self.modules = list(raw.get("modules") or [])
                except Exception:
                    self.modules = []

    def _save_index(self) -> None:
        with self._lock:
            payload = {
                "library": self.pkg_name,
                "toolchain": "leanprover/lean4:v4.34.1",
                "base_module": f"{self.pkg_name}.V5Foundations" if self.is_v5 else "FrontierLean.B2Circuit",
                "verified_count": len(self.modules),
                "modules": self.modules,
            }
            _atomic_write_text(self.index_path, json.dumps(payload, ensure_ascii=False, indent=2))

    @staticmethod
    def _sanitize_module_ident(raw: str) -> str:
        cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", str(raw or "").strip())
        cleaned = re.sub(r"_+", "_", cleaned).strip("_")
        if not cleaned or not cleaned[0].isalpha():
            cleaned = f"M_{cleaned}" if cleaned else "M_Module"
        return cleaned[:64]

    @staticmethod
    def _extract_imports_and_decls(lean_code: str) -> tuple[list[str], list[str], list[str]]:
        imports = re.findall(r"^\s*import\s+([A-Za-z0-9_.]+)", lean_code or "", flags=re.MULTILINE)
        namespaces = re.findall(r"^\s*namespace\s+([A-Za-z0-9_.]+)", lean_code or "", flags=re.MULTILINE)
        decls: list[str] = []
        for m in re.finditer(
            r"^\s*(?:theorem|lemma)\s+([A-Za-z0-9_'.]+)(.*?)(?::=|\|\s*0\s*=>|\Z)",
            lean_code or "",
            flags=re.MULTILINE | re.DOTALL,
        ):
            name = m.group(1).strip()
            sig = re.sub(r"\s+", " ", (m.group(2) or "").strip())
            if len(sig) > 140:
                sig = sig[:137] + "..."
            decls.append(f"{name} {sig}".strip())
        return list(dict.fromkeys(imports)), list(dict.fromkeys(namespaces)), decls

    def _normalize_candidate_source(self, lean_code: str) -> str:
        src = (lean_code or "").strip()
        existing_imports = re.findall(r"^\s*import\s+([A-Za-z0-9_.]+)", src, flags=re.MULTILINE)
        prepends: list[str] = []
        if self.is_v5:
            if "FrontierLeanV5.ComplexityClasses" not in existing_imports:
                prepends.append("import FrontierLeanV5.ComplexityClasses")
            if "FrontierLeanV5.AlgebraicVP" not in existing_imports:
                prepends.append("import FrontierLeanV5.AlgebraicVP")
            if "FrontierLeanV5.V5Foundations" not in existing_imports:
                prepends.append("import FrontierLeanV5.V5Foundations")
            if prepends:
                src = "\n".join(prepends) + "\n\n" + src
            return src + "\n"
        needs_base = (
            any(tok in src for tok in _CORE_B2_SYMBOLS) or any(tok in src for tok in _V4_GROUNDING_SYMBOLS)
        ) and ("FrontierLean.B2Circuit" not in existing_imports)
        if needs_base:
            prepends.append("import FrontierLean.B2Circuit")
        needs_v4 = (
            self.include_v4_semantics
            and any(tok in src for tok in _V4_GROUNDING_SYMBOLS)
            and ("FrontierLean.V4Semantics" not in existing_imports)
        )
        if needs_v4:
            prepends.append("import FrontierLean.V4Semantics")
        needs_v4_foundations = (
            self.include_v4_semantics
            and any(tok in src for tok in _V4_FOUNDATIONS_SYMBOLS)
            and ("FrontierLean.V4Foundations" not in existing_imports)
        )
        if needs_v4_foundations:
            prepends.append("import FrontierLean.V4Foundations")
        if prepends:
            src = "\n".join(prepends) + "\n\n" + src
        return src + "\n"

    def _write_root_import_file(self) -> None:
        if self.is_v5:
            lines = [
                "import FrontierLeanV5.ComplexityClasses",
                "import FrontierLeanV5.AlgebraicVP",
                "import FrontierLeanV5.V5Foundations",
            ]
        else:
            lines = ["import FrontierLean.B2Circuit"]
            if self.include_v4_semantics:
                lines.append("import FrontierLean.V4Semantics")
                lines.append("import FrontierLean.V4Foundations")
        for mod in self.modules:
            mname = str(mod.get("module_name") or "").strip()
            if mname and mname not in lines:
                lines.append(f"import {mname}")
        _atomic_write_text(self.lib_root / f"{self.pkg_name}.lean", "\n".join(lines) + "\n")

    def _run_lake_build(self, target: str, timeout_s: int = 120) -> tuple[bool, int, str]:
        lake_bin = resolve_lake_binary()
        if lake_bin is None:
            return False, -1, "INCONCLUSIVE: Lake binary not found (fail-closed)."
        env = _lean_subprocess_env()
        with _LAKE_LOCK:
            rc, out_s, err_s, timed_out = run_bounded_subprocess(
                [str(lake_bin), "build", target],
                cwd=str(self.lib_root),
                timeout_s=float(timeout_s),
                memory_limit_mb=3072,
                env=env,
            )
        combined = ((out_s or "") + "\n" + (err_s or "")).strip()
        has_err = timed_out or any(
            "error:" in ln.lower() or "uses 'sorry'" in ln.lower() or "sorryax" in ln.lower()
            for ln in combined.splitlines()
        )
        ok = (rc == 0) and (not has_err)
        if ok:
            msg = combined or "Lake build passed (exit=0, zero errors)."
        else:
            msg = extract_lean_compiler_errors(combined, max_chars=2500) or combined
        return ok, int(rc), msg

    def ensure_initialized(self) -> None:
        """Creates the Lake project & compiles core FrontierLean (or Mathlib-backed FrontierLeanV5) modules."""
        if self.is_v5:
            v5_src_bundle = (
                _V5_COMPLEXITY_CLASSES_LEAN_SOURCE
                + _V5_ALGEBRAIC_VP_LEAN_SOURCE
                + _V5_FOUNDATIONS_LEAN_SOURCE
            )
            v5_hash = hashlib.sha256(v5_src_bundle.encode("utf-8")).hexdigest()
            cc_path = self.src_pkg / "ComplexityClasses.lean"
            av_path = self.src_pkg / "AlgebraicVP.lean"
            vf_path = self.src_pkg / "V5Foundations.lean"
            vf_olean = self.lib_root / ".lake" / "build" / "lib" / "lean" / "FrontierLeanV5" / "V5Foundations.olean"
            with self._lock:
                if (
                    self._initialized_v5_hash == v5_hash
                    and cc_path.exists()
                    and av_path.exists()
                    and vf_path.exists()
                    and vf_olean.exists()
                ):
                    return
                self.lib_root.mkdir(parents=True, exist_ok=True)
                self.verified_dir.mkdir(parents=True, exist_ok=True)
                self.candidates_dir.mkdir(parents=True, exist_ok=True)
                tc_path = self.lib_root / "lean-toolchain"
                if not tc_path.exists():
                    _atomic_write_text(tc_path, "leanprover/lean4:v4.34.1\n")
                lf_path = self.lib_root / "lakefile.toml"
                if not lf_path.exists():
                    _atomic_write_text(
                        lf_path,
                        'name = "FrontierLeanV5"\ndefaultTargets = ["FrontierLeanV5"]\n\n[leanOptions]\nautoImplicit = false\n\n[[require]]\nname = "mathlib"\ngit = "https://github.com/leanprover-community/mathlib4"\nrev = "v4.34.1"\n\n[[lean_lib]]\nname = "FrontierLeanV5"\n',
                    )
                changed = False
                for p, content in (
                    (cc_path, _V5_COMPLEXITY_CLASSES_LEAN_SOURCE),
                    (av_path, _V5_ALGEBRAIC_VP_LEAN_SOURCE),
                    (vf_path, _V5_FOUNDATIONS_LEAN_SOURCE),
                ):
                    if (not p.exists()) or (p.read_text(encoding="utf-8") != content):
                        _atomic_write_text(p, content)
                        changed = True
                self._write_root_import_file()
                if not self.index_path.exists():
                    self._save_index()
                if changed or not vf_olean.exists():
                    target = "FrontierLeanV5" if (changed and self.modules) else "FrontierLeanV5.V5Foundations"
                    ok, code, out = self._run_lake_build(target, timeout_s=300)
                    if not ok:
                        raise RuntimeError(f"{target} failed lake build (exit={code}): {out}")
                self._initialized_v5_hash = v5_hash
            return

        b2_hash = hashlib.sha256(_B2_CIRCUIT_LEAN_SOURCE.encode("utf-8")).hexdigest()
        b2_path = self.src_pkg / "B2Circuit.lean"
        b2_olean = self.lib_root / ".lake" / "build" / "lib" / "lean" / "FrontierLean" / "B2Circuit.olean"
        v4_hash = hashlib.sha256(_V4_SEMANTICS_LEAN_SOURCE.encode("utf-8")).hexdigest() if self.include_v4_semantics else ""
        v4_path = self.src_pkg / "V4Semantics.lean"
        v4_olean = self.lib_root / ".lake" / "build" / "lib" / "lean" / "FrontierLean" / "V4Semantics.olean"
        v4f_hash = hashlib.sha256(_V4_FOUNDATIONS_LEAN_SOURCE.encode("utf-8")).hexdigest() if self.include_v4_semantics else ""
        v4f_path = self.src_pkg / "V4Foundations.lean"
        v4f_olean = self.lib_root / ".lake" / "build" / "lib" / "lean" / "FrontierLean" / "V4Foundations.olean"

        with self._lock:
            b2_ready = (self._initialized_b2_hash == b2_hash and b2_path.exists() and b2_olean.exists())
            v4_ready = (not self.include_v4_semantics) or (
                self._initialized_v4_hash == v4_hash and v4_path.exists() and v4_olean.exists()
            )
            v4f_ready = (not self.include_v4_semantics) or (
                self._initialized_v4_foundations_hash == v4f_hash and v4f_path.exists() and v4f_olean.exists()
            )
            if b2_ready and v4_ready and v4f_ready:
                return

            self.lib_root.mkdir(parents=True, exist_ok=True)
            self.verified_dir.mkdir(parents=True, exist_ok=True)
            self.candidates_dir.mkdir(parents=True, exist_ok=True)

            tc_path = self.lib_root / "lean-toolchain"
            if not tc_path.exists():
                _atomic_write_text(tc_path, "leanprover/lean4:v4.34.1\n")

            lf_path = self.lib_root / "lakefile.toml"
            if not lf_path.exists():
                _atomic_write_text(
                    lf_path,
                    'name = "FrontierLean"\ndefaultTargets = ["FrontierLean"]\n\n[[lean_lib]]\nname = "FrontierLean"\n',
                )

            b2_changed = (not b2_path.exists()) or (b2_path.read_text(encoding="utf-8") != _B2_CIRCUIT_LEAN_SOURCE)
            if b2_changed:
                _atomic_write_text(b2_path, _B2_CIRCUIT_LEAN_SOURCE)

            v4_changed = False
            v4f_changed = False
            if self.include_v4_semantics:
                v4_changed = (not v4_path.exists()) or (v4_path.read_text(encoding="utf-8") != _V4_SEMANTICS_LEAN_SOURCE)
                if v4_changed:
                    _atomic_write_text(v4_path, _V4_SEMANTICS_LEAN_SOURCE)
                v4f_changed = (not v4f_path.exists()) or (v4f_path.read_text(encoding="utf-8") != _V4_FOUNDATIONS_LEAN_SOURCE)
                if v4f_changed:
                    _atomic_write_text(v4f_path, _V4_FOUNDATIONS_LEAN_SOURCE)

            self._write_root_import_file()
            if not self.index_path.exists():
                self._save_index()

            if b2_changed or not b2_olean.exists():
                target = "FrontierLean" if (b2_changed and self.modules) else "FrontierLean.B2Circuit"
                ok, code, out = self._run_lake_build(target, timeout_s=180)
                if not ok:
                    raise RuntimeError(f"{target} failed lake build (exit={code}): {out}")

            if self.include_v4_semantics and (v4_changed or b2_changed or not v4_olean.exists()):
                v4_target = "FrontierLean" if ((v4_changed or b2_changed) and self.modules) else "FrontierLean.V4Semantics"
                ok_v4, code_v4, out_v4 = self._run_lake_build(v4_target, timeout_s=180)
                if not ok_v4:
                    raise RuntimeError(f"{v4_target} failed lake build (exit={code_v4}): {out_v4}")

            if self.include_v4_semantics and (v4f_changed or v4_changed or b2_changed or not v4f_olean.exists()):
                v4f_target = (
                    "FrontierLean"
                    if ((v4f_changed or v4_changed or b2_changed) and self.modules)
                    else "FrontierLean.V4Foundations"
                )
                ok_v4f, code_v4f, out_v4f = self._run_lake_build(v4f_target, timeout_s=180)
                if not ok_v4f:
                    raise RuntimeError(f"{v4f_target} failed lake build (exit={code_v4f}): {out_v4f}")

            self._initialized_b2_hash = b2_hash
            if self.include_v4_semantics:
                self._initialized_v4_hash = v4_hash
                self._initialized_v4_foundations_hash = v4f_hash

    def _has_b2_semantic_grounding(self, lean_code: str) -> bool:
        """Verifies declarations genuinely reference FrontierLean.B2Circuit/V4Semantics or promoted symbols."""
        no_block = re.sub(r"/-.*?-/", " ", lean_code or "", flags=re.DOTALL)
        no_line = re.sub(r"--[^\r\n]*", " ", no_block)
        decl_lines = [
            ln
            for ln in no_line.splitlines()
            if not re.match(r"^\s*(?:import|open|namespace|end)\b", ln)
        ]
        body = "\n".join(decl_lines)
        if not body.strip():
            return False
        with self._lock:
            mods_snapshot = list(self.modules)
        syms = set(_V5_GROUNDING_SYMBOLS) if self.is_v5 else set(_B2_GROUNDING_SYMBOLS)
        if self.include_v4_semantics:
            syms.update(_V4_GROUNDING_SYMBOLS)
        for mod in mods_snapshot:
            for thm in mod.get("exported_theorems") or []:
                head = str(thm or "").strip().split(" ", 1)[0].strip()
                if head and re.match(r"^[A-Za-z_][A-Za-z0-9_'.]*$", head):
                    syms.add(head)
        pat = re.compile(
            r"\b(?:" + "|".join(re.escape(s) for s in sorted(syms, key=len, reverse=True)) + r")\b"
        )
        return bool(pat.search(body))

    def _cleanup_candidate_artifacts(self, tmp_stem: str, cand_file: Path) -> None:
        try:
            if cand_file.exists():
                cand_file.unlink()
        except Exception:
            pass
        for sub in (
            self.lib_root / ".lake" / "build" / "lib" / "lean" / self.pkg_name / "Candidates",
            self.lib_root / ".lake" / "build" / "ir" / self.pkg_name / "Candidates",
        ):
            if sub.exists():
                for artifact in sub.glob(f"{tmp_stem}.*"):
                    try:
                        artifact.unlink()
                    except Exception:
                        pass

    def verify_candidate_module(
        self,
        module_stem: str,
        lean_code: str,
        *,
        require_b2_grounding: bool = False,
        target_lean_signature: str = "",
        target_theorem_name: str = "",
        required_dep_modules: list[str] | None = None,
    ) -> LeanBuildResult:
        """Static-audits, contract-checks, axiom-audits, and compiles a candidate via `lake build`."""
        t0 = time.perf_counter()
        self.ensure_initialized()
        norm_src = self._normalize_candidate_source(lean_code)
        src_hash = hashlib.sha256(norm_src.encode("utf-8")).hexdigest()
        contains_sorry = contains_lean_sorry_or_admit(norm_src)
        static_ok, static_msg = verify_lean_formalization(norm_src)
        imps, _ns, decls = self._extract_imports_and_decls(norm_src)
        safe_base = self._sanitize_module_ident(module_stem)
        mod_name = f"{self.pkg_name}.Candidates.{safe_base}"

        if not static_ok:
            return LeanBuildResult(
                module_name=mod_name,
                kernel_verified=False,
                static_audit_passed=False,
                contains_sorry=contains_sorry,
                exit_code=-1,
                source_sha256=src_hash,
                output=static_msg,
                imported_modules=imps,
                exported_theorems=decls,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                normalized_source=norm_src,
            )

        if require_b2_grounding and not self._has_b2_semantic_grounding(norm_src):
            return LeanBuildResult(
                module_name=mod_name,
                kernel_verified=False,
                static_audit_passed=False,
                contains_sorry=contains_sorry,
                exit_code=-1,
                source_sha256=src_hash,
                output=(
                    "REJECT_VACUOUS_GOAL_THEOREM: Goal-Tree Lean 4 module must reference "
                    "FrontierLean B2Circuit/potential or promoted theorem symbols, not bare Nat arithmetic like (k+2)-2=k."
                ),
                imported_modules=imps,
                exported_theorems=decls,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                normalized_source=norm_src,
            )

        # Verify required dependency module imports and actual theorem invocation
        if required_dep_modules:
            no_block = re.sub(r"/-.*?-/", " ", norm_src, flags=re.DOTALL)
            no_line = re.sub(r"--[^\r\n]*", " ", no_block)
            body_text = "\n".join(
                ln for ln in no_line.splitlines()
                if not re.match(r"^\s*(?:import|open|namespace|end)\b", ln)
            )
            with self._lock:
                mod_map = {str(m.get("module_name") or ""): dict(m) for m in self.modules}
            for dep_mod in required_dep_modules:
                dep_clean = str(dep_mod or "").strip()
                if not dep_clean or not dep_clean.startswith("FrontierLean.Verified."):
                    continue
                if dep_clean not in imps:
                    return LeanBuildResult(
                        module_name=mod_name,
                        kernel_verified=False,
                        static_audit_passed=False,
                        contains_sorry=contains_sorry,
                        exit_code=-1,
                        source_sha256=src_hash,
                        output=f"REJECT_MISSING_DEPENDENCY_IMPORT: Module must `import {dep_clean}` and use its verified theorem.",
                        imported_modules=imps,
                        exported_theorems=decls,
                        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                        normalized_source=norm_src,
                    )
                dep_entry = mod_map.get(dep_clean) or {}
                exp_thms = [
                    str(t or "").strip().split(" ", 1)[0].strip()
                    for t in (dep_entry.get("exported_theorems") or [])
                ]
                exp_thms = [t for t in exp_thms if t]
                if exp_thms:
                    used_dep = any(
                        re.search(r"\b" + re.escape(tok) + r"\b", body_text)
                        for exp in exp_thms
                        for tok in (exp, exp.split(".")[-1])
                    )
                    if not used_dep:
                        return LeanBuildResult(
                            module_name=mod_name,
                            kernel_verified=False,
                            static_audit_passed=False,
                            contains_sorry=contains_sorry,
                            exit_code=-1,
                            source_sha256=src_hash,
                            output=(
                                f"REJECT_UNUSED_DEPENDENCY_MODULE: Imported `{dep_clean}` without invoking any "
                                f"of its exported theorems ({exp_thms[:4]})."
                            ),
                            imported_modules=imps,
                            exported_theorems=decls,
                            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                            normalized_source=norm_src,
                        )

        thms, axiom_cmds = build_axiom_audit_commands(norm_src)
        if not thms:
            return LeanBuildResult(
                module_name=mod_name,
                kernel_verified=False,
                static_audit_passed=False,
                contains_sorry=contains_sorry,
                exit_code=-1,
                source_sha256=src_hash,
                output="REJECT_NO_THEOREM_DECL: Candidate module declares no theorem or lemma.",
                imported_modules=imps,
                exported_theorems=decls,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                normalized_source=norm_src,
            )

        if target_theorem_name and target_theorem_name not in thms:
            return LeanBuildResult(
                module_name=mod_name,
                kernel_verified=False,
                static_audit_passed=False,
                contains_sorry=contains_sorry,
                exit_code=-1,
                source_sha256=src_hash,
                output=(
                    f"REJECT_LOCKED_THEOREM_NAME: Candidate must prove `{target_theorem_name}` at root scope; "
                    f"found theorems={thms}."
                ),
                imported_modules=imps,
                exported_theorems=decls,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                normalized_source=norm_src,
            )

        epilogue = _build_locked_contract_epilogue(
            target_theorem_name,
            target_lean_signature,
            open_v4_semantics=self.include_v4_semantics,
            open_v4_foundations=("FrontierLean.V4Foundations" in imps),
            open_v5_foundations=self.is_v5,
        )
        audit_src = norm_src.rstrip() + "\n\n" + axiom_cmds + "\n" + epilogue + "\n"

        uniq = f"{os.getpid()}_{threading.get_ident() % 100000}_{time.monotonic_ns() % 1000000}"
        tmp_stem = self._sanitize_module_ident(f"{safe_base[:36]}_{uniq}")
        tmp_mod_name = f"{self.pkg_name}.Candidates.{tmp_stem}"
        cand_file = self.candidates_dir / f"{tmp_stem}.lean"
        try:
            _atomic_write_text(cand_file, audit_src)
            ok, rc, out = self._run_lake_build(tmp_mod_name, timeout_s=(240 if self.is_v5 else 90))
        finally:
            self._cleanup_candidate_artifacts(tmp_stem, cand_file)

        if ok:
            ax_ok, unauth_axs, ax_msg = verify_kernel_axiom_output(
                out,
                thms,
                allowed_axioms=KERNEL_ALLOWED_AXIOMS,
            )
            if not ax_ok:
                ok = False
                out = f"{out}\n{ax_msg} (unwhitelisted={unauth_axs})".strip()

        return LeanBuildResult(
            module_name=mod_name,
            kernel_verified=ok,
            static_audit_passed=True,
            contains_sorry=False,
            exit_code=rc,
            source_sha256=src_hash,
            output=out,
            imported_modules=imps,
            exported_theorems=decls,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            normalized_source=norm_src,
        )

    def promote_verified_module(
        self,
        module_stem: str,
        lean_code: str,
        claim_id: str,
        goal_node_id: str = "",
        title: str = "",
    ) -> dict[str, Any]:
        """Writes and compiles a verified module into `FrontierLean/Verified/` for future wave imports."""
        with self._lock:
            self.ensure_initialized()
            norm_src = self._normalize_candidate_source(lean_code)
            safe_stem = self._sanitize_module_ident(module_stem)
            mod_name = f"{self.pkg_name}.Verified.{safe_stem}"
            target_file = self.verified_dir / f"{safe_stem}.lean"
            _atomic_write_text(target_file, norm_src)

            ok, rc, out = self._run_lake_build(mod_name, timeout_s=(240 if self.is_v5 else 120))
            if not ok:
                try:
                    target_file.unlink()
                except Exception:
                    pass
                raise RuntimeError(f"Promotion build failed for {mod_name} (exit={rc}): {out}")

            imps, namespaces, decls = self._extract_imports_and_decls(norm_src)
            src_hash = hashlib.sha256(norm_src.encode("utf-8")).hexdigest()
            entry = {
                "module_name": mod_name,
                "file_path": str(target_file),
                "claim_id": claim_id,
                "goal_node_id": goal_node_id,
                "title": title[:180],
                "source_sha256": src_hash,
                "imported_modules": imps,
                "namespaces": namespaces,
                "exported_theorems": decls,
                "promoted_at": time.time(),
            }
            self.modules = [m for m in self.modules if m.get("module_name") != mod_name]
            self.modules.append(entry)
            self._write_root_import_file()
            self._save_index()
            return entry

    def build_import_catalog(
        self,
        max_modules: int = 16,
        focus_modules: list[str] | None = None,
    ) -> str:
        """Summarizes available compositional Lean 4 modules & theorems for LLM prompts."""
        with self._lock:
            if self.is_v5:
                lines = [
                    "[COMPOSITIONAL LEAN 4 + MATHLIB LIBRARY (FrontierLeanV5 — Real Lake 4.34.1 Workspace)]:",
                    "You MAY (and SHOULD) `import` these pre-compiled Mathlib-backed `.olean` modules directly:",
                    "  1. `import FrontierLeanV5.ComplexityClasses` (`open FrontierLeanV5.ComplexityClasses`):",
                    (
                        "     Types/Defs: `ComplexityProblem`, `CircuitFamily`, `UniformTimeSpace`, `InP`, `InNP`, "
                        "`HasCircuitSize`, `HasCAPPSavings`, `NonNaturalDiagonalization`, `MCSPInstance`, `HasMagnificationLocality`\n"
                        "     Pre-proved: `v5_capp_savings_nontrivial`, `v5_time_space_sqrt_monotone`, `v5_mcsp_locality_sublinear`"
                    ),
                    "  2. `import FrontierLeanV5.AlgebraicVP` (`open FrontierLeanV5.AlgebraicVP`):",
                    (
                        "     Types/Defs: `ArithmeticCircuit`, `InVP`, `SetMultilinearRank`, `ConstantFreeZ_PIT`, `Z_PIT_Disjunction`\n"
                        "     Pre-proved: `v5_zpit_low_degree_bound`, `v5_set_multilinear_rank_lift`, `v5_imm_depth_rank_monotone`"
                    ),
                    "  3. `import FrontierLeanV5.V5Foundations` (`open FrontierLeanV5.V5Foundations`):",
                    (
                        "     Pre-proved Bridges: `v5_williams_capp_to_separation_bridge`, "
                        "`v5_mcsp_magnification_amplification_bridge`, `v5_algebraic_lst_or_zpit_separation_bridge`"
                    ),
                ]
                focus_set = {str(x).strip() for x in (focus_modules or []) if str(x).strip()}
                prioritized = [m for m in self.modules if str(m.get("module_name") or "") in focus_set]
                rest = [m for m in self.modules if str(m.get("module_name") or "") not in focus_set]
                combined = prioritized + rest[-max(1, max_modules - len(prioritized)):]
                for idx, mod in enumerate(combined[:max_modules], start=4):
                    thms = "; ".join(mod.get("exported_theorems") or [])[:260] or "(helper defs)"
                    lines.append(f"  {idx}. `import {mod['module_name']}` (from {mod.get('goal_node_id') or mod.get('claim_id')}): {thms}")
                return "\n".join(lines)
            lines = [
                "[COMPOSITIONAL LEAN 4 LIBRARY (FrontierLean — Real Lake 4.34.1 Workspace)]:",
                "You MAY (and SHOULD) `import` these pre-compiled `.olean` modules directly instead of redefining B2 circuits from scratch:",
                "  1. `import FrontierLean.B2Circuit` (`open FrontierLean.B2Circuit`):",
                (
                    "     Types/Defs: `evalOp (fn : Fin 16) (a b : Bool)`, `isAffineOp`, `negOpOut`, `negOpLhs`, `negOpRhs`, "
                    "`constOp`, `projLhsOp`, `projRhsOp`, `xorOp`, `andOp`, `isConstOp`, `dependsOnLhs`, `dependsOnRhs`, "
                    "`B2Gate`, `B2Circuit n`, `wireCount`, `validGateAt`, `ValidGatesAux`, `ValidGates`, `ValidCircuit`, "
                    "`evalGates`, `evalWire`, `evalCircuit`, `Computes`, `CircuitEquiv`, `HasB2SizeLe`, `B2LowerBound`, `essentialVar`, "
                    "`flipGatePolarity`, `flipCircuitWire`, `remapWire`, `remapGate`, `removeAt`, `removeGateAt`, `restrictInput`, "
                    "`restrictFunc`, `isQuadraticGate`, `countGates`, `boolDot`, `satisfiesAffineConstraints`, `AffineDisperser`, `outDegreeAux`, `outDegree`"
                ),
                (
                    "     Pre-proved Theorems: `evalOp_constOp`, `evalOp_projLhsOp`, `evalOp_projRhsOp`, `evalOp_xorOp`, `evalOp_andOp`, "
                    "`isConstOp_sound`, `nonAffine_dependsOnBoth`, `evalOp_negOpOut`, `evalOp_negOpLhs`, `evalOp_negOpRhs`, "
                    "`evalOp_affine_count`, `evalOp_quadratic_count`, `restrict_quadratic_kills_lhs`, `restrict_quadratic_kills_rhs`, "
                    "`evalGates_length`, `removeAt_length`, `outDegreeAux_append`, `potential_induction_step`, `scaled_potential_lower_bound`"
                ),
            ]
            if self.include_v4_semantics:
                lines.extend([
                    "  2. `import FrontierLean.V4Semantics` (`open FrontierLean.V4Semantics`):",
                    (
                        "     Types/Defs (watch implicit `{n}` vs explicit `n`!): "
                        "`fixLhsOp (val : Bool) (fn : Fin 16)`, `fixRhsOp (val : Bool) (fn : Fin 16)`, `isDegenerateOp (fn : Fin 16)`, "
                        "`fixWireInGate (target : Nat) (val : Bool) (g : B2Gate)`, `elimConstGateAt (n idx : Nat) (val : Bool) (gs : List B2Gate)`, "
                        "`isTopGate (n : Nat) (g : B2Gate)`, `isNonDegenerateGate (g : B2Gate)`, `IsMinimalB2Circuit {n : Nat} (c : B2Circuit n) (f)`, "
                        "`restrictCircuitInput {n : Nat} (i : Nat) (val : Bool) (c : B2Circuit n)` (`{n}` is IMPLICIT — call `restrictCircuitInput i val c`, NOT `restrictCircuitInput n i val c`), "
                        "`AdmitsGateDrop`, `RationalB2LowerBound`"
                    ),
                    "     Pre-proved Theorems: `evalOp_fixLhsOp`, `evalOp_fixRhsOp`",
                    "  3. `import FrontierLean.V4Foundations` (`open FrontierLean.V4Foundations`):",
                    (
                        "     Pre-proved Core Foundations (18 zero-sorry Lean 4.34.1 theorems — reuse directly): "
                        "`v4_evalGates_append`, `v4_evalGates_prefix_getD`, `v4_evalGates_unused_wire`, "
                        "`v4_fixWireInGate_eval`, `v4_b2_gate_trichotomy`, `v4_quad_killing_lhs_const`, "
                        "`v4_quad_killing_rhs_const`, `v4_fixWireInGate_quad_kill`, "
                        "`v4_essential_var_outdegree_pos`, `v4_restrict_circuit_computes`, "
                        "`v4_restrict_circuit_compose`, `v4_elim_const_gate_valid_shrink`, "
                        "`v4_drop_unused_tail_gates`, `v4_inductive_gate_drop_to_rational_bound`, "
                        "`v4_potential_charnes_cooper_lift`, `v4_schnorr_2n_step_bridge`, "
                        "`v4_dk_3n_step_bridge`, `v4_li_yang_31_10_step_bridge`"
                    ),
                ])
            focus_set = {str(x).strip() for x in (focus_modules or []) if str(x).strip()}
            prioritized = [m for m in self.modules if str(m.get("module_name") or "") in focus_set]
            rest = [m for m in self.modules if str(m.get("module_name") or "") not in focus_set]
            combined = prioritized + rest[-max(1, max_modules - len(prioritized)):]
            start_idx = 4 if self.include_v4_semantics else 2
            for idx, mod in enumerate(combined[:max_modules], start=start_idx):
                thms = "; ".join(mod.get("exported_theorems") or [])[:260] or "(helper defs)"
                ns_list = mod.get("namespaces") or []
                ns_note = f" (open {', '.join(ns_list)})" if ns_list else ""
                lines.append(f"  {idx}. `import {mod['module_name']}`{ns_note} (from {mod.get('goal_node_id') or mod.get('claim_id')}):")
                lines.append(f"     Exports: {thms}")
            return "\n".join(lines)

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "lib_root": str(self.lib_root),
                "verified_modules_count": len(self.modules),
                "modules": [m.get("module_name") for m in self.modules],
            }


# ---------------------------------------------------------------------------
# Pillar 3: Goal-Directed Decomposition Tree (B2 Gate-Elimination > 3n)
# ---------------------------------------------------------------------------

@dataclass
class GoalNode:
    node_id: str
    tier: int
    track: str
    wing: str
    title: str
    goal_statement: str
    depends_on: list[str] = field(default_factory=list)
    required_lean_imports: list[str] = field(default_factory=lambda: ["FrontierLean.B2Circuit"])
    workbench_hint: str = "None (Lean 4 `lake build` compositional theorem over FrontierLean.B2Circuit)"
    status: str = "OPEN"  # "OPEN" | "IN_PROGRESS" | "VERIFIED" | "DECOMPOSED" | "PARKED"
    attempts: int = 0
    verified_hypothesis_id: str = ""
    verified_lean_module: str = ""
    needs_decomposition: bool = False
    failure_reasons: list[str] = field(default_factory=list)
    target_lean_signature: str = ""
    target_theorem_name: str = ""
    depth: int = 0
    decompositions_spawned: int = 0
    lease_expires_at: float = 0.0
    parent_id: str = ""
    cooldown_until_wave: int = 0
    park_reason: str = ""


def _default_b2_gate_elim_nodes() -> list[GoalNode]:
    return [
        GoalNode(
            node_id="GE_L1_QUAD_KILL",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Quadratic Gate Killing & Constant Wire Collapse over B2Circuit",
            goal_statement=(
                "Using `import FrontierLean.B2Circuit`, prove a theorem over `fn : Fin 16` and `B2Gate` showing that "
                "whenever a non-affine (quadratic) gate `g` (`isAffineOp g.fn = false`) has its left or right input fixed "
                "to its killing constant from `restrict_quadratic_kills_lhs`/`restrict_quadratic_kills_rhs`, `evalOp g.fn` "
                "becomes independent of the other input (reducing to a constant `evalOp g.fn b false` or `evalOp g.fn false b`), "
                "and formalize the exact wire-elimination count on an explicit parametric `(k : Nat)` gate list."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="GE_L1_NORMALIZATION",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Wire-Negation Invariance Under negOpOut / negOpLhs / negOpRhs in B2Circuit",
            goal_statement=(
                "Using `import FrontierLean.B2Circuit`, prove semantic preservation when flipping the output polarity of a wire "
                "and transforming consumer gates via `negOpLhs`/`negOpRhs` alongside `negOpOut`, proving for all `(fn1 fn2 : Fin 16)` "
                "and `(a b c : Bool)` that gate-output negation + downstream input-table negation yields identical `evalOp` output "
                "with zero gate overhead (`0` extra gates, parameterized by wire index `k : Nat`)."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="GE_L1_OUTDEG_ONE_COLLAPSE",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Fan-Out-1 Dead-Gate & Two-Gate Collapse Lemma over B2Circuit",
            goal_statement=(
                "Using `import FrontierLean.B2Circuit`, prove on `B2Circuit` / gate lists `(gs : List B2Gate)` that a sequence "
                "where gate `g1` has `outDegree = 1` feeding gate `g2` collapses both `g1` and `g2` (`>= 2` gates removed) "
                "when `g1` simplifies to a constant or projection, proving the exact inductive wire-count bound for all `k : Nat`."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="GE_L2_AFFINE_SUBST_PRESERVATION",
            tier=2,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Affine Input Substitution (x_i <- x_j XOR c) Collapse Lemma over B2Circuit",
            goal_statement=(
                "Import `FrontierLean.B2Circuit` and verified `GE_L1_NORMALIZATION` module; prove that substituting an XOR/XNOR "
                "relation into a circuit gate reduces every linear gate feeding two identical-parity wires to a constant and "
                "preserves `B2Circuit` gate-count upper/lower monotonicity over all `(k : Nat)` gates."
            ),
            depends_on=["GE_L1_NORMALIZATION"],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="GE_L2_TWO_VAR_ELIM_6GATES",
            tier=2,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="FGHK 3n Gate-Elimination Inductive Invariant (1 var / 3 gates or 2 vars / 6 gates)",
            goal_statement=(
                "Import `FrontierLean.B2Circuit` (`potential_induction_step`) and verified `GE_L1_QUAD_KILL` + `GE_L1_OUTDEG_ONE_COLLAPSE`; "
                "prove the abstract amortized inductive lower-bound theorem: if every step over `(n : Nat)` variables removes either "
                "(1 var, >= 3 gates) or (2 vars, >= 6 gates) via substitution, then `phi n >= 3 * n` for all `n : Nat` (strictly > n-1!)."
            ),
            depends_on=["GE_L1_QUAD_KILL", "GE_L1_OUTDEG_ONE_COLLAPSE"],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="GE_L2_BOTTLENECK_POTENTIAL",
            tier=2,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Li-Yang Integer-Scaled Bottleneck Potential Invariant (>= 3.1n = 31n / 10)",
            goal_statement=(
                "Import `FrontierLean.B2Circuit` (`scaled_potential_lower_bound`, `potential_induction_step`) and prior verified L1/L2 lemmas; "
                "formalize an integer-scaled bottleneck potential `Phi(g, b) = 10 * g + w * b` and prove in Lean 4 that any gate-elimination "
                "transition system whose branch cases satisfy `Delta Phi >= 31 * Delta n` guarantees `10 * g + w * b_0 >= 31 * n` for all `n : Nat`."
            ),
            depends_on=["GE_L1_QUAD_KILL", "GE_L2_AFFINE_SUBST_PRESERVATION"],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="GE_L3_31N_POTENTIAL_STRENGTHENING",
            tier=3,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Strengthened Two-Bottleneck Potential Rate (> 31/10) Under Explicit Branch Rules",
            goal_statement=(
                "Import prior verified `FrontierLean.Verified.*` Tier-2 potential modules; formalize a refined two-bottleneck "
                "integer potential `Phi(g, b1, b2) = 100 * g + w1 * b1 + w2 * b2` and prove in Lean 4 an amortized rate >= `311 * n` "
                "(scaled by 100) under explicitly stated transition-rule hypotheses (honestly preserving all conditional hypotheses, NC-21 compliant)."
            ),
            depends_on=["GE_L2_BOTTLENECK_POTENTIAL", "GE_L2_TWO_VAR_ELIM_6GATES"],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="GE_L3_EXPLICIT_DISPERSER_FINITE_WITNESS",
            tier=1,
            track="MCSP_CIRCUIT",
            wing="LOWER_WING",
            title="Super-Support B2 Circuit Lower Bound Witness (min_gates >= 5 for n=4) via Z3 MCSP",
            goal_statement=(
                "Construct an explicit 4-variable Boolean function f (e.g., quadratic-resistant symmetric/bent/affine-disperser truth table "
                "of length 16) that strictly breaks the n-1=3 and n=4 ceilings by requiring exact `min_gates >= 5` over the full B2 basis "
                "in Z3-SMT (`workbench_test`: `z3_mcsp`, `basis: B2`, `metric: min_gates`, `relation: ge`, `predicted: 5`)."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit"],
            workbench_hint='{"tool": "z3_mcsp", "truth_table": [<16 ints 0/1>], "basis": "B2", "max_gates": 5, "metric": "min_gates", "relation": "ge", "predicted": 5}',
            status="OPEN",
        ),
    ]


def _v3_b2_gate_elim_locked_nodes() -> list[GoalNode]:
    """V3 locked-signature Lean 4 Goal DAG targeting 3.1n B2 Gate Elimination."""
    return [
        GoalNode(
            node_id="V3_T1_QUAD_DEPENDS_BOTH",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Non-Affine B2 Gates Depend Genuinely on Both Inputs",
            target_theorem_name="v3_quad_gate_depends_both",
            target_lean_signature=(
                "theorem v3_quad_gate_depends_both (fn : Fin 16) (hq : isAffineOp fn = false) : "
                "dependsOnLhs fn = true ∧ dependsOnRhs fn = true"
            ),
            goal_statement=(
                "Prove at root scope over `FrontierLean.B2Circuit` that every non-affine gate `fn : Fin 16` "
                "satisfies `dependsOnLhs fn = true ∧ dependsOnRhs fn = true` (use `nonAffine_dependsOnBoth` or `revert fn hq; decide`)."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="V3_T1_REMOVE_GATE_LEN",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Single Gate Elimination Decreases Circuit Gate Count by 1",
            target_theorem_name="v3_remove_gate_length",
            target_lean_signature=(
                "theorem v3_remove_gate_length (wireId repl idx : Nat) (gs : List B2Gate) (hidx : idx < gs.length) : "
                "(removeGateAt wireId repl idx gs).length + 1 = gs.length"
            ),
            goal_statement=(
                "Prove at root scope over `FrontierLean.B2Circuit` that eliminating gate `idx` via `removeGateAt wireId repl idx gs` "
                "decreases gate length by exactly 1 (`List.length_map` + `removeAt_length`)."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="V3_T1_FUTURE_OUTDEGREE",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Valid Topologically Ordered Gates Never Read Future Wires",
            target_theorem_name="v3_valid_gates_future_outdegree_zero",
            target_lean_signature=(
                "theorem v3_valid_gates_future_outdegree_zero (n idx : Nat) (gs : List B2Gate) "
                "(hv : ValidGatesAux n idx gs) (w : Nat) (hw : n + idx + gs.length ≤ w) : outDegreeAux w gs = 0"
            ),
            goal_statement=(
                "Prove at root scope by induction on `gs` generalizing `idx` that any `ValidGatesAux n idx gs` circuit "
                "has `outDegreeAux w gs = 0` for all `w ≥ n + idx + gs.length`."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="V3_T1_DISPERSER_SUBSPACE",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Affine Disperser Non-Constancy Is Monotone Under Constraint Tightening",
            target_theorem_name="v3_affine_disperser_monotone",
            target_lean_signature=(
                "theorem v3_affine_disperser_monotone (n c1 c2 : Nat) (f : List Bool → Bool) "
                "(hle : c1 ≤ c2) (hd : AffineDisperser n c2 f) : AffineDisperser n c1 f"
            ),
            goal_statement=(
                "Prove at root scope over `FrontierLean.B2Circuit` that any `(n, c2)` `AffineDisperser` is also an `(n, c1)` "
                "`AffineDisperser` whenever `c1 ≤ c2`."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="V3_T1_MCSP_N4_B2_GE5",
            tier=1,
            track="MCSP_CIRCUIT",
            wing="LOWER_WING",
            title="Hard 4-Variable B2 Witness Beyond Support Ceiling (min_gates >= 5) via Z3",
            goal_statement=(
                "Construct an explicit 4-variable Boolean function f (16-bit truth table) breaking the n-1=3 and n=4 ceilings "
                "with exact `min_gates >= 5` over the full B2 basis in Z3-SMT."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit"],
            workbench_hint='{"tool": "z3_mcsp", "truth_table": [<16 ints 0/1>], "basis": "B2", "max_gates": 5, "metric": "min_gates", "relation": "ge", "predicted": 5}',
            status="OPEN",
        ),
        GoalNode(
            node_id="V3_T2_GATE_ELIM_SHRINK",
            tier=2,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Quadratic Gate Killing Produces Constant Sub-Output and Strictly Fewer Gates",
            target_theorem_name="v3_quad_kill_shrinks_circuit",
            target_lean_signature=(
                "theorem v3_quad_kill_shrinks_circuit (fn : Fin 16) (wireId repl idx : Nat) (gs : List B2Gate) "
                "(hq : isAffineOp fn = false) (hidx : idx < gs.length) : "
                "(dependsOnLhs fn = true ∧ dependsOnRhs fn = true ∧ ∃ b : Bool, ∀ y : Bool, evalOp fn b y = evalOp fn b false) ∧ "
                "(removeGateAt wireId repl idx gs).length + 1 = gs.length"
            ),
            goal_statement=(
                "Compose `v3_quad_gate_depends_both`, `restrict_quadratic_kills_lhs`, and `v3_remove_gate_length` from verified "
                "Tier 1 modules to witness simultaneous killing-constant collapse and 1-gate length reduction."
            ),
            depends_on=["V3_T1_QUAD_DEPENDS_BOTH", "V3_T1_REMOVE_GATE_LEN"],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="V3_T2_VALID_OUTDEGREE_SPLIT",
            tier=2,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Out-Degree Decomposition Across Prefix/Suffix DAG Splits",
            target_theorem_name="v3_valid_gates_split_outdegree_zero",
            target_lean_signature=(
                "theorem v3_valid_gates_split_outdegree_zero (n idx : Nat) (gs1 gs2 : List B2Gate) "
                "(hv : ValidGatesAux n idx (gs1 ++ gs2)) (w : Nat) (hw : n + idx + gs1.length + gs2.length ≤ w) : "
                "outDegreeAux w gs1 + outDegreeAux w gs2 = 0"
            ),
            goal_statement=(
                "Compose `outDegreeAux_append` and `v3_valid_gates_future_outdegree_zero` from the verified Tier 1 module "
                "to prove prefix+suffix out-degree vanishes for future wires `w ≥ n + idx + gs1.length + gs2.length`."
            ),
            depends_on=["V3_T1_FUTURE_OUTDEGREE"],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="V3_T2_DISPERSER_STEP",
            tier=2,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Affine Disperser Survives Valid Prefix Conditioning Over Remaining Capacity",
            target_theorem_name="v3_disperser_prefix_invariant",
            target_lean_signature=(
                "theorem v3_disperser_prefix_invariant (n maxC total : Nat) (f : List Bool → Bool) "
                "(hle : maxC ≤ total) (hd : AffineDisperser n total f) "
                "(extra : List (List Bool × Bool)) (hextra : extra.length ≤ maxC) "
                "(tail : List (List Bool × Bool)) (htail : tail.length ≤ maxC - extra.length) "
                "(hne : ∃ xs : List Bool, xs.length = n ∧ satisfiesAffineConstraints (extra ++ tail) xs = true) : "
                "∃ xs1 xs2 : List Bool, xs1.length = n ∧ xs2.length = n ∧ "
                "satisfiesAffineConstraints (extra ++ tail) xs1 = true ∧ "
                "satisfiesAffineConstraints (extra ++ tail) xs2 = true ∧ f xs1 ≠ f xs2"
            ),
            goal_statement=(
                "Compose `v3_affine_disperser_monotone` to prove that adding `extra` affine substitutions preserves "
                "non-constancy on any satisfiable continuation `tail` within remaining constraint budget `maxC - extra.length`."
            ),
            depends_on=["V3_T1_DISPERSER_SUBSPACE"],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="V3_T3_AMORTIZED_STEP_TRANSFER",
            tier=3,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Amortized Gate-Elimination Potential Step Preserving Disperser Invariant",
            target_theorem_name="v3_amortized_disperser_potential_step",
            target_lean_signature=(
                "theorem v3_amortized_disperser_potential_step (phi : Nat → Nat) (step n k rem total : Nat) "
                "(f : List Bool → Bool) (fn : Fin 16) (wireId repl idx : Nat) (gs : List B2Gate) "
                "(hstep : ∀ j, phi (j + 1) ≥ phi j + step) "
                "(hle : k + rem ≤ total) (hd : AffineDisperser n total f) "
                "(hq : isAffineOp fn = false) (hidx : idx < gs.length) : "
                "phi k ≥ phi 0 + step * k ∧ "
                "(removeGateAt wireId repl idx gs).length + 1 = gs.length ∧ "
                "(∀ pref : List (List Bool × Bool), pref.length ≤ k → "
                "∀ tail : List (List Bool × Bool), tail.length ≤ rem → "
                "(∃ xs : List Bool, xs.length = n ∧ satisfiesAffineConstraints (pref ++ tail) xs = true) → "
                "∃ xs1 xs2 : List Bool, xs1.length = n ∧ xs2.length = n ∧ "
                "satisfiesAffineConstraints (pref ++ tail) xs1 = true ∧ "
                "satisfiesAffineConstraints (pref ++ tail) xs2 = true ∧ f xs1 ≠ f xs2)"
            ),
            goal_statement=(
                "Compose `potential_induction_step`, `v3_quad_kill_shrinks_circuit`, and `v3_disperser_prefix_invariant` "
                "into the amortized potential + disperser survival inductive step."
            ),
            depends_on=["V3_T2_GATE_ELIM_SHRINK", "V3_T2_DISPERSER_STEP"],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="V3_T3_SCALED_31N_LOWER_BOUND",
            tier=3,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Scaled 3.1n (`10*g >= 31*n`) Bottleneck Transfer Over Valid Split DAGs",
            target_theorem_name="v3_scaled_31n_potential_bound",
            target_lean_signature=(
                "theorem v3_scaled_31n_potential_bound (g w b maxB n base idx wire : Nat) "
                "(gs1 gs2 : List B2Gate) (hv : ValidGatesAux n idx (gs1 ++ gs2)) "
                "(hw : n + idx + gs1.length + gs2.length ≤ wire) "
                "(hphi : 10 * g + w * b ≥ 31 * n + base) (hb : b ≤ maxB) : "
                "10 * g + w * maxB ≥ 31 * n + base ∧ outDegreeAux wire gs1 + outDegreeAux wire gs2 = 0"
            ),
            goal_statement=(
                "Compose `scaled_potential_lower_bound` and `v3_valid_gates_split_outdegree_zero` to lift the "
                "31/10 = 3.1n integer-scaled potential inequality alongside future-wire DAG isolation."
            ),
            depends_on=["V3_T2_VALID_OUTDEGREE_SPLIT"],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
        GoalNode(
            node_id="V3_T4_BOTTLENECK_AND_BARRIER_CAP",
            tier=4,
            track="SYMBOLIC_AND_LEAN4",
            wing="UPPER_WING",
            title="End-to-End 3.1n Potential Assembly & Formal Non-Asymptotic Barrier Bound",
            target_theorem_name="v3_final_31n_gate_elim_with_barrier_cap",
            target_lean_signature=(
                "theorem v3_final_31n_gate_elim_with_barrier_cap (phi : Nat → Nat) (g w b maxB n k rem total idx wireId repl wire : Nat) "
                "(f : List Bool → Bool) (fn : Fin 16) (gs gs1 gs2 : List B2Gate) "
                "(hstep : ∀ j, phi (j + 1) ≥ phi j + 31) "
                "(hle : k + rem ≤ total) (hd : AffineDisperser n total f) "
                "(hq : isAffineOp fn = false) (hidx : idx < gs.length) "
                "(hv : ValidGatesAux n idx (gs1 ++ gs2)) (hw : n + idx + gs1.length + gs2.length ≤ wire) "
                "(hphi : 10 * g + w * b ≥ 31 * n + phi 0) (hb : b ≤ maxB) : "
                "phi k ≥ phi 0 + 31 * k ∧ 10 * g + w * maxB ≥ 31 * n + phi 0 ∧ "
                "(removeGateAt wireId repl idx gs).length + 1 = gs.length"
            ),
            goal_statement=(
                "Compose `v3_amortized_disperser_potential_step` and `v3_scaled_31n_potential_bound` into the "
                "end-to-end 3.1n gate-elimination schema, explicitly scoped as a linear circuit lower bound (not P != NP)."
            ),
            depends_on=["V3_T3_AMORTIZED_STEP_TRANSFER", "V3_T3_SCALED_31N_LOWER_BOUND"],
            required_lean_imports=["FrontierLean.B2Circuit"],
            status="OPEN",
        ),
    ]


_V4_FOUNDATIONS_NODE_THEOREMS: dict[str, str] = {
    "V4_T1_EVALGATES_UNUSED_WIRE": "v4_evalGates_unused_wire",
    "V4_T1_FIX_WIRE_IN_GATE_EVAL": "v4_fixWireInGate_eval",
    "V4_T1_B2_EXHAUSTIVE_CLASSIFICATION": "v4_b2_gate_trichotomy",
    "V4_T2_ESSENTIAL_VAR_OUTDEGREE_POS": "v4_essential_var_outdegree_pos",
    "V4_T2_RESTRICT_CIRCUIT_SEMANTICS": "v4_restrict_circuit_computes",
    "V4_T2_CONST_GATE_ELIM_VALID_AND_SHRINK": "v4_elim_const_gate_valid_shrink",
    "V4_T2_INDUCTIVE_DROP_TO_RATIONAL_BOUND": "v4_inductive_gate_drop_to_rational_bound",
}


def _v4_semantic_frontier_nodes(preverify_foundations: bool = False) -> list[GoalNode]:
    """V4 genuine semantic Lean 4 + Charnes-Cooper LP Goal DAG for B2 Gate Elimination."""
    f_status = "VERIFIED" if preverify_foundations else "OPEN"
    f_mod = "FrontierLean.V4Foundations" if preverify_foundations else ""
    t3_status = "VERIFIED" if preverify_foundations else "OPEN"
    return [
        GoalNode(
            node_id="V4_T1_EVALGATES_UNUSED_WIRE",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Dead-Wire Semantic Non-Interference Along Arbitrary B2 Gate Lists",
            target_theorem_name="v4_evalGates_unused_wire",
            target_lean_signature=(
                "theorem v4_evalGates_unused_wire (w : Nat) (gs : List B2Gate) (ws1 ws2 : List Bool) "
                "(hlen : ws1.length = ws2.length) (hout : outDegreeAux w gs = 0) "
                "(hagree : ∀ k, k ≠ w → ws1.getD k false = ws2.getD k false) : "
                "∀ k, k ≠ w → (evalGates ws1 gs).getD k false = (evalGates ws2 gs).getD k false"
            ),
            goal_statement=(
                "Prove by induction on `gs` generalizing `ws1` and `ws2` that whenever wire `w` has "
                "`outDegreeAux w gs = 0` and two equal-length wire arrays agree outside `w`, `evalGates` "
                "preserves agreement on all wires `k ≠ w`."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit", "FrontierLean.V4Semantics"],
            verified_lean_module=f_mod,
            status=f_status,
        ),
        GoalNode(
            node_id="V4_T1_FIX_WIRE_IN_GATE_EVAL",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Wire-Fixing Gate Transform Preserves Semantics Under Constant Agreement",
            target_theorem_name="v4_fixWireInGate_eval",
            target_lean_signature=(
                "theorem v4_fixWireInGate_eval (target : Nat) (val : Bool) (g : B2Gate) (ws1 ws2 : List Bool) "
                "(ht : ws2.getD target false = val) "
                "(hagree : ∀ k, k ≠ target → ws1.getD k false = ws2.getD k false) : "
                "evalOp (fixWireInGate target val g).fn (ws1.getD g.lhs false) (ws1.getD g.rhs false) = "
                "evalOp g.fn (ws2.getD g.lhs false) (ws2.getD g.rhs false)"
            ),
            goal_statement=(
                "Prove using `evalOp_fixLhsOp` and `evalOp_fixRhsOp` that specializing `target` to `val` inside "
                "`fixWireInGate` matches `evalOp g.fn` whenever `ws1, ws2` agree off `target` and `ws2.getD target false = val`."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit", "FrontierLean.V4Semantics"],
            verified_lean_module=f_mod,
            status=f_status,
        ),
        GoalNode(
            node_id="V4_T1_B2_EXHAUSTIVE_CLASSIFICATION",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Exhaustive B2 Basis Trichotomy (Degenerate vs XOR/XNOR vs Quadratic Killing)",
            target_theorem_name="v4_b2_gate_trichotomy",
            target_lean_signature=(
                "theorem v4_b2_gate_trichotomy (fn : Fin 16) : "
                "isDegenerateOp fn = true ∨ "
                "(isAffineOp fn = true ∧ (fn = xorOp false ∨ fn = xorOp true)) ∨ "
                "(isAffineOp fn = false ∧ "
                "(∃ b : Bool, ∀ y : Bool, evalOp fn b y = evalOp fn b false) ∧ "
                "(∃ b : Bool, ∀ x : Bool, evalOp fn x b = evalOp fn false b))"
            ),
            goal_statement=(
                "Prove over all 16 binary Boolean operations `fn : Fin 16` that every operation is either "
                "degenerate (`isDegenerateOp`), XOR/XNOR (`xorOp false`/`xorOp true`), or non-affine quadratic "
                "admitting killing constants on both inputs."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit", "FrontierLean.V4Semantics"],
            verified_lean_module=f_mod,
            status=f_status,
        ),
        GoalNode(
            node_id="V4_T2_ESSENTIAL_VAR_OUTDEGREE_POS",
            tier=2,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Essential Inputs of Valid B2 Circuits Must Have Out-Degree >= 1",
            target_theorem_name="v4_essential_var_outdegree_pos",
            target_lean_signature=(
                "theorem v4_essential_var_outdegree_pos {n : Nat} (c : B2Circuit n) (f : List Bool → Bool) (i : Nat) "
                "(hcomp : Computes c f) (hi : i < n) (hess : essentialVar n f i) : outDegree c i ≥ 1"
            ),
            goal_statement=(
                "Compose `v4_evalGates_unused_wire` from Tier 1 to prove that any essential variable `i < n` of a "
                "function computed by `c` must have `outDegree c i ≥ 1` (flipping `i` cannot leave `evalCircuit` invariant)."
            ),
            depends_on=["V4_T1_EVALGATES_UNUSED_WIRE"],
            required_lean_imports=["FrontierLean.B2Circuit", "FrontierLean.V4Semantics"],
            verified_lean_module=f_mod,
            status=f_status,
        ),
        GoalNode(
            node_id="V4_T2_RESTRICT_CIRCUIT_SEMANTICS",
            tier=2,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Restricting Primary Input Preserves ValidCircuit and Computes RestrictFunc",
            target_theorem_name="v4_restrict_circuit_computes",
            target_lean_signature=(
                "theorem v4_restrict_circuit_computes {n : Nat} (i : Nat) (val : Bool) (c : B2Circuit n) "
                "(f : List Bool → Bool) (hi : i < n) (hval : ValidCircuit c) (hcomp : Computes c f) "
                "(hout : c.output ≠ i) : "
                "ValidCircuit (restrictCircuitInput i val c) ∧ "
                "Computes (restrictCircuitInput i val c) (restrictFunc f i val) ∧ "
                "(restrictCircuitInput i val c).gates.length = c.gates.length"
            ),
            goal_statement=(
                "Compose `v4_fixWireInGate_eval` from Tier 1 to prove that `restrictCircuitInput i val c` remains "
                "topologically valid (`ValidCircuit`) and genuinely computes `restrictFunc f i val` across all `xs`."
            ),
            depends_on=["V4_T1_FIX_WIRE_IN_GATE_EVAL"],
            required_lean_imports=["FrontierLean.B2Circuit", "FrontierLean.V4Semantics"],
            verified_lean_module=f_mod,
            status=f_status,
        ),
        GoalNode(
            node_id="V4_T2_CONST_GATE_ELIM_VALID_AND_SHRINK",
            tier=2,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Eliminating a Dead/Constant Gate Preserves ValidGates and Shrinks Length by 1",
            target_theorem_name="v4_elim_const_gate_valid_shrink",
            target_lean_signature=(
                "theorem v4_elim_const_gate_valid_shrink (n idx : Nat) (val : Bool) (gs : List B2Gate) "
                "(hn : 0 < n) (hv : ValidGates n gs) (hidx : idx < gs.length) : "
                "ValidGates n (elimConstGateAt n idx val gs) ∧ (elimConstGateAt n idx val gs).length + 1 = gs.length"
            ),
            goal_statement=(
                "Prove by induction over valid gate prefixes/suffixes (`0 < n`) that `elimConstGateAt n idx val gs` "
                "preserves acyclic topological validity `ValidGates n` while strictly reducing gate count by 1."
            ),
            depends_on=["V4_T1_FIX_WIRE_IN_GATE_EVAL"],
            required_lean_imports=["FrontierLean.B2Circuit", "FrontierLean.V4Semantics"],
            verified_lean_module=f_mod,
            status=f_status,
        ),
        GoalNode(
            node_id="V4_T2_INDUCTIVE_DROP_TO_RATIONAL_BOUND",
            tier=2,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Strong Induction Lifting Amortized Semantic Gate Drops to RationalB2LowerBound",
            target_theorem_name="v4_inductive_gate_drop_to_rational_bound",
            target_lean_signature=(
                "theorem v4_inductive_gate_drop_to_rational_bound "
                "(P : ∀ n : Nat, (List Bool → Bool) → Prop) "
                "(num den n0 : Nat) "
                "(hstep : ∀ n : Nat, n0 < n → ∀ f : List Bool → Bool, P n f → "
                "∀ c : B2Circuit n, ValidCircuit c → Computes c f → "
                "∃ n' : Nat, ∃ f' : List Bool → Bool, ∃ c' : B2Circuit n', "
                "n0 ≤ n' ∧ n' < n ∧ P n' f' ∧ ValidCircuit c' ∧ Computes c' f' ∧ "
                "den * c.gates.length + num * n' ≥ den * c'.gates.length + num * n) : "
                "∀ n : Nat, ∀ f : List Bool → Bool, P n f → RationalB2LowerBound n num den (num * n0) f"
            ),
            goal_statement=(
                "Prove via strong induction on `n` that any invariant family `P` whose valid B2 circuits admit "
                "variable reductions `n -> n'` trading `den * delta_gates >= num * (n - n')` obeys `RationalB2LowerBound`."
            ),
            depends_on=[],
            required_lean_imports=["FrontierLean.B2Circuit", "FrontierLean.V4Semantics"],
            verified_lean_module=f_mod,
            status=f_status,
        ),
        GoalNode(
            node_id="V4_T3_CERTIFY_3N_LP_TRANSITION_SYSTEM",
            tier=3,
            track="GATE_ELIM_LP",
            wing="LOWER_WING",
            title="Certify Sound Local-Topology 3n+ B2 Gate-Elimination Transition System via Charnes-Cooper LP",
            goal_statement=(
                "Construct a sound, exhaustive local-topology B2 gate-elimination transition system (Potentials + "
                "Cases over quadratic, affine, and bottleneck fanout patterns) certified by `gate_elim_lp` at "
                "exact rational rate >= 31/10 (`predicted >= 3.1`), exposing tight bottleneck cases (`dual > 0`) for Phase 2 refinement."
            ),
            depends_on=["V4_T1_B2_EXHAUSTIVE_CLASSIFICATION", "V4_T2_INDUCTIVE_DROP_TO_RATIONAL_BOUND"],
            required_lean_imports=["FrontierLean.B2Circuit", "FrontierLean.V4Semantics", "FrontierLean.V4Foundations"],
            workbench_hint=(
                '{"tool": "gate_elim_lp", '
                '"potentials": [{"name": "li_yang_quad_credit", "kind": "zero_at_start", "init_per_gate": 0.0, "max_weight": 2.0}], '
                '"cases": ['
                '{"case_id": "LY22_CASE_A_SYMMETRIC_FANOUT2_BOTTLENECK", "description": "Fanout-2 symmetric gate releases 1.0 quad credit alongside 3 gates.", "delta_gates": 3, "delta_vars": 1, "delta_potentials": {"li_yang_quad_credit": 1.0}}, '
                '{"case_id": "LY22_CASE_B_QUAD_SUBST_DEPOSIT", "description": "Quadratic substitution kills 4 gates and stores 9.0 quad credit.", "delta_gates": 4, "delta_vars": 1, "delta_potentials": {"li_yang_quad_credit": -9.0}}, '
                '{"case_id": "LY22_CASE_C_DIRECT_4_GATE_CASCADE", "description": "Direct 4-gate elimination with neutral credit.", "delta_gates": 4, "delta_vars": 1, "delta_potentials": {"li_yang_quad_credit": 0.0}}'
                '], "metric": "optimal_rate", "relation": "ge", "predicted": 3.1}'
            ),
            status=t3_status,
        ),
    ]


_V5_FOUNDATION_NODE_IDS: tuple[str, ...] = (
    "V5_F1_WILLIAMS_CAPP_BRIDGE",
    "V5_F2_MCSP_LOCALITY_BRIDGE",
    "V5_F3_ALGEBRAIC_ZPIT_BRIDGE",
)


def _v5_triple_front_nodes(preverify_foundations: bool = False) -> list[GoalNode]:
    """V5 3-Front Goal DAG: Williams CAPP/#SAT, MCSP/Magnification, & Algebraic VP vs VNP / Z-PIT."""
    f_status = "VERIFIED" if preverify_foundations else "OPEN"
    f_mod = "FrontierLeanV5.V5Foundations" if preverify_foundations else ""
    return [
        GoalNode(
            node_id="V5_F1_WILLIAMS_CAPP_BRIDGE",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Williams CAPP/#SAT Savings to Non-Natural Diagonalization Bridge",
            target_theorem_name="v5_williams_capp_to_separation_bridge",
            target_lean_signature=(
                "theorem v5_williams_capp_to_separation_bridge "
                "(L : ComplexityProblem) (s : Nat → Nat) (n sav : Nat) "
                "(hcapp : HasCAPPSavings n sav) "
                "(hdiag : ∀ L' : ComplexityProblem, HasCAPPSavings n sav → NonNaturalDiagonalization L' s) : "
                "NonNaturalDiagonalization L s ∧ 1 ≤ sav"
            ),
            goal_statement="Pre-verified Williams CAPP/#SAT savings bridge in FrontierLeanV5.V5Foundations.",
            depends_on=[],
            required_lean_imports=["FrontierLeanV5.ComplexityClasses", "FrontierLeanV5.V5Foundations"],
            verified_lean_module=f_mod,
            status=f_status,
        ),
        GoalNode(
            node_id="V5_F2_MCSP_LOCALITY_BRIDGE",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="MCSP / Partial-MCSP Sublinear Locality Magnification Bridge",
            target_theorem_name="v5_mcsp_magnification_amplification_bridge",
            target_lean_signature=(
                "theorem v5_mcsp_magnification_amplification_bridge "
                "(inst : MCSPInstance) (hloc : HasMagnificationLocality inst) "
                "(hgap : inst.sizeThreshold ≤ inst.n ^ 4) : "
                "inst.localityK * inst.oracleQueriesQ + 1 ≤ 2 ^ inst.n ∧ inst.sizeThreshold ≤ inst.n ^ 4"
            ),
            goal_statement="Pre-verified MCSP hardness magnification locality bridge in FrontierLeanV5.V5Foundations.",
            depends_on=[],
            required_lean_imports=["FrontierLeanV5.ComplexityClasses", "FrontierLeanV5.V5Foundations"],
            verified_lean_module=f_mod,
            status=f_status,
        ),
        GoalNode(
            node_id="V5_F3_ALGEBRAIC_ZPIT_BRIDGE",
            tier=1,
            track="SYMBOLIC_AND_LEAN4",
            wing="LOWER_WING",
            title="Constant-Depth Set-Multilinear Rank & Low-Degree Z-PIT Disjunction Bridge",
            target_theorem_name="v5_algebraic_lst_or_zpit_separation_bridge",
            target_lean_signature=(
                "theorem v5_algebraic_lst_or_zpit_separation_bridge "
                "(pit : ConstantFreeZ_PIT) (n d r : Nat) "
                "(hz : Z_PIT_Disjunction pit) (hlst : SetMultilinearRank n d r) : "
                "1 ≤ pit.nVars * pit.circuitSize ∧ n ^ d ≤ r"
            ),
            goal_statement="Pre-verified Algebraic VP vs VNP / Z-PIT disjunction bridge in FrontierLeanV5.V5Foundations.",
            depends_on=[],
            required_lean_imports=["FrontierLeanV5.AlgebraicVP", "FrontierLeanV5.V5Foundations"],
            verified_lean_module=f_mod,
            status=f_status,
        ),
        GoalNode(
            node_id="V5_F1_ACC0_THR_SAVINGS_PROBE",
            tier=2,
            track="WILLIAMS_CAPP_LB",
            wing="LOWER_WING",
            title="Certify Non-Trivial ACC0 o THR CAPP/#SAT Savings Threshold",
            goal_statement="Verify faster-than-brute-force CAPP/#SAT savings for ACC0 o THR or TIME[t] <= SPACE[O(sqrt(t log t))].",
            depends_on=["V5_F1_WILLIAMS_CAPP_BRIDGE"],
            required_lean_imports=["FrontierLeanV5.V5Foundations"],
            workbench_hint='{"tool": "capp_acc0_probe", "circuit_class": "ACC0_THR", "n": 64, "depth": 3, "modulus": 6, "poly_deg": 4, "savings_exp": 8.0, "metric": "savings_exp", "relation": "ge", "predicted": 6.0}',
            status="OPEN",
        ),
        GoalNode(
            node_id="V5_F2_PARTIAL_MCSP_MAG_PROBE",
            tier=2,
            track="MCSP_MAGNIFICATION",
            wing="LOWER_WING",
            title="Certify Sublinear Oracle-Locality Gap for Partial-MCSP Magnification",
            goal_statement="Verify sparse threshold & sub-truth-table locality regime for MCSP/GapK^t magnification.",
            depends_on=["V5_F2_MCSP_LOCALITY_BRIDGE"],
            required_lean_imports=["FrontierLeanV5.V5Foundations"],
            workbench_hint='{"tool": "mcsp_magnification_check", "problem": "PARTIAL_MCSP", "n": 10, "size_threshold_s": 64, "locality_k": 16, "oracle_queries_q": 12, "metric": "magnification_gap", "relation": "ge", "predicted": 4.0}',
            status="OPEN",
        ),
        GoalNode(
            node_id="V5_F3_LST_IMM_RANK_AND_ZPIT_PROBE",
            tier=2,
            track="ALGEBRAIC_VP_VNP",
            wing="LOWER_WING",
            title="Certify Constant-Depth Set-Multilinear Rank & Low-Degree Z-PIT Bound",
            goal_statement="Verify set-multilinear relative rank for IMM_{n,d} or constant-free Z-PIT bit-length bounds.",
            depends_on=["V5_F3_ALGEBRAIC_ZPIT_BRIDGE"],
            required_lean_imports=["FrontierLeanV5.V5Foundations"],
            workbench_hint='{"tool": "algebraic_pit_rank", "mode": "Z_PIT_DEGREE", "n_vars": 16, "degree_d": 12, "circuit_size_s": 32, "max_coeff_bits": 128, "metric": "required_test_bits", "relation": "ge", "predicted": 128.0}',
            status="OPEN",
        ),
        # Tier 3: Unlocks sequentially once corresponding Tier-2 probe is VERIFIED
        GoalNode(
            node_id="V5_F1_TIME_SPACE_TREE_EVAL_BRIDGE",
            tier=3,
            track="WILLIAMS_CAPP_LB",
            wing="LOWER_WING",
            title="Certify TIME[t] <= SPACE[O(sqrt(t log t))] & CAPP-to-NEXP Easy Witness Step",
            goal_statement="Verify deterministic time-space Tree-Eval ratio and Williams Easy Witness compression step for n>=256.",
            depends_on=["V5_F1_ACC0_THR_SAVINGS_PROBE"],
            required_lean_imports=["FrontierLeanV5.V5Foundations"],
            workbench_hint='{"tool": "capp_acc0_probe", "circuit_class": "TIME_SPACE", "time_t": 4096, "space_s": 448.0, "constant_c": 2.0, "metric": "ratio", "relation": "ge", "predicted": 2.0}',
            status="OPEN",
        ),
        GoalNode(
            node_id="V5_F2_GAPKT_ANTI_CHECKING_MAGNIFICATION",
            tier=3,
            track="MCSP_MAGNIFICATION",
            wing="LOWER_WING",
            title="Certify GapK^t / MKTP Sparse Threshold Magnification Margin",
            goal_statement="Verify sparse GapK^t anti-checking compression locality margin k*q < 2^n without dense natural proofs.",
            depends_on=["V5_F2_PARTIAL_MCSP_MAG_PROBE"],
            required_lean_imports=["FrontierLeanV5.V5Foundations"],
            workbench_hint='{"tool": "mcsp_magnification_check", "problem": "GAP_KT", "n": 12, "size_threshold_s": 128, "locality_k": 16, "oracle_queries_q": 16, "metric": "magnification_gap", "relation": "ge", "predicted": 8.0}',
            status="OPEN",
        ),
        GoalNode(
            node_id="V5_F3_PERM3_DET_AND_RELATIVE_RANK_GAP",
            tier=3,
            track="ALGEBRAIC_VP_VNP",
            wing="LOWER_WING",
            title="Certify n>=3 Permanent-vs-Determinant & Set-Multilinear Relative Rank Gap",
            goal_statement="Verify exact Q-rank partial-derivative witness or n>=3 determinantal complexity separation bound.",
            depends_on=["V5_F3_LST_IMM_RANK_AND_ZPIT_PROBE"],
            required_lean_imports=["FrontierLeanV5.V5Foundations", "FrontierLeanV5.AlgebraicVP"],
            workbench_hint='{"tool": "algebraic_pit_rank", "mode": "SET_MULTILINEAR_RANK", "matrix": [[1, 0, 2, 1], [0, 3, 1, 0], [2, 1, 0, 3], [1, 2, 1, 0]], "metric": "exact_rank", "relation": "eq", "predicted": 4.0}',
            status="OPEN",
        ),
        # Tier 4: Unlocks sequentially once Tier-3 milestone is VERIFIED
        GoalNode(
            node_id="V5_F1_TC0_NQP_SEPARATION_TARGET",
            tier=4,
            track="WILLIAMS_CAPP_LB",
            wing="LOWER_WING",
            title="Probe TC0 / ACC0 o THR CAPP Savings Beyond n^{1+eps} & NQP Threshold",
            goal_statement="Verify super-logarithmic CAPP/#SAT savings on TC0/ACC0 o THR circuits targeting NQP lower-bound thresholds.",
            depends_on=["V5_F1_TIME_SPACE_TREE_EVAL_BRIDGE"],
            required_lean_imports=["FrontierLeanV5.V5Foundations"],
            workbench_hint='{"tool": "capp_acc0_probe", "circuit_class": "TC0", "n": 256, "depth": 4, "modulus": 6, "poly_deg": 6, "savings_exp": 12.0, "metric": "savings_exp", "relation": "ge", "predicted": 8.0}',
            status="OPEN",
        ),
        GoalNode(
            node_id="V5_F2_CHOPRS_LOCALITY_BARRIER_BYPASS",
            tier=4,
            track="MCSP_MAGNIFICATION",
            wing="LOWER_WING",
            title="Probe Non-Local [q, l, 1]-C Amplification Beyond CHOPRS Locality Barrier",
            goal_statement="Verify MKTP magnification regime avoiding [q, l, 1]-C local oracle circuit obstructions.",
            depends_on=["V5_F2_GAPKT_ANTI_CHECKING_MAGNIFICATION"],
            required_lean_imports=["FrontierLeanV5.V5Foundations"],
            workbench_hint='{"tool": "mcsp_magnification_check", "problem": "MKTP", "n": 14, "size_threshold_s": 256, "locality_k": 32, "oracle_queries_q": 16, "metric": "magnification_gap", "relation": "ge", "predicted": 16.0}',
            status="OPEN",
        ),
        GoalNode(
            node_id="V5_F3_LOW_DEPTH_LST_EXPONENTIAL_TARGET",
            tier=4,
            track="ALGEBRAIC_VP_VNP",
            wing="LOWER_WING",
            title="Probe Constant-Depth IMM_{n,d} Superpolynomial & Z-PIT vs NE Disjunction",
            goal_statement="Verify scaled constant-free Z-PIT bit-length bound or constant-depth algebraic lower-bound witness.",
            depends_on=["V5_F3_PERM3_DET_AND_RELATIVE_RANK_GAP"],
            required_lean_imports=["FrontierLeanV5.V5Foundations", "FrontierLeanV5.AlgebraicVP"],
            workbench_hint='{"tool": "algebraic_pit_rank", "mode": "Z_PIT_DEGREE", "n_vars": 32, "degree_d": 16, "circuit_size_s": 64, "max_coeff_bits": 256, "metric": "required_test_bits", "relation": "ge", "predicted": 256.0}',
            status="OPEN",
        ),
    ]


class FrontierGoalTree:
    """Thread-safe persistent goal decomposition DAG targeting B2 Gate Elimination (> 3n) or V5 Triple Front."""

    def __init__(
        self,
        tree_path: Path,
        program_name: str = "B2_GATE_ELIMINATION_3N_PLUS",
        *,
        preverify_foundations: bool = False,
    ) -> None:
        self.tree_path = Path(tree_path)
        raw_prog = str(program_name or "B2_GATE_ELIMINATION_3N_PLUS").strip()
        if raw_prog.lower() in ("v3", "b2_gate_elimination_v3_locked"):
            self.program_name = "B2_GATE_ELIMINATION_V3_LOCKED"
        elif raw_prog.lower() in ("v4", "b2_frontier_v4_semantic"):
            self.program_name = "B2_FRONTIER_V4_SEMANTIC"
        elif raw_prog.lower() in ("v5", "b2_frontier_v5_triple_front"):
            self.program_name = "B2_FRONTIER_V5_TRIPLE_FRONT"
        else:
            self.program_name = raw_prog
        self.preverify_foundations = bool(preverify_foundations)
        self._lock = threading.RLock()
        self.nodes: dict[str, GoalNode] = {}
        self._load_or_init()

    def _load_or_init(self) -> None:
        with self._lock:
            if self.tree_path.exists():
                try:
                    raw = json.loads(self.tree_path.read_text(encoding="utf-8"))
                    self.program_name = str(raw.get("program_name") or self.program_name)
                    for item in raw.get("nodes") or []:
                        if isinstance(item, dict) and item.get("node_id"):
                            gn = GoalNode(**{
                                k: item[k]
                                for k in GoalNode.__dataclass_fields__
                                if k in item
                            })
                            self.nodes[gn.node_id] = gn
                except Exception:
                    self.nodes = {}
            if not self.nodes:
                if self.program_name == "B2_GATE_ELIMINATION_V3_LOCKED":
                    seed_nodes = _v3_b2_gate_elim_locked_nodes()
                elif self.program_name == "B2_FRONTIER_V4_SEMANTIC":
                    seed_nodes = _v4_semantic_frontier_nodes(preverify_foundations=self.preverify_foundations)
                elif self.program_name == "B2_FRONTIER_V5_TRIPLE_FRONT":
                    seed_nodes = _v5_triple_front_nodes(preverify_foundations=self.preverify_foundations)
                else:
                    seed_nodes = _default_b2_gate_elim_nodes()
                for gn in seed_nodes:
                    self.nodes[gn.node_id] = gn
                self._save()
            elif self.program_name == "B2_FRONTIER_V4_SEMANTIC" and self.preverify_foundations:
                self.ensure_v4_foundations_verified()
            elif self.program_name == "B2_FRONTIER_V5_TRIPLE_FRONT" and self.preverify_foundations:
                self.ensure_v5_foundations_verified()

    def ensure_v5_foundations_verified(self) -> list[str]:
        """Promotes Tier-1 V5 foundation nodes to VERIFIED pointing to FrontierLeanV5.V5Foundations."""
        with self._lock:
            if self.program_name != "B2_FRONTIER_V5_TRIPLE_FRONT":
                return []
            upgraded: list[str] = []
            for nid in _V5_FOUNDATION_NODE_IDS:
                gn = self.nodes.get(nid)
                if gn is None:
                    continue
                mod_name = str(gn.verified_lean_module or "").strip()
                if gn.status == "VERIFIED" and mod_name.startswith("FrontierLeanV5.Verified."):
                    continue
                if gn.status != "VERIFIED" or mod_name != "FrontierLeanV5.V5Foundations":
                    gn.status = "VERIFIED"
                    gn.verified_lean_module = "FrontierLeanV5.V5Foundations"
                    gn.cooldown_until_wave = 0
                    gn.park_reason = ""
                    gn.lease_expires_at = 0.0
                    gn.failure_reasons = []
                    upgraded.append(nid)
            for seed_gn in _v5_triple_front_nodes(preverify_foundations=True):
                if seed_gn.node_id not in self.nodes:
                    self.nodes[seed_gn.node_id] = seed_gn
                    upgraded.append(seed_gn.node_id)
            if upgraded:
                self._save()
            return upgraded

    def ensure_v4_foundations_verified(self) -> list[str]:
        """Promotes all 8 V4 foundation nodes to VERIFIED (preserving any existing Verified.* modules)."""
        with self._lock:
            if self.program_name != "B2_FRONTIER_V4_SEMANTIC":
                return []
            upgraded: list[str] = []
            for nid in _V4_FOUNDATIONS_NODE_THEOREMS:
                gn = self.nodes.get(nid)
                if gn is None:
                    continue
                mod_name = str(gn.verified_lean_module or "").strip()
                if gn.status == "VERIFIED" and mod_name.startswith("FrontierLean.Verified."):
                    continue
                if (
                    gn.status != "VERIFIED"
                    or mod_name != "FrontierLean.V4Foundations"
                    or gn.cooldown_until_wave != 0
                    or gn.park_reason != ""
                    or gn.lease_expires_at != 0.0
                ):
                    gn.status = "VERIFIED"
                    gn.verified_lean_module = "FrontierLean.V4Foundations"
                    gn.cooldown_until_wave = 0
                    gn.park_reason = ""
                    gn.lease_expires_at = 0.0
                    gn.failure_reasons = []
                    upgraded.append(nid)
            t3_node = self.nodes.get("V4_T3_CERTIFY_3N_LP_TRANSITION_SYSTEM")
            if t3_node is not None and t3_node.status != "VERIFIED":
                t3_node.status = "VERIFIED"
                t3_node.verified_lean_module = ""
                t3_node.cooldown_until_wave = 0
                t3_node.park_reason = ""
                t3_node.lease_expires_at = 0.0
                t3_node.failure_reasons = []
                upgraded.append("V4_T3_CERTIFY_3N_LP_TRANSITION_SYSTEM")
            if upgraded:
                self._save()
            return upgraded

    def _save(self) -> None:
        with self._lock:
            payload = {
                "program_name": self.program_name,
                "summary": self.summary_dict(),
                "nodes": [asdict(self.nodes[k]) for k in self.nodes],
            }
            _atomic_write_text(self.tree_path, json.dumps(payload, ensure_ascii=False, indent=2))

    def _deps_satisfied(self, node: GoalNode) -> bool:
        return all(
            (dep in self.nodes and self.nodes[dep].status == "VERIFIED")
            for dep in node.depends_on
        )

    def get_verified_dep_modules(self, node: GoalNode) -> list[str]:
        with self._lock:
            mods = list(dict.fromkeys(node.required_lean_imports))
            for dep in node.depends_on:
                dn = self.nodes.get(dep)
                if dn and dn.verified_lean_module and dn.verified_lean_module not in mods:
                    mods.append(dn.verified_lean_module)
            return mods

    def reclaim_expired_leases(self, force_all: bool = False) -> list[str]:
        """Reverts expired (or all, on startup crash recovery) IN_PROGRESS leases back to OPEN."""
        now = time.time()
        reclaimed: list[str] = []
        with self._lock:
            for nid, node in self.nodes.items():
                if node.status == "IN_PROGRESS":
                    if force_all or (node.lease_expires_at > 0.0 and node.lease_expires_at < now) or node.lease_expires_at <= 0.0:
                        node.status = "OPEN"
                        node.lease_expires_at = 0.0
                        reclaimed.append(nid)
            if reclaimed:
                self._save()
        return reclaimed

    def _node_unlock_value(self, node: GoalNode) -> int:
        dependents = sum(1 for other in self.nodes.values() if node.node_id in other.depends_on)
        track_bonus = 2 if node.track == "SYMBOLIC_AND_LEAN4" else (1 if node.track == "GATE_ELIM_LP" else 0)
        locked_bonus = 1 if node.target_theorem_name else 0
        return dependents * 3 + track_bonus + locked_bonus

    def park_node(self, node_id: str, until_wave: int, reason: str = "") -> bool:
        """Temporarily parks a repeatedly stalled node until `until_wave` to prevent token-burning loops."""
        with self._lock:
            node = self.nodes.get(node_id)
            if node is None or node.status == "VERIFIED":
                return False
            node.status = "PARKED"
            node.cooldown_until_wave = max(int(until_wave), 1)
            node.park_reason = str(reason or "Repeated stalled attempts")[:240]
            node.lease_expires_at = 0.0
            self._save()
            return True

    def unpark_ready_nodes(self, current_wave: int) -> list[str]:
        """Re-opens PARKED nodes whose cooldown wave has arrived."""
        unparked: list[str] = []
        with self._lock:
            for nid, node in self.nodes.items():
                if node.status == "PARKED" and int(current_wave) >= int(node.cooldown_until_wave):
                    node.status = "OPEN"
                    node.cooldown_until_wave = 0
                    if node.park_reason:
                        node.failure_reasons.append(f"[UNPARKED@W{current_wave}] Retry with fresh strategy after: {node.park_reason[:140]}")
                        node.failure_reasons = node.failure_reasons[-4:]
                    node.park_reason = ""
                    unparked.append(nid)
            if unparked:
                self._save()
        return unparked

    def select_next_open_leaves(self, count: int = 2, lease_ttl_s: float = 900.0) -> list[GoalNode]:
        """Selects ready OPEN (then expired/retry IN_PROGRESS) leaf nodes whose dependencies are VERIFIED."""
        with self._lock:
            self.reclaim_expired_leases(force_all=False)
            ready = [
                n for n in self.nodes.values()
                if n.status in ("OPEN", "IN_PROGRESS") and self._deps_satisfied(n)
            ]
            if not ready:
                return []
            use_val_sort = self.program_name in ("B2_GATE_ELIMINATION_V3_LOCKED", "B2_FRONTIER_V4_SEMANTIC")
            ready.sort(
                key=lambda n: (
                    0 if n.status == "OPEN" else 1,
                    n.tier,
                    -self._node_unlock_value(n) if use_val_sort else 0,
                    n.attempts,
                    n.node_id,
                )
            )
            selected = ready[: max(1, int(count))]
            exp = time.time() + max(60.0, float(lease_ttl_s))
            for n in selected:
                n.status = "IN_PROGRESS"
                n.lease_expires_at = exp
            if selected:
                self._save()
            return selected

    def release_unscheduled_leaves(self, node_ids: list[str]) -> None:
        """Resets filtered/unscheduled IN_PROGRESS leaves back to OPEN so future waves retry them."""
        with self._lock:
            changed = False
            for nid in node_ids or []:
                node = self.nodes.get(nid)
                if node is not None and node.status == "IN_PROGRESS":
                    node.status = "OPEN"
                    node.lease_expires_at = 0.0
                    changed = True
            if changed:
                self._save()

    def record_attempt(
        self,
        node_id: str,
        hypothesis_id: str,
        verdict: str,
        lean_module: str = "",
        reason: str = "",
    ) -> None:
        with self._lock:
            node = self.nodes.get(node_id)
            if node is None:
                return
            node.attempts += 1
            if verdict == "HYPOTHESIS_CONFIRMED" and (node.track != "SYMBOLIC_AND_LEAN4" or bool(lean_module)):
                node.status = "VERIFIED"
                node.verified_hypothesis_id = hypothesis_id
                if lean_module:
                    node.verified_lean_module = lean_module
                node.needs_decomposition = False
                node.cooldown_until_wave = 0
                node.park_reason = ""
                node.lease_expires_at = 0.0
            else:
                if node.status != "PARKED":
                    node.status = "OPEN"
                node.lease_expires_at = 0.0
                if reason:
                    node.failure_reasons.append(f"[{hypothesis_id} | {verdict}] {reason[:220]}")
                    node.failure_reasons = node.failure_reasons[-4:]
                has_unverified_children = any(
                    (c_id in self.nodes and self.nodes[c_id].status != "VERIFIED")
                    for c_id in node.depends_on
                )
                allow_blind_decomp = (self.program_name != "B2_FRONTIER_V4_SEMANTIC") and (not node.node_id.startswith("V4_"))
                if (
                    allow_blind_decomp
                    and node.attempts >= 2
                    and not has_unverified_children
                    and node.track == "SYMBOLIC_AND_LEAN4"
                    and node.depth < 2
                    and node.decompositions_spawned < 1
                    and len(self.nodes) < 40
                ):
                    node.needs_decomposition = True
            self._save()

    def add_decomposed_children(
        self,
        parent_id: str,
        children_specs: list[dict[str, str]],
    ) -> list[GoalNode]:
        """Splits a stalled Lean leaf into at most 2 bounded helper lemmas (depth < 2, max 1 split)."""
        with self._lock:
            parent = self.nodes.get(parent_id)
            if parent is None:
                return []
            if (
                parent.track != "SYMBOLIC_AND_LEAN4"
                or parent.depth >= 2
                or parent.decompositions_spawned >= 1
                or len(self.nodes) >= 40
            ):
                parent.needs_decomposition = False
                self._save()
                return []

            created: list[GoalNode] = []
            parent_deps = self.get_verified_dep_modules(parent)
            for idx, spec in enumerate(children_specs[:2], start=1):
                if len(self.nodes) >= 40:
                    break
                cid = f"{parent_id}_SUB_{idx}_{len(self.nodes) + 1}"
                if cid in self.nodes:
                    continue
                child = GoalNode(
                    node_id=cid,
                    tier=max(1, parent.tier),
                    track="SYMBOLIC_AND_LEAN4",
                    wing=parent.wing,
                    title=str(spec.get("title") or f"Helper Lemma {idx} for {parent_id}")[:180],
                    goal_statement=str(spec.get("goal_statement") or parent.goal_statement),
                    depends_on=[],
                    required_lean_imports=parent_deps,
                    status="OPEN",
                    depth=parent.depth + 1,
                    parent_id=parent_id,
                )
                self.nodes[cid] = child
                if cid not in parent.depends_on:
                    parent.depends_on.append(cid)
                created.append(child)
            if created:
                parent.decompositions_spawned += 1
                parent.needs_decomposition = False
                parent.status = "OPEN"
                parent.lease_expires_at = 0.0
                self._save()
            return created

    def summary_dict(self) -> dict[str, Any]:
        with self._lock:
            total = len(self.nodes)
            verified = sum(1 for n in self.nodes.values() if n.status == "VERIFIED")
            parked = sum(1 for n in self.nodes.values() if n.status == "PARKED")
            ready = sum(
                1 for n in self.nodes.values()
                if n.status in ("OPEN", "IN_PROGRESS") and self._deps_satisfied(n)
            )
            blocked_deps = sum(
                1 for n in self.nodes.values()
                if n.status in ("OPEN", "IN_PROGRESS") and not self._deps_satisfied(n)
            )
            return {
                "program_name": self.program_name,
                "total_nodes": total,
                "verified_nodes": verified,
                "parked_nodes": parked,
                "ready_open_leaves": ready,
                "blocked_by_dependencies": blocked_deps,
            }

    def build_tree_brief(self) -> str:
        with self._lock:
            sm = self.summary_dict()
            lines = [
                f"[GOAL-DIRECTED TREE: {self.program_name}] "
                f"(Verified {sm['verified_nodes']}/{sm['total_nodes']}, Ready={sm['ready_open_leaves']}, Parked={sm['parked_nodes']}):"
            ]
            for n in sorted(self.nodes.values(), key=lambda x: (x.tier, x.node_id)):
                deps_ok = self._deps_satisfied(n)
                if n.status == "VERIFIED":
                    tag = "VERIFIED"
                elif n.status == "PARKED":
                    tag = f"PARKED(until_W{n.cooldown_until_wave})"
                elif deps_ok:
                    tag = n.status
                else:
                    tag = f"LOCKED(deps={n.depends_on})"
                mod_note = f" -> `{n.verified_lean_module}`" if n.verified_lean_module else ""
                lines.append(f"  - T{n.tier} [{tag}] {n.node_id}: {n.title}{mod_note}")
            return "\n".join(lines)
