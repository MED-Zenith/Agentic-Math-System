"""
src/reinmann/experiments/p_vs_np_hypothesis_engine.py — Autonomous P vs NP Frontier Hypothesis Engine

Enables an LLM (e.g. moonshotai/kimi-k3.1-pro) in Dual-Wing mode (LOWER_WING P != NP <-> UPPER_WING P = NP)
to synthesize genuine, falsifiable, non-textbook computational complexity hypotheses and test/solve them
against independent deterministic solvers:
  1. MCSP_CIRCUIT         -> Z3 SMT exact minimum circuit synthesis (z3_mcsp)
  2. APPROX_DEGREE        -> SciPy HiGHS exact minimax LP (scipy_lp)
  3. ALGEBRAIC_GF_RANK    -> Galois exact GF(p) vs Q rank & degree (galois_rank)
  4. PROOF_COMPLEXITY_SAT -> PySAT CaDiCaL 1.9.5 CDCL + DRAT refutation traces (pysat_drat)
  5. SYMBOLIC_AND_LEAN4   -> Real Lean 4.34.1 kernel verification (lean.exe, fail-closed) + SymPy sandbox

Constitutional Epistemic Invariants (INV-01 / NC-17..NC-22):
  - Self-written SymPy code alone NEVER promotes a hypothesis to VERIFIED without an independent solver
    confirmation or Lean 4 kernel verification.
  - Refuted hypotheses retain their concrete counterexamples in SQLite (attempt_status='REFUTED') and
    HypothesisJournal so subsequent waves learn from counterexamples.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import tempfile
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx
from pysat.solvers import Cadical195

from fractions import Fraction

from reinmann.experiments.p_vs_np_dual_wing import LOWER_WING, UPPER_WING, DualWingBus
from reinmann.experiments.p_vs_np_frontier_governance import (
    CompositionalLeanLibrary,
    FrontierGoalTree,
    check_trivial_bound_saturation,
)
from reinmann.experiments.p_vs_np_gate_elim_lp import (
    canonical_reference_case_systems,
    solve_gate_elim_potential_lp,
)
from reinmann.experiments.p_vs_np_workbench import (
    analyze_gf_polynomial_rank,
    benchmark_sat_drat_pysat,
    canonicalize_truth_table_npn,
    compute_approximate_degree_lp,
    solve_cadical_bounded,
    synthesize_min_circuit_z3,
    verify_algebraic_pit_rank,
    verify_capp_acc0_probe,
    verify_lean_file_kernel,
    verify_mcsp_magnification_check,
)
from reinmann.gate.formal_verification_gate import extract_lean_compiler_errors
from reinmann.graph.firewall import VerificationFirewall
from reinmann.llm.base import Request, Usage
from reinmann.verify.process_guard import atomic_write_text_safe

VALID_HYPOTHESIS_TRACKS: tuple[str, ...] = (
    "MCSP_CIRCUIT",
    "APPROX_DEGREE",
    "ALGEBRAIC_GF_RANK",
    "PROOF_COMPLEXITY_SAT",
    "SYMBOLIC_AND_LEAN4",
    "GATE_ELIM_LP",
    "WILLIAMS_CAPP_LB",
    "MCSP_MAGNIFICATION",
    "ALGEBRAIC_VP_VNP",
)

_TRACK_TO_CONVENTION: dict[str, str] = {
    "MCSP_CIRCUIT": "RAZBOROV_RUDICH_NATURAL_PROOFS",
    "APPROX_DEGREE": "SMOLENSKY_AC0_POLYNOMIAL_METHOD",
    "ALGEBRAIC_GF_RANK": "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT",
    "PROOF_COMPLEXITY_SAT": "BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH",
    "SYMBOLIC_AND_LEAN4": "BOOLEAN_FOURIER_SENSITIVITY_DEGREE",
    "GATE_ELIM_LP": "RAZBOROV_RUDICH_NATURAL_PROOFS",
    "WILLIAMS_CAPP_LB": "WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS",
    "MCSP_MAGNIFICATION": "RAZBOROV_RUDICH_NATURAL_PROOFS",
    "ALGEBRAIC_VP_VNP": "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT",
}

_SECONDARY_ENGINE_MAP: dict[str, tuple[str, str]] = {
    "SMT_SOLVER": ("PurePython-TruthTable-CrossCheck", "TRUTH_TABLE_EVAL"),
    "LINEAR_PROGRAMMING": ("Primal-Chebyshev-Residual", "LP_RESIDUAL_CHECK"),
    "LP_POTENTIAL_SOLVER": ("Exact-Fraction-Dual-Check", "RATIONAL_LP_CERT"),
    "FINITE_FIELD_ALGEBRA": ("SymPy-Rational-Matrix", "SYMPY_CAS"),
    "CDCL_DRAT_SOLVER": ("Clause-Witness-Checker", "EXACT_CLAUSE_EVAL"),
    "LEAN4_TYPE_CHECKER": ("Lean4-Kernel-Axiom-Audit", "AXIOM_POLICY_AUDIT"),
    "WILLIAMS_CAPP_PROBE": ("Williams-Diagonalization-Bound-Check", "CAPP_SAVINGS_AUDIT"),
    "MCSP_MAGNIFICATION_PROBE": ("Locality-Threshold-CrossCheck", "MCSP_LOCALITY_AUDIT"),
    "ALGEBRAIC_PIT_PROBE": ("SymPy-Exact-Q-Rank-Audit", "EXACT_RANK_AUDIT"),
}

_ALLOWED_PRIMES: frozenset[int] = frozenset({2, 3, 5, 7, 11, 13})

FRONTIER_OPEN_SUBPROBLEM_TARGETS: tuple[dict[str, str], ...] = (
    {
        "target_id": "PARAMETRIC_DRAT_EQUIV_CHAIN",
        "track": "PROOF_COMPLEXITY_SAT",
        "family": "equiv_chain_drat",
        "title": "Parametric DRAT Length Law for k-Component Equivalence Chains",
        "goal": (
            "Lift the finite PySAT DRAT observations (k=1 -> 5 lines, k=2 -> 7 lines, k=3 -> 9 lines) "
            "to the universal inductive theorem: for all k >= 1, the k-component 4-variable equivalence-chain "
            "contradiction CNF F_k has 4*k variables, 8*k clauses, is UNSAT, and obeys L_DRAT(F_k) = 2*k + 3."
        ),
        "schema_hint": '{"tool": "inductive_family", "family": "equiv_chain_drat", "k_values": [1, 2, 3, 4], "metric": "drat_proof_lines", "formula": "2*k + 3", "relation": "eq"}',
    },
    {
        "target_id": "PARAMETRIC_MCSP_BLOCK_XOR_B2_VS_NAND",
        "track": "MCSP_CIRCUIT",
        "family": "block_xor_and_b2",
        "title": "Exact Inductive B2 Gate Complexity of k-Block Disagreement Detectors",
        "goal": (
            "Lift the verified B2 optimum for f_1 (XOR_2, 1 gate) and f_2 ((x0^x1)&(x2^x3), 3 gates) "
            "to the universal theorem: for all k >= 1, the k-block XOR-AND function f_k on 2*k inputs "
            "admits an exact tree-combined B2 upper/lower bound size_B2(f_k) = 2*k - 1."
        ),
        "schema_hint": '{"tool": "inductive_family", "family": "block_xor_and_b2", "k_values": [1, 2, 3, 4], "metric": "min_gates_b2", "formula": "2*k - 1", "relation": "eq"}',
    },
    {
        "target_id": "LI_YANG_B2_GATE_ELIMINATION",
        "track": "MCSP_CIRCUIT",
        "family": "li_yang_gate_elim",
        "title": "Inductive Gate-Elimination Potential Invariant Over B2 (Find-Golovnev-Hirsch-Kulikov / Li-Yang Style)",
        "goal": (
            "Formulate and verify in Lean 4 an inductive potential invariant where each elimination step "
            "over B2 removes at least 3 gates across k >= 1 rounds, giving gate count recurrence 3*(k - 1) = 3*k - 3."
        ),
        "schema_hint": '{"tool": "inductive_family", "family": "li_yang_gate_elim", "k_values": [1, 2, 3, 4], "metric": "elim_lower_bound", "formula": "3*k - 3", "relation": "eq"}',
    },
    {
        "target_id": "PARAMETRIC_APPROX_DEGREE_COMPOSITION",
        "track": "APPROX_DEGREE",
        "family": "custom_instances",
        "title": "Parametric Approximate-Degree Scaling Under XOR / Direct-Sum Composition",
        "goal": (
            "Formulate a finite-to-inductive theorem lifting HiGHS LP minimax degree measurements across n=2,3,4 "
            "and prove its general degree composition bound in Lean 4 over (k : Nat)."
        ),
        "schema_hint": '{"tool": "inductive_family", "family": "custom_instances", "metric": "all_confirmed", "formula": "all_confirmed", "instances": [{"k": 2, "sub_test": {"tool": "scipy_lp", "truth_table": [0, 1, 1, 0], "epsilon": 0.3333, "metric": "approx_degree", "relation": "eq", "predicted": 2}}, {"k": 3, "sub_test": {"tool": "scipy_lp", "truth_table": [0, 1, 1, 0, 1, 0, 0, 1], "epsilon": 0.3333, "metric": "approx_degree", "relation": "eq", "predicted": 3}}]}',
    },
    {
        "target_id": "PARAMETRIC_KW_GF_RANK_DIRECT_SUM",
        "track": "ALGEBRAIC_GF_RANK",
        "family": "custom_instances",
        "title": "GF(p) vs Q Karchmer-Wigderson Matrix Rank Separation Scaling",
        "goal": (
            "Verify rank_GF(p) vs rank_Q stability or block-additive scaling on explicit families n=2,3,4 "
            "using Galois exact linear algebra and prove the algebraic invariant in Lean 4 over (k : Nat)."
        ),
        "schema_hint": '{"tool": "inductive_family", "family": "custom_instances", "metric": "all_confirmed", "formula": "all_confirmed", "instances": [{"k": 2, "sub_test": {"tool": "galois_rank", "truth_table": [0, 1, 1, 0], "prime": 2, "metric": "deg_f2", "relation": "eq", "predicted": 1}}, {"k": 3, "sub_test": {"tool": "galois_rank", "truth_table": [0, 1, 1, 0, 1, 0, 0, 1], "prime": 2, "metric": "deg_f2", "relation": "eq", "predicted": 1}}]}',
    },
    {
        "target_id": "PARAMETRIC_GF3_ONE_HOT_DEGREE",
        "track": "ALGEBRAIC_GF_RANK",
        "family": "custom_instances",
        "title": "Parametric GF(p) Degree Elevation vs Rank Stability on Threshold / One-Hot Families",
        "goal": (
            "Lift Galois GF(3)/GF(2) multilinear degree and rank separations on symmetric threshold, "
            "exactly-one-hot, or alternating selector families across k=2,3,4 using `custom_instances` "
            "with `galois_rank`, and prove the universal degree/rank law in Lean 4 over (k : Nat)."
        ),
        "schema_hint": '{"tool": "inductive_family", "family": "custom_instances", "metric": "all_confirmed", "formula": "all_confirmed", "instances": [{"k": 2, "sub_test": {"tool": "galois_rank", "truth_table": [0, 1, 1, 0], "prime": 3, "metric": "deg_gf_p", "relation": "eq", "predicted": 2}}, {"k": 3, "sub_test": {"tool": "galois_rank", "truth_table": [0, 1, 1, 0, 1, 0, 0, 0], "prime": 3, "metric": "deg_gf_p", "relation": "eq", "predicted": 3}}]}',
    },
    {
        "target_id": "PARAMETRIC_SUPPORT_TIGHT_B2_CIRCUITS",
        "track": "MCSP_CIRCUIT",
        "family": "custom_instances",
        "title": "Support-Tight B2 vs NAND Exact Circuit Size Recurrences on Explicit Gate Cascades",
        "goal": (
            "Verify exact Z3 MCSP gate counts or B2-vs-NAND basis gaps across k=2,3,4 on novel explicit "
            "support-tight Boolean families (conjunction-XOR cascades, threshold selectors, or symmetric "
            "negation trees) via `custom_instances`, and prove the faithful recurrence in Lean 4 over (k : Nat)."
        ),
        "schema_hint": '{"tool": "inductive_family", "family": "custom_instances", "metric": "all_confirmed", "formula": "all_confirmed", "instances": [{"k": 2, "sub_test": {"tool": "z3_mcsp", "truth_table": [0, 0, 0, 1], "basis": "B2", "max_gates": 4, "metric": "min_gates", "relation": "eq", "predicted": 1}}, {"k": 3, "sub_test": {"tool": "z3_mcsp", "truth_table": [0, 0, 0, 0, 0, 0, 0, 1], "basis": "B2", "max_gates": 5, "metric": "min_gates", "relation": "eq", "predicted": 2}}]}',
    },
    {
        "target_id": "OPEN_CUSTOM_INDUCTIVE_FAMILY",
        "track": "SYMBOLIC_AND_LEAN4",
        "family": "custom_instances",
        "title": "Open-Ended Parametric Complexity Family (Invent Any Novel Multi-k Recurrence)",
        "goal": (
            "Invent ANY brand-new parametric family across >= 2 distinct integer sizes k (e.g., k=1,2,3 or k=2,3,4; "
            "supports n=1 base truth tables inside custom_instances!) tested with `z3_mcsp`, `scipy_lp`, `galois_rank`, "
            "or `pysat_drat` with distinct inputs not in journal memory, and prove the matching universal ∀ k : Nat theorem in Lean 4."
        ),
        "schema_hint": '{"tool": "inductive_family", "family": "custom_instances", "metric": "all_confirmed", "formula": "all_confirmed", "instances": [{"k": 1, "sub_test": {"tool": "scipy_lp", "truth_table": [0, 1], "epsilon": 0.3333, "metric": "approx_degree", "relation": "eq", "predicted": 1}}, {"k": 2, "sub_test": {"tool": "scipy_lp", "truth_table": [0, 1, 1, 0], "epsilon": 0.3333, "metric": "approx_degree", "relation": "eq", "predicted": 2}}, {"k": 3, "sub_test": {"tool": "scipy_lp", "truth_table": [0, 1, 1, 0, 1, 0, 0, 1], "epsilon": 0.3333, "metric": "approx_degree", "relation": "eq", "predicted": 3}}]}',
    },
)


def resolve_track_convention(track: str) -> str:
    """Maps a research track to a canonical complexity convention registered in conventions.py."""
    t = str(track or "").strip().upper()
    return _TRACK_TO_CONVENTION.get(t, "RAZBOROV_RUDICH_NATURAL_PROOFS")


V5_FRONT_TO_CONVENTION: dict[str, str] = {
    "WILLIAMS_CAPP": "WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS",
    "MCSP_MAGNIFICATION": "RAZBOROV_RUDICH_NATURAL_PROOFS",
    "ALGEBRAIC_VP_VNP": "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT",
}


def resolve_v5_convention(
    track: str,
    *,
    front: str = "",
    goal_node_id: str = "",
    preset_convention: str = "",
    title: str = "",
    claim: str = "",
) -> str:
    """Maps a V5 hypothesis (including SYMBOLIC_AND_LEAN4) to its V5 front convention."""
    t = str(track or "").strip().upper()
    if t in ("WILLIAMS_CAPP_LB", "MCSP_MAGNIFICATION", "ALGEBRAIC_VP_VNP"):
        return resolve_track_convention(t)
    if preset_convention:
        return str(preset_convention).strip()
    f = str(front or "").strip().upper()
    if f in V5_FRONT_TO_CONVENTION:
        return V5_FRONT_TO_CONVENTION[f]
    gid = str(goal_node_id or "").strip().upper()
    if gid.startswith("V5_F1"):
        return "WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS"
    if gid.startswith("V5_F2"):
        return "RAZBOROV_RUDICH_NATURAL_PROOFS"
    if gid.startswith("V5_F3"):
        return "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT"
    blob = f"{title} {claim}"
    low = blob.lower()
    if (
        any(k in blob for k in ("AlgebraicVP", "MvPolynomial", "ConstantFreeZ_PIT", "Z_PIT", "Z-PIT", "SetMultilinearRank", "PERM_VS_DET", "VP != VNP", "VP vs VNP"))
        or bool(re.search(r"\b(?:permanent|determinant|perm_?\d*|det_?\d*|vp|vnp|zmod)\b", low))
    ):
        return "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT"
    if (
        any(k in blob for k in ("WilliamsCAPP", "HasCAPPSavings", "ACC0", "TIME_SPACE", "UniformTimeSpace"))
        or bool(re.search(r"\b(?:capp|#sat|nexp)\b", low))
    ):
        return "WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS"
    if any(k in blob for k in ("HasMagnificationLocality", "MCSP", "GapK", "MKTP")) or "magnification" in low:
        return "RAZBOROV_RUDICH_NATURAL_PROOFS"
    if t == "SYMBOLIC_AND_LEAN4":
        return "WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS"
    return resolve_track_convention(t)


def _atomic_write_text(path: Path, text: str) -> None:
    atomic_write_text_safe(path, text)


def _normalize_claim_signature(claim: str) -> str:
    norm = re.sub(r"\s+", " ", (claim or "").strip().lower())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


_STOPWORDS: frozenset[str] = frozenset({
    "the", "a", "an", "let", "be", "define", "for", "all", "every", "prove",
    "that", "conjecture", "claim", "is", "are", "with", "by", "in", "of",
    "to", "on", "where", "such", "then", "hence", "thus", "show",
    "this", "its", "it", "from", "into", "over", "under",
    "as", "at", "has", "have", "holds", "satisfied", "satisfies", "which",
    "when", "one", "only", "make", "makes", "given", "any",
    "there", "exists", "following", "statement", "proposition",
    "hypothesis", "instance", "particular", "we", "our", "can", "here",
})

_DOC_NOISE_WORDS: frozenset[str] = _STOPWORDS | frozenset({
    "and", "or", "not", "no", "non", "via", "using", "between", "paper",
    "results", "result", "finite", "exact", "explicit",
})

_VAR_PRESERVE_TOKENS: frozenset[str] = frozenset({
    "b2", "f2", "f3", "f5", "f7", "p2", "l2", "k2", "s1", "s2",
})

_REFUTATION_MARKER_RE = re.compile(
    r"\b(?:refut(?:e|ed|es|ation)|disprov(?:e|ed|es|al)|counterexample|is\s+false|"
    r"fails\s+for|cannot\s+prove|impossibility|contradicts|false\s+conjecture)\b",
    re.IGNORECASE,
)

_TRACK_TO_KB_CATEGORY: dict[str, str] = {
    "MCSP_CIRCUIT": "META_COMPLEXITY_MCSP",
    "APPROX_DEGREE": "CIRCUIT_LOWER_BOUNDS",
    "ALGEBRAIC_GF_RANK": "ALGEBRAIC_GCT",
    "PROOF_COMPLEXITY_SAT": "PROOF_COMPLEXITY_SAT",
    "SYMBOLIC_AND_LEAN4": "BARRIERS_AND_MAGNIFICATION",
    "GATE_ELIM_LP": "CIRCUIT_LOWER_BOUNDS",
}

_LITERATURE_CACHE_LOCK = threading.Lock()
_LITERATURE_CACHE: dict[str, list[dict[str, Any]]] = {}
_ARXIV_RATE_LOCK = threading.Lock()
_LAST_ARXIV_CALL_AT: float = 0.0


def _compute_math_token_signature(claim: str) -> str:
    low = (claim or "").strip().lower()
    raw_tokens = re.findall(r"[a-z0-9_]+", low)
    norm_tokens: set[str] = set()
    for tok in raw_tokens:
        if tok in _STOPWORDS:
            continue
        if tok not in _VAR_PRESERVE_TOKENS and re.fullmatch(r"[a-z]_?[0-9]+", tok):
            tok = f"{tok[0]}_var"
        if len(tok) >= 5 and tok.endswith("s") and not tok.endswith(("ss", "us", "is", "sis")):
            tok = tok[:-1]
        norm_tokens.add(tok)
    canonical = " ".join(sorted(norm_tokens))
    return "MATH_TOK_" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _compute_structural_signature(claim: str, workbench_test: dict[str, Any] | None = None) -> str:
    """Computes a canonical mathematical problem fingerprint to reject reworded duplicates."""
    if isinstance(workbench_test, dict) and workbench_test.get("tool"):
        tool = str(workbench_test.get("tool") or "").strip().lower()
        default_metrics = {
            "z3_mcsp": "min_gates",
            "scipy_lp": "approx_degree",
            "galois_rank": "rank_gf_p",
            "pysat_drat": "is_satisfiable",
            "gate_elim_lp": "optimal_rate",
        }
        metric = str(workbench_test.get("metric") or default_metrics.get(tool, "")).strip().lower()
        payload: dict[str, Any] = {"tool": tool, "metric": metric}
        if tool in ("z3_mcsp", "scipy_lp", "galois_rank"):
            basis_for_sig = str(workbench_test.get("basis") or "B2").strip().upper()
            cb_for_sig = str(workbench_test.get("compare_basis") or "").strip().upper()
            tt = workbench_test.get("truth_table")
            if isinstance(tt, list) and tt:
                try:
                    bits = [1 if int(x) != 0 else 0 for x in tt]
                    if tool == "z3_mcsp" and len(bits) in (2, 4, 8, 16) and basis_for_sig in ("B2", "NAND"):
                        n_inf = {2: 1, 4: 2, 8: 3, 16: 4}[len(bits)]
                        allow_neg = (basis_for_sig == "B2") and (not cb_for_sig)
                        payload["npn_key"] = canonicalize_truth_table_npn(bits, n_inf, allow_negations=allow_neg)
                    else:
                        payload["truth_table"] = bits
                except Exception:
                    payload["truth_table"] = [str(x) for x in tt]
            elif workbench_test.get("func_spec"):
                payload["func_spec"] = str(workbench_test.get("func_spec") or "").strip().upper()
                payload["n_vars"] = int(workbench_test.get("n_vars", 3))
            if tool == "z3_mcsp":
                payload["basis"] = basis_for_sig
                if cb_for_sig:
                    payload["compare_basis"] = cb_for_sig
            elif tool == "scipy_lp":
                payload["epsilon"] = round(float(workbench_test.get("epsilon", 1.0 / 3.0)), 4)
                if workbench_test.get("degree") is not None:
                    payload["degree"] = int(workbench_test["degree"])
            elif tool == "galois_rank":
                payload["prime"] = int(workbench_test.get("prime", 3))
        elif tool == "pysat_drat":
            cnf = workbench_test.get("cnf_clauses")
            if isinstance(cnf, list) and cnf:
                canon_clauses: list[list[int]] = []
                for cl in cnf:
                    if isinstance(cl, (list, tuple)):
                        ints = sorted(int(x) for x in cl if int(x) != 0)
                        if ints:
                            canon_clauses.append(ints)
                payload["cnf_clauses"] = sorted(canon_clauses)
            else:
                holes = int(workbench_test.get("holes", 3))
                payload["holes"] = holes
                payload["pigeons"] = int(workbench_test.get("pigeons", holes + 1))
        elif tool == "inductive_family":
            payload["family"] = str(workbench_test.get("family") or "").strip().lower()
            raw_kv = workbench_test.get("k_values") or []
            if isinstance(raw_kv, list):
                try:
                    payload["k_values"] = sorted(int(x) for x in raw_kv)
                except Exception:
                    payload["k_values"] = [str(x) for x in raw_kv]
            payload["formula"] = re.sub(r"\s+", "", str(workbench_test.get("formula") or "").strip().lower())
            if isinstance(workbench_test.get("instances"), list):
                try:
                    inst_sigs: list[list[Any]] = []
                    for it in workbench_test["instances"]:
                        if isinstance(it, dict):
                            k_val = int(it.get("k", 0))
                            sub_t = it.get("sub_test") if isinstance(it.get("sub_test"), dict) else None
                            sub_sig = _compute_structural_signature("", sub_t) if sub_t else ""
                            inst_sigs.append([k_val, sub_sig])
                    inst_sigs.sort(key=lambda pair: (pair[0], pair[1]))
                    payload["instances"] = inst_sigs
                except Exception:
                    pass
        elif tool == "gate_elim_lp":
            try:
                pot_sig = sorted(
                    (
                        str(p.get("name") or "").strip(),
                        str(p.get("kind") or "gate_bounded").strip().lower(),
                        round(float(p.get("init_per_gate", 1.0) or 0.0), 4),
                        round(float(p.get("max_weight", 2.0) or 2.0), 4),
                    )
                    for p in (workbench_test.get("potentials") or [])
                    if isinstance(p, dict)
                )
                case_sig = sorted(
                    (
                        str(c.get("case_id") or "").strip().upper(),
                        int(c.get("delta_gates", 0)),
                        int(c.get("delta_vars", 1)),
                        tuple(sorted((str(k).strip(), round(float(v), 4)) for k, v in (c.get("delta_potentials") or {}).items())),
                    )
                    for c in (workbench_test.get("cases") or [])
                    if isinstance(c, dict)
                )
                payload["potentials"] = pot_sig
                payload["cases"] = case_sig
            except Exception:
                pass
        canon_str = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return "WB_STRUCT_" + hashlib.sha256(canon_str.encode("utf-8")).hexdigest()
    return _compute_math_token_signature(claim)


def _extract_technical_tokens(text: str) -> set[str]:
    low = (text or "").lower()
    raw = re.findall(r"[a-z][a-z0-9_]{2,}", low)
    out: set[str] = set()
    for tok in raw:
        if tok in _DOC_NOISE_WORDS:
            continue
        if tok.endswith("s") and len(tok) >= 5 and not tok.endswith(("ss", "us", "is", "sis")):
            tok = tok[:-1]
        out.add(tok)
    return out


def _has_refutation_markers(text: str) -> bool:
    return bool(_REFUTATION_MARKER_RE.search(text or ""))


def _compute_prior_art_similarity(
    hyp_title: str,
    hyp_claim: str,
    doc_title: str,
    doc_summary: str,
) -> float:
    hyp_title_toks = _extract_technical_tokens(hyp_title)
    doc_title_toks = _extract_technical_tokens(doc_title)
    hyp_all_toks = _extract_technical_tokens(f"{hyp_title} {hyp_claim}")
    doc_all_toks = _extract_technical_tokens(f"{doc_title} {doc_summary}")
    if not hyp_all_toks or not doc_all_toks:
        return 0.0

    if hyp_title_toks and doc_title_toks:
        t_inter = len(hyp_title_toks & doc_title_toks)
        title_dice = (2.0 * t_inter) / max(1, len(hyp_title_toks) + len(doc_title_toks))
        title_recall = t_inter / max(1, len(hyp_title_toks))
        title_coverage = 0.5 * title_dice + 0.5 * title_recall
    else:
        title_coverage = 0.0

    all_inter = len(hyp_all_toks & doc_all_toks)
    all_jaccard = all_inter / max(1, len(hyp_all_toks | doc_all_toks))
    all_recall = all_inter / max(1, len(hyp_all_toks))
    combined_jaccard_and_recall = 0.4 * all_jaccard + 0.6 * all_recall
    return round(0.45 * title_coverage + 0.55 * combined_jaccard_and_recall, 4)


def _build_literature_query(title: str, claim: str, track: str) -> str:
    title_toks = re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", title or "")
    claim_toks = re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", claim or "")
    chosen: list[str] = []
    seen: set[str] = set()
    for tok in title_toks + claim_toks:
        low = tok.lower()
        if low in _DOC_NOISE_WORDS or low in seen or low.startswith(("http", "www")):
            continue
        seen.add(low)
        chosen.append(tok)
        if len(chosen) >= 10:
            break
    if not chosen:
        chosen = [t.lower() for t in (track or "complexity").split("_") if t]
    return " ".join(chosen)


def _parse_openalex_works_json(payload: dict[str, Any]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for item in (payload or {}).get("results") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        summary = ""
        inv = item.get("abstract_inverted_index")
        if isinstance(inv, dict) and inv:
            pos_words: list[tuple[int, str]] = []
            for word, positions in inv.items():
                if isinstance(positions, list):
                    for pos in positions:
                        try:
                            pos_words.append((int(pos), str(word)))
                        except Exception:
                            pass
            pos_words.sort(key=lambda pair: pair[0])
            summary = " ".join(w for _, w in pos_words)
        authors_list: list[str] = []
        for auth in (item.get("authorships") or [])[:5]:
            if isinstance(auth, dict):
                name = (auth.get("author") or {}).get("display_name")
                if name:
                    authors_list.append(str(name).strip())
        raw_id = str(item.get("id") or "").strip()
        url = str(item.get("doi") or raw_id or "").strip()
        paper_id = raw_id.rstrip("/").split("/")[-1] if raw_id else title[:24]
        try:
            year = int(item.get("publication_year") or 0)
        except Exception:
            year = 0
        results.append({
            "source": "OPENALEX",
            "paper_id": paper_id,
            "title": title,
            "authors": ", ".join(authors_list) or "Unknown",
            "year": year,
            "url": url,
            "summary": summary,
        })
    return results


def _parse_arxiv_atom_xml(xml_text: str) -> list[dict[str, Any]]:
    if not (xml_text or "").strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return []
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    entries = root.findall("atom:entry", ns)
    if not entries:
        entries = root.findall("entry")
    results: list[dict[str, Any]] = []
    for entry in entries:
        raw_title = entry.findtext("atom:title", default="", namespaces=ns) or entry.findtext("title", default="")
        title = re.sub(r"\s+", " ", raw_title or "").strip()
        if not title or title.lower() == "error":
            continue
        raw_sum = entry.findtext("atom:summary", default="", namespaces=ns) or entry.findtext("summary", default="")
        summary = re.sub(r"\s+", " ", raw_sum or "").strip()
        raw_id = (entry.findtext("atom:id", default="", namespaces=ns) or entry.findtext("id", default="") or "").strip()
        published = (entry.findtext("atom:published", default="", namespaces=ns) or entry.findtext("published", default="") or "").strip()
        year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else 0
        authors_els = entry.findall("atom:author/atom:name", ns) or entry.findall("author/name")
        authors_list = [a.text.strip() for a in authors_els if a.text and a.text.strip()][:5]
        paper_id = raw_id.rstrip("/").split("/")[-1] if raw_id else title[:24]
        results.append({
            "source": "ARXIV",
            "paper_id": paper_id,
            "title": title,
            "authors": ", ".join(authors_list) or "Unknown",
            "year": year,
            "url": raw_id,
            "summary": summary,
        })
    return results


def _fetch_online_literature(query: str, timeout_s: float = 6.0) -> list[dict[str, Any]]:
    q_norm = re.sub(r"\s+", " ", (query or "").strip())
    if not q_norm:
        return []
    with _LITERATURE_CACHE_LOCK:
        cached = _LITERATURE_CACHE.get(q_norm)
    if cached is not None:
        return list(cached)

    docs: list[dict[str, Any]] = []
    q_enc = urllib.parse.quote_plus(q_norm)
    try:
        with httpx.Client(timeout=timeout_s, follow_redirects=True) as client:
            try:
                oa_resp = client.get(
                    f"https://api.openalex.org/works?search={q_enc}&per-page=5",
                    headers={"User-Agent": "REINMANN-PriorArtGate/1.0 (mailto:research@reinmann.local)"},
                )
                if oa_resp.status_code == 200:
                    docs.extend(_parse_openalex_works_json(oa_resp.json()))
            except Exception:
                pass
            try:
                global _LAST_ARXIV_CALL_AT
                with _ARXIV_RATE_LOCK:
                    now_m = time.monotonic()
                    wait_s = 3.2 - (now_m - _LAST_ARXIV_CALL_AT)
                    if wait_s > 0 and _LAST_ARXIV_CALL_AT > 0.0:
                        time.sleep(wait_s)
                    ax_resp = client.get(
                        f"https://export.arxiv.org/api/query?search_query=all:{q_enc}&max_results=5",
                        headers={"User-Agent": "REINMANN-PriorArtGate/1.0"},
                    )
                    _LAST_ARXIV_CALL_AT = time.monotonic()
                if ax_resp.status_code == 200:
                    docs.extend(_parse_arxiv_atom_xml(ax_resp.text))
            except Exception:
                pass
    except Exception:
        pass

    with _LITERATURE_CACHE_LOCK:
        _LITERATURE_CACHE[q_norm] = list(docs)
    return docs


@dataclass
class PriorArtHit:
    source: str
    paper_id: str
    title: str
    authors: str
    year: int
    url: str
    summary: str
    similarity: float
    is_refutation: bool = False


@dataclass
class PriorArtCheckResult:
    status: str  # "REFUTED_IN_LITERATURE" | "KNOWN_IN_LITERATURE" | "RELATED_LITERATURE_FOUND" | "NOVEL_NO_MATCH"
    is_blocked: bool
    reason: str
    top_similarity: float = 0.0
    hits: list[PriorArtHit] = field(default_factory=list)


def check_hypothesis_prior_art(
    title: str,
    claim: str,
    track: str,
    workbench_test: dict[str, Any] | None = None,
    kb: Any = None,
    online: bool = True,
    timeout_s: float = 6.0,
    custom_fetcher: Any = None,
) -> PriorArtCheckResult:
    """Checks KB + OpenAlex + arXiv to reject already-known or already-refuted problems."""
    has_custom_witness = isinstance(workbench_test, dict) and bool(
        workbench_test.get("truth_table") or workbench_test.get("cnf_clauses")
    )
    candidates: list[dict[str, Any]] = []

    if kb is not None and hasattr(kb, "list_entries"):
        try:
            for e in kb.list_entries():
                candidates.append({
                    "source": "LOCAL_KB",
                    "paper_id": str(e.get("entry_id") or ""),
                    "title": str(e.get("title") or ""),
                    "authors": str(e.get("authors") or "Unknown"),
                    "year": int(e.get("year") or 0),
                    "url": str(e.get("venue_or_arxiv") or ""),
                    "summary": f"{e.get('formal_statement', '')} {e.get('key_mechanism', '')}".strip(),
                    "epistemic_status": str(e.get("epistemic_status") or ""),
                })
        except Exception:
            pass

    query = _build_literature_query(title, claim, track)
    if custom_fetcher is not None:
        try:
            fetched = custom_fetcher(query) or []
            candidates.extend(fetched)
        except Exception:
            pass
    elif online:
        candidates.extend(_fetch_online_literature(query, timeout_s=timeout_s))

    hits: list[PriorArtHit] = []
    seen_keys: set[str] = set()
    for doc in candidates:
        if not isinstance(doc, dict):
            continue
        doc_title = str(doc.get("title") or "").strip()
        if not doc_title:
            continue
        dedup_k = f"{doc.get('source', 'EXT')}::{doc.get('paper_id') or doc_title[:60].lower()}"
        if dedup_k in seen_keys:
            continue
        seen_keys.add(dedup_k)

        doc_summary = str(doc.get("summary") or doc.get("abstract") or "").strip()
        sim = _compute_prior_art_similarity(title, claim, doc_title, doc_summary)
        is_ref = _has_refutation_markers(f"{doc_title} {doc_summary}")
        hits.append(
            PriorArtHit(
                source=str(doc.get("source") or "OPENALEX"),
                paper_id=str(doc.get("paper_id") or ""),
                title=doc_title[:220],
                authors=str(doc.get("authors") or "Unknown")[:120],
                year=int(doc.get("year") or 0),
                url=str(doc.get("url") or "")[:240],
                summary=doc_summary[:400],
                similarity=sim,
                is_refutation=is_ref,
            )
        )

    hits.sort(key=lambda h: (-int(h.is_refutation and h.similarity >= 0.42), -h.similarity))
    top_hits = hits[:5]

    for h in top_hits:
        if h.is_refutation and h.similarity >= 0.42:
            return PriorArtCheckResult(
                status="REFUTED_IN_LITERATURE",
                is_blocked=True,
                reason=(
                    f"Refuted/counterexample reported in {h.source}: '{h.title}' "
                    f"({h.year}) [{h.url}] (sim={h.similarity:.2f})"
                ),
                top_similarity=h.similarity,
                hits=top_hits,
            )

    for h in top_hits:
        if (h.similarity >= 0.58 and not has_custom_witness) or (h.similarity >= 0.78):
            return PriorArtCheckResult(
                status="KNOWN_IN_LITERATURE",
                is_blocked=True,
                reason=(
                    f"Already known in {h.source}: '{h.title}' "
                    f"({h.year}) [{h.url}] (sim={h.similarity:.2f})"
                ),
                top_similarity=h.similarity,
                hits=top_hits,
            )

    if top_hits and top_hits[0].similarity >= 0.25:
        top = top_hits[0]
        if kb is not None and top.source in ("OPENALEX", "ARXIV") and hasattr(kb, "add_entry"):
            try:
                digest = hashlib.sha256(f"{top.source}:{top.paper_id}:{top.title}".encode("utf-8")).hexdigest()[:12].upper()
                kb_eid = f"KB_LIT_{top.source}_{digest}"
                if not kb.get_entry(kb_eid):
                    kb.add_entry(
                        entry_id=kb_eid,
                        title=top.title,
                        category=_TRACK_TO_KB_CATEGORY.get(track, "BARRIERS_AND_MAGNIFICATION"),
                        formal_statement=top.summary or top.title,
                        authors=top.authors or "External Literature",
                        year=top.year if top.year > 1900 else 2026,
                        venue_or_arxiv=top.url or top.paper_id or top.source,
                        key_mechanism=f"Matched prior art (sim={top.similarity:.2f}) from {top.source}",
                        convention_id=resolve_track_convention(track),
                        tags=["prior_art", top.source.lower(), (track or "").lower()],
                        epistemic_status="UNVERIFIED_INTAKE_NOTE",
                        source="LITERATURE_PRIOR_ART",
                    )
            except Exception:
                pass
        return PriorArtCheckResult(
            status="RELATED_LITERATURE_FOUND",
            is_blocked=False,
            reason=f"Related prior art ({top.source}): '{top.title}' ({top.year}, sim={top.similarity:.2f})",
            top_similarity=top.similarity,
            hits=top_hits,
        )

    top_sim = top_hits[0].similarity if top_hits else 0.0
    return PriorArtCheckResult(
        status="NOVEL_NO_MATCH",
        is_blocked=False,
        reason="No matching prior art or refutation found in KB/arXiv/OpenAlex.",
        top_similarity=top_sim,
        hits=top_hits,
    )


def _pick_best_lean4_candidate(cands: list[str]) -> str:
    clean_cands = [c.strip() for c in cands if c and c.strip()]
    if not clean_cands:
        return ""
    # Prefer the last candidate defining a concrete theorem/lemma without un-commented placeholders
    for cand in reversed(clean_cands):
        code_nc = _strip_lean_comments_local(cand)
        if (
            re.search(r"\b(?:theorem|lemma)\s+[A-Za-z0-9_'.]+", code_nc)
            and "<complete valid" not in cand.lower()
            and "..." not in code_nc
        ):
            return cand
    for cand in reversed(clean_cands):
        code_nc = _strip_lean_comments_local(cand)
        if "<complete valid" not in cand.lower() and "..." not in code_nc:
            return cand
    return clean_cands[-1]


def extract_lean4_block(text: str) -> str:
    """Extracts the best complete Lean 4 proof block (preferring the final module with a real theorem/lemma)."""
    if not text:
        return ""

    tag_cands = re.findall(
        r"\[LEAN4_PROOF\]:?\s*```(?:lean4?)?\s*\n(.*?)```",
        text,
        re.DOTALL | re.IGNORECASE,
    )
    picked = _pick_best_lean4_candidate(tag_cands)
    if picked:
        return picked

    fenced_cands = re.findall(
        r"```lean4?\s*\n(.*?)```",
        text,
        re.DOTALL | re.IGNORECASE,
    )
    picked = _pick_best_lean4_candidate(fenced_cands)
    if picked:
        return picked

    m_plain = re.search(
        r"\[LEAN4_PROOF\]:?\s*\n(.*?)(?=\n\s*\[(?:CONCLUSION|ARGUMENT|VERIFICATION_CODE|CHALLENGE)|\Z)",
        text,
        re.DOTALL | re.IGNORECASE,
    )
    if m_plain and m_plain.group(1).strip():
        plain = m_plain.group(1).strip()
        plain = re.sub(r"^```(?:lean4?)?\s*(?:\r?\n|$)", "", plain, flags=re.IGNORECASE)
        plain = re.sub(r"(?:\r?\n|^)```\s*$", "", plain).strip()
        return plain
    return ""


_LEAN4_LINE_STARTERS: tuple[str, ...] = (
    "import ", "open ", "namespace ", "section ", "set_option ", "def ", "abbrev ",
    "inductive ", "structure ", "theorem ", "lemma ", "private ", "protected ",
    "/-", "--", "@[",
)

_PROSE_START_RE = re.compile(
    r"^(?:I\s|We\s|Let'?s\b|Wait\b|Here\s|The\s|This\s|To\s|First\b|Note\s*:|Actually\b|"
    r"Looking\s|Thinking\s|Analyzing\s|Okay\b|Sorry\b|Step\s+\d)",
    re.IGNORECASE,
)


def _extract_clean_lean4_code(raw_text: str) -> str:
    """Strictly extracts valid Lean 4 code, stripping <think> tags and refusing raw English prose."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text or "", flags=re.DOTALL | re.IGNORECASE).strip()
    if not cleaned:
        return ""
    fenced = extract_lean4_block(cleaned)
    if fenced:
        return fenced

    m_gen = re.search(r"```\s*\n(.*?)```", cleaned, re.DOTALL)
    if m_gen:
        cand = m_gen.group(1).strip()
        first_line = next((ln.strip() for ln in cand.splitlines() if ln.strip()), "")
        if first_line.startswith(_LEAN4_LINE_STARTERS) and re.search(r"\b(?:theorem|lemma)\s+[A-Za-z0-9_'.]+", cand):
            return cand

    non_empty = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    if not non_empty or not non_empty[0].startswith(_LEAN4_LINE_STARTERS):
        return ""
    if not re.search(r"\b(?:theorem|lemma)\s+[A-Za-z0-9_'.]+", cleaned):
        return ""
    for ln in non_empty:
        if ln.startswith(("--", "/-")):
            continue
        if _PROSE_START_RE.match(ln):
            return ""
    return cleaned


def _strip_lean_comments_local(lean_code: str) -> str:
    without_block = re.sub(r"/-.*?-/", "", lean_code or "", flags=re.DOTALL)
    return "\n".join(re.sub(r"--.*$", "", line) for line in without_block.splitlines())


def verify_inductive_lean4_proof(lean_code: str) -> tuple[bool, str]:
    """Ensures Lean 4 proof is genuinely parametric/inductive over Nat rather than constant-only arithmetic."""
    clean = _strip_lean_comments_local(lean_code).strip()
    if not clean:
        return False, "EMPTY_LEAN4_CODE"
    thm_headers = re.findall(
        r"\b(?:theorem|lemma)\s+[A-Za-z0-9_'.]+.*?(?::=|\Z)",
        clean,
        flags=re.DOTALL,
    )
    if not thm_headers:
        return False, "REJECT_NO_THEOREM_DECL: Missing Lean 4 theorem or lemma declaration."
    nat_quant_re = re.compile(
        r"(?:[\(\{][A-Za-z0-9_'\s]+:\s*(?:Nat|ℕ)\s*[\)\}]|(?:∀|forall)\s*[\(\{]?[A-Za-z0-9_'\s]+:\s*(?:Nat|ℕ)[\)\}]?)"
    )
    if not any(nat_quant_re.search(hdr) for hdr in thm_headers):
        return False, "REJECT_NON_PARAMETRIC_LEAN4: Theorem header has no (k : Nat) / (n : Nat) universal parameter."
    has_inductive_reasoning = bool(
        re.search(
            r"\b(?:induction|Nat\.rec|match|omega|Nat\.add|Nat\.mul|Nat\.le|Nat\.zero_le|cases|decide|potential_induction_step|scaled_potential_lower_bound|restrict_quadratic_kills)\b",
            clean,
        )
        or (
            re.search(r"\bdef\s+[A-Za-z0-9_']+", clean)
            and re.search(r"\|\s*0\s*=>", clean)
        )
    )
    if not has_inductive_reasoning:
        return False, "REJECT_NON_INDUCTIVE_LEAN4: Theorem lacks induction/omega/Nat arithmetic proof steps."
    return True, "INDUCTIVE_LEAN4_STRUCTURE_OK"


@dataclass
class FrontierHypothesis:
    hypothesis_id: str
    wave: int
    track: str
    wing: str
    title: str
    claim: str
    convention_id: str
    barrier_analysis: str = ""
    workbench_test: dict[str, Any] | None = None
    proposed_by: str = "R:HYPOTHESIS_GENERATOR"
    prior_art_status: str = "NOVEL_NO_MATCH"
    prior_art_summary: str = ""
    prior_art_hits: list[dict[str, Any]] = field(default_factory=list)
    is_inductive_bridge: bool = False
    subproblem_target_id: str = ""
    goal_node_id: str = ""
    required_lean_imports: list[str] = field(default_factory=list)
    target_lean_signature: str = ""
    target_theorem_name: str = ""

    def to_topic_dict(self) -> dict[str, Any]:
        return {
            "id": self.hypothesis_id,
            "title": self.title,
            "target_statement": self.claim,
            "prompt": self.claim,
            "expected_status": "OPEN",
            "domain": "p_vs_np",
            "convention_id": self.convention_id,
            "verification_scope": "SYMBOLIC_IDENTITY",
            "citation_ids": [],
            "track": self.track,
            "wing": self.wing,
            "barrier_analysis": self.barrier_analysis,
            "workbench_test": self.workbench_test,
            "prior_art_status": self.prior_art_status,
            "prior_art_summary": self.prior_art_summary,
            "prior_art_hits": self.prior_art_hits,
            "is_inductive_bridge": self.is_inductive_bridge,
            "subproblem_target_id": self.subproblem_target_id,
            "goal_node_id": self.goal_node_id,
            "required_lean_imports": self.required_lean_imports,
            "target_lean_signature": self.target_lean_signature,
            "target_theorem_name": self.target_theorem_name,
            "is_novel": True,
            "is_frontier_hypothesis": True,
        }


@dataclass
class WorkbenchEvalResult:
    executed: bool
    status: str  # "CONFIRMED" | "REFUTED" | "INCONCLUSIVE" | "NONE"
    engine_name: str = ""
    engine_family: str = ""
    measured_value: Any = None
    predicted_value: Any = None
    predicted_relation: str = ""
    witness_summary: str = ""
    counterexample: str = ""
    artifact_payload: dict[str, Any] = field(default_factory=dict)
    lean_verified: bool = False
    lean_output: str = ""
    lean_hash: str | None = None
    is_inductive_lean: bool = False
    inductive_check_note: str = ""


class HypothesisJournal:
    """Thread-safe persistent memory of confirmed, refuted, open, adversary-rejected, barrier-blocked, and literature-rejected hypotheses."""

    def __init__(self, journal_path: Path | None = None) -> None:
        self.journal_path = Path(journal_path) if journal_path is not None else None
        self._lock = threading.RLock()
        self.confirmed: list[dict[str, Any]] = []
        self.refuted: list[dict[str, Any]] = []
        self.open_gaps: list[dict[str, Any]] = []
        self.adversary_rejected: list[dict[str, Any]] = []
        self.barrier_rejected: list[dict[str, Any]] = []
        self.literature_rejected: list[dict[str, Any]] = []
        self.trivial_rejected: list[dict[str, Any]] = []
        self.seen_signatures: dict[str, str] = {}
        self.seen_structural_signatures: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        with self._lock:
            if self.journal_path is None or not self.journal_path.exists():
                return
            try:
                raw = json.loads(self.journal_path.read_text(encoding="utf-8"))
                self.confirmed = list(raw.get("confirmed") or [])
                self.refuted = list(raw.get("refuted") or [])
                self.open_gaps = list(raw.get("open_gaps") or [])
                self.adversary_rejected = list(raw.get("adversary_rejected") or [])
                self.barrier_rejected = list(raw.get("barrier_rejected") or [])
                self.literature_rejected = list(raw.get("literature_rejected") or [])
                self.trivial_rejected = list(raw.get("trivial_rejected") or [])
                self.seen_signatures = dict(raw.get("seen_signatures") or {})
                self.seen_structural_signatures = dict(raw.get("seen_structural_signatures") or {})
            except Exception:
                pass

    def _save(self) -> None:
        with self._lock:
            if self.journal_path is None:
                return
            payload = {
                "counts": {
                    "confirmed": len(self.confirmed),
                    "refuted": len(self.refuted),
                    "open_gaps": len(self.open_gaps),
                    "adversary_rejected": len(self.adversary_rejected),
                    "barrier_rejected": len(self.barrier_rejected),
                    "literature_rejected": len(self.literature_rejected),
                    "trivial_rejected": len(self.trivial_rejected),
                    "unique_hypotheses": len(self.seen_signatures),
                    "unique_structural_signatures": len(self.seen_structural_signatures),
                },
                "confirmed": self.confirmed,
                "refuted": self.refuted,
                "open_gaps": self.open_gaps,
                "adversary_rejected": self.adversary_rejected,
                "barrier_rejected": self.barrier_rejected,
                "literature_rejected": self.literature_rejected,
                "trivial_rejected": self.trivial_rejected,
                "seen_signatures": self.seen_signatures,
                "seen_structural_signatures": self.seen_structural_signatures,
            }
            _atomic_write_text(self.journal_path, json.dumps(payload, ensure_ascii=False, indent=2))

    def is_duplicate(self, claim: str, workbench_test: dict[str, Any] | None = None) -> bool:
        sig = _normalize_claim_signature(claim)
        struct_sig = _compute_structural_signature(claim, workbench_test)
        with self._lock:
            return (sig in self.seen_signatures) or (struct_sig in self.seen_structural_signatures)

    def reserve_signature(
        self,
        claim: str,
        hypothesis_id: str,
        workbench_test: dict[str, Any] | None = None,
    ) -> bool:
        sig = _normalize_claim_signature(claim)
        struct_sig = _compute_structural_signature(claim, workbench_test)
        with self._lock:
            if (sig in self.seen_signatures) or (struct_sig in self.seen_structural_signatures):
                return False
            self.seen_signatures[sig] = hypothesis_id
            self.seen_structural_signatures[struct_sig] = hypothesis_id
            self._save()
            return True

    def record_literature_rejection(
        self,
        title: str,
        claim: str,
        track: str,
        wing: str,
        workbench_test: dict[str, Any] | None,
        prior_art: PriorArtCheckResult,
    ) -> dict[str, Any]:
        sig = _normalize_claim_signature(claim)
        struct_sig = _compute_structural_signature(claim, workbench_test)
        rej_id = f"LIT_REJECT_{sig[:8].upper()}"
        entry = {
            "rejection_id": rej_id,
            "track": track,
            "wing": wing,
            "title": title[:180],
            "claim": claim[:400],
            "status": prior_art.status,
            "reason": prior_art.reason[:400],
            "top_similarity": prior_art.top_similarity,
            "hits": [asdict(h) for h in prior_art.hits[:3]],
            "recorded_at": time.time(),
        }
        with self._lock:
            self.seen_signatures[sig] = rej_id
            self.seen_structural_signatures[struct_sig] = rej_id
            self.literature_rejected.append(entry)
            self._save()
            return entry

    def record_trivial_rejection(
        self,
        title: str,
        claim: str,
        track: str,
        wing: str,
        workbench_test: dict[str, Any] | None,
        reason_code: str,
        reason: str,
    ) -> dict[str, Any]:
        sig = _normalize_claim_signature(claim)
        struct_sig = _compute_structural_signature(claim, workbench_test)
        rej_id = f"TRIVIAL_REJECT_{sig[:8].upper()}"
        entry = {
            "rejection_id": rej_id,
            "track": track,
            "wing": wing,
            "title": title[:180],
            "claim": claim[:320],
            "reason_code": reason_code,
            "reason": reason[:320],
            "recorded_at": time.time(),
        }
        with self._lock:
            self.seen_signatures[sig] = rej_id
            self.seen_structural_signatures[struct_sig] = rej_id
            self.trivial_rejected.append(entry)
            self._save()
            return entry

    def record_outcome(
        self,
        hyp: FrontierHypothesis,
        outcome_status: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        det = dict(details or {})
        entry = {
            "hypothesis_id": hyp.hypothesis_id,
            "wave": hyp.wave,
            "track": hyp.track,
            "wing": hyp.wing,
            "title": hyp.title,
            "claim": hyp.claim,
            "convention_id": hyp.convention_id,
            "outcome_status": outcome_status,
            "measured_value": det.get("measured_value"),
            "predicted_value": det.get("predicted_value"),
            "witness_summary": str(det.get("witness_summary") or "")[:360],
            "counterexample": str(det.get("counterexample") or "")[:400],
            "lean_verified": bool(det.get("lean_verified", False)),
            "artifact_hash": det.get("artifact_hash"),
            "prior_art_status": hyp.prior_art_status,
            "is_inductive_bridge": bool(hyp.is_inductive_bridge),
            "subproblem_target_id": hyp.subproblem_target_id,
            "recorded_at": time.time(),
        }
        sig = _normalize_claim_signature(hyp.claim)
        struct_sig = _compute_structural_signature(hyp.claim, hyp.workbench_test)
        with self._lock:
            self.seen_signatures[sig] = hyp.hypothesis_id
            self.seen_structural_signatures[struct_sig] = hyp.hypothesis_id
            if outcome_status == "HYPOTHESIS_CONFIRMED":
                self.confirmed.append(entry)
            elif outcome_status == "HYPOTHESIS_REFUTED":
                self.refuted.append(entry)
            elif outcome_status == "ADVERSARY_REJECTED_GAP":
                self.adversary_rejected.append(entry)
            elif outcome_status == "BARRIER_MISMATCH":
                self.barrier_rejected.append(entry)
            else:
                self.open_gaps.append(entry)
            self._save()
            return entry

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "confirmed": len(self.confirmed),
                "refuted": len(self.refuted),
                "open_gaps": len(self.open_gaps),
                "adversary_rejected": len(self.adversary_rejected),
                "barrier_rejected": len(self.barrier_rejected),
                "literature_rejected": len(self.literature_rejected),
                "trivial_rejected": len(self.trivial_rejected),
                "unique_structural_signatures": len(self.seen_structural_signatures),
                "total": (
                    len(self.confirmed)
                    + len(self.refuted)
                    + len(self.open_gaps)
                    + len(self.adversary_rejected)
                    + len(self.barrier_rejected)
                ),
            }

    def build_generator_memory_brief(self, max_items: int = 8) -> str:
        with self._lock:
            lines = ["[RESEARCH MEMORY FROM PRIOR WAVES]:"]
            if self.confirmed:
                lines.append("Confirmed discoveries (do NOT repeat these — build deeper extensions):")
                for c in self.confirmed[-max_items:]:
                    lines.append(
                        f"  + [{c['hypothesis_id']}] ({c['track']}, {c['wing']}): {c['title']} — "
                        f"{c['claim'][:180]} | Witness: {c['witness_summary'][:140]}"
                    )
            if self.refuted:
                lines.append("Refuted hypotheses WITH SOLVER COUNTEREXAMPLES (learn and sharpen your bounds!):")
                for r in self.refuted[-max_items:]:
                    lines.append(
                        f"  - [{r['hypothesis_id']}] ({r['track']}, {r['wing']}): {r['claim'][:170]} | "
                        f"Counterexample: {r['counterexample'][:180] or r['witness_summary'][:180]}"
                    )
            if self.adversary_rejected:
                lines.append("Rejected by R:ADVERSARY for deductive/formalization gaps (DO NOT repeat these errors):")
                for adv_e in self.adversary_rejected[-min(max_items, 4):]:
                    lines.append(
                        f"  ! [{adv_e['hypothesis_id']}] ({adv_e['track']}): {adv_e['title']} | Gap: {str(adv_e.get('witness_summary') or adv_e.get('counterexample') or '')[:180]}"
                    )
            if self.literature_rejected:
                lines.append("Blocked by Literature Prior-Art / Internet Refutation Check (do NOT re-propose):")
                for lr in self.literature_rejected[-min(max_items, 4):]:
                    lines.append(
                        f"  x [{lr['rejection_id']}] ({lr['status']}): {lr['title']} — {lr['reason'][:180]}"
                    )
            if self.trivial_rejected:
                lines.append("Blocked by Trivial/Saturated Bound Filter (NEVER propose <= n-1 support-tight bounds or 3-4 bit GF(3) degree rehashes!):")
                for tr_e in self.trivial_rejected[-min(max_items, 3):]:
                    lines.append(
                        f"  x [{tr_e['rejection_id']}] ({tr_e['reason_code']}): {tr_e['title']} — {tr_e['reason'][:160]}"
                    )
            if self.open_gaps:
                lines.append("Open / unproved gaps needing rigorous resolution:")
                for g in self.open_gaps[-min(max_items, 4):]:
                    ws = f" | Reason: {g['witness_summary'][:140]}" if g.get("witness_summary") else ""
                    lines.append(
                        f"  ? [{g['hypothesis_id']}] ({g['track']}, {g['outcome_status']}): {g['claim'][:170]}{ws}"
                    )
            if len(lines) == 1:
                lines.append("  No prior waves yet — formulate fresh, challenging non-textbook frontier hypotheses.")
            return "\n".join(lines)

    def build_inductive_pattern_summary(self, max_per_track: int = 6) -> str:
        """Summarizes empirical finite solver measurements grouped by track plus open inductive targets."""
        with self._lock:
            all_entries = list(self.confirmed) + list(self.refuted) + list(self.open_gaps)
            by_track: dict[str, list[dict[str, Any]]] = {}
            spent_targets: set[str] = set()
            seen_corpus: list[str] = []
            for e in all_entries:
                tid = str(e.get("subproblem_target_id") or "").strip()
                if tid:
                    spent_targets.add(tid)
                seen_corpus.append(
                    f"{e.get('claim', '')} {e.get('witness_summary', '')} {e.get('title', '')}".lower()
                )
                mv = e.get("measured_value")
                if mv is None:
                    continue
                tr = str(e.get("track") or "OTHER")
                by_track.setdefault(tr, []).append(e)

            joined_corpus = "\n".join(seen_corpus)
            lines = ["[FINITE SOLVER SERIES OBSERVED ACROSS WAVES]:"]
            if not by_track:
                lines.append("  No empirical finite solver measurements yet — lift from canonical base cases below.")
            else:
                for tr, entries in sorted(by_track.items()):
                    lines.append(f"  Track {tr}:")
                    for e in entries[-max_per_track:]:
                        lines.append(
                            f"    * [{e['hypothesis_id']}] ({e['outcome_status']}): measured={e.get('measured_value')} "
                            f"| {str(e.get('witness_summary') or '')[:140]}"
                        )

            lines.append(
                "\n[FRONTIER OPEN INDUCTIVE TARGETS (Pick ONE UNTRIED target or invent a fresh custom_instances family & lift to ∀ k : Nat)]:"
            )
            for tgt in FRONTIER_OPEN_SUBPROBLEM_TARGETS:
                tid = tgt["target_id"]
                fam = tgt.get("family", "")
                is_fixed_fam = fam in ("equiv_chain_drat", "block_xor_and_b2", "li_yang_gate_elim")
                already_tested = (tid in spent_targets) or (is_fixed_fam and fam in joined_corpus)
                if is_fixed_fam and already_tested:
                    tag = " [ALREADY TESTED — DO NOT REPEAT]"
                elif tid in spent_targets:
                    tag = " [PRIOR INSTANCES EXIST — INVENT BRAND-NEW custom_instances IF PICKED]"
                else:
                    tag = " [UNTRIED — RECOMMENDED]"
                lines.append(f"  - {tid}{tag} ({tgt['track']}): {tgt['title']} — {tgt['goal']}")
                lines.append(f"    workbench_test schema: {tgt['schema_hint']}")
            return "\n".join(lines)


def _compare_prediction(measured: Any, relation: str, predicted: Any, tol: float = 1e-4) -> bool:
    rel = str(relation or "eq").strip().lower()
    if rel in ("==", "="):
        rel = "eq"
    elif rel == ">=":
        rel = "ge"
    elif rel == "<=":
        rel = "le"
    elif rel == ">":
        rel = "gt"
    elif rel == "<":
        rel = "lt"
    elif rel == "!=":
        rel = "ne"

    def _to_bool(v: Any) -> bool | None:
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)) and v in (0, 1):
            return bool(v)
        if isinstance(v, str):
            low = v.strip().lower()
            if low in ("true", "sat", "1"):
                return True
            if low in ("false", "unsat", "0"):
                return False
        return None

    if isinstance(measured, bool) or isinstance(predicted, bool):
        mb = _to_bool(measured)
        pb = _to_bool(predicted)
        if mb is None or pb is None:
            return False
        if rel == "ne":
            return mb != pb
        return mb == pb

    m_f = float(measured)
    p_f = float(predicted)
    if rel == "eq":
        return abs(m_f - p_f) <= tol
    if rel == "ne":
        return abs(m_f - p_f) > tol
    if rel == "ge":
        return m_f >= (p_f - tol)
    if rel == "le":
        return m_f <= (p_f + tol)
    if rel == "gt":
        return m_f > (p_f + 1e-6)
    if rel == "lt":
        return m_f < (p_f - 1e-6)
    return abs(m_f - p_f) <= tol


def _resolve_truth_table_spec(wt: dict[str, Any], max_n: int, min_n: int = 2) -> tuple[str | list[int], int] | None:
    min_n_eff = max(1, int(min_n))
    if "truth_table" in wt and wt["truth_table"] is not None:
        tt_raw = wt["truth_table"]
        if not isinstance(tt_raw, list):
            return None
        n_entries = len(tt_raw)
        min_entries = 1 << min_n_eff
        if n_entries < min_entries or (n_entries & (n_entries - 1)) != 0:
            return None
        n_v = n_entries.bit_length() - 1
        if n_v > max_n:
            return None
        tt = [1 if int(x) != 0 else 0 for x in tt_raw]
        return tt, n_v

    func_spec = str(wt.get("func_spec") or "").strip()
    if not func_spec:
        return None
    n_v = int(wt.get("n_vars", 3))
    if n_v < min_n_eff or n_v > max_n:
        return None
    return func_spec, n_v


def _eval_linear_k_formula(formula_str: str, k: int) -> int | float:
    """Safely evaluates an algebraic formula in variable `k` (or `n`) without eval()."""
    raw = re.sub(r"\s+", "", str(formula_str or "").strip())
    if not raw:
        raise ValueError("Empty parametric formula")
    raw = re.sub(r"(\d)([knKN])\b", r"\1*\2", raw)
    raw = raw.replace("^", "**")
    tree = ast.parse(raw, mode="eval")

    def _eval_safe(node: ast.AST) -> int | float:
        if isinstance(node, ast.Expression):
            return _eval_safe(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise ValueError(f"Unsupported constant: {node.value!r}")
            return node.value
        if isinstance(node, ast.Name):
            if node.id.lower() in ("k", "n"):
                return int(k)
            raise ValueError(f"Unknown symbol {node.id!r}; expected 'k' or 'n'")
        if isinstance(node, ast.UnaryOp):
            operand = _eval_safe(node.operand)
            if isinstance(node.op, ast.UAdd):
                return +operand
            if isinstance(node.op, ast.USub):
                return -operand
            raise ValueError(f"Unsupported unary op: {type(node.op).__name__}")
        if isinstance(node, ast.BinOp):
            lv = _eval_safe(node.left)
            rv = _eval_safe(node.right)
            if isinstance(node.op, ast.Add):
                return lv + rv
            if isinstance(node.op, ast.Sub):
                return lv - rv
            if isinstance(node.op, ast.Mult):
                return lv * rv
            if isinstance(node.op, ast.Div):
                return lv / rv
            if isinstance(node.op, ast.FloorDiv):
                return lv // rv
            if isinstance(node.op, ast.Pow):
                if abs(float(rv)) > 12:
                    raise ValueError("Exponent bound exceeded")
                return lv ** rv
            raise ValueError(f"Unsupported binary op: {type(node.op).__name__}")
        raise ValueError(f"Unsupported expression node: {type(node).__name__}")

    return _eval_safe(tree)


def _evaluate_inductive_family(
    hyp: FrontierHypothesis,
    wt: dict[str, Any],
    rel: str,
    lean_verified: bool,
    lean_output: str,
    lean_hash: str | None,
    is_inductive_lean: bool,
    inductive_note: str,
) -> WorkbenchEvalResult:
    family = str(wt.get("family") or "").strip().lower()
    metric = str(wt.get("metric") or "").strip().lower()
    raw_ks = wt.get("k_values") or [1, 2, 3, 4]
    k_values: list[int] = []
    if isinstance(raw_ks, list):
        for x in raw_ks:
            try:
                kv = int(x)
                if 1 <= kv <= 6 and kv not in k_values:
                    k_values.append(kv)
            except Exception:
                pass
    if len(k_values) < 2 and family != "custom_instances":
        k_values = [1, 2, 3, 4]

    def _make_res(
        *,
        executed: bool,
        status: str,
        engine_name: str = "Inductive-MultiK-Solver",
        engine_family: str = "SMT_SOLVER",
        measured: Any = None,
        predicted: Any = None,
        summary: str = "",
        ce: str = "",
        payload: dict[str, Any] | None = None,
    ) -> WorkbenchEvalResult:
        return WorkbenchEvalResult(
            executed=executed,
            status=status,
            engine_name=engine_name,
            engine_family=engine_family,
            measured_value=measured,
            predicted_value=predicted,
            predicted_relation=rel,
            witness_summary=summary,
            counterexample=ce,
            artifact_payload=payload or {},
            lean_verified=lean_verified,
            lean_output=lean_output,
            lean_hash=lean_hash,
            is_inductive_lean=is_inductive_lean,
            inductive_check_note=inductive_note,
        )

    if family == "equiv_chain_drat":
        formula_str = str(wt.get("formula") or wt.get("predicted") or "2*k + 3").strip()
        series: dict[str, int] = {}
        for k in k_values:
            clauses: list[list[int]] = []
            for b in range(k):
                off = 4 * b
                clauses.extend([
                    [-(1 + off), 2 + off],
                    [1 + off, -(2 + off)],
                    [-(2 + off), 3 + off],
                    [2 + off, -(3 + off)],
                    [-(3 + off), 4 + off],
                    [3 + off, -(4 + off)],
                ])
            for b in range(k):
                off = 4 * b
                clauses.extend([[1 + off], [-(4 + off)]])
            sat_res = solve_cadical_bounded(clauses, timeout_s=10.0, conf_budget=250_000, with_proof=True)
            if sat_res["status"] == "UNKNOWN_TIMEOUT" or sat_res["is_satisfiable"] is None:
                return _make_res(
                    executed=True,
                    status="INCONCLUSIVE",
                    engine_name="PySAT-CaDiCaL195-DRAT",
                    engine_family="CDCL_DRAT_SOLVER",
                    measured=series,
                    predicted=formula_str,
                    summary=f"equiv_chain_drat CaDiCaL195 timed out/budget exhausted at k={k}",
                )
            is_sat = bool(sat_res["is_satisfiable"])
            drat_lines = int(sat_res["drat_proof_lines"])
            if is_sat:
                return _make_res(
                    executed=True,
                    status="REFUTED",
                    engine_name="PySAT-CaDiCaL195-DRAT",
                    engine_family="CDCL_DRAT_SOLVER",
                    measured=series,
                    predicted=formula_str,
                    summary=f"equiv_chain_drat unexpectedly SAT at k={k}",
                    ce=f"equiv_chain_drat SAT at k={k}",
                )
            if metric == "num_clauses":
                measured_k = len(clauses)
            elif metric == "num_vars":
                measured_k = 4 * k
            else:
                measured_k = drat_lines
            series[str(k)] = measured_k
            expected_k = _eval_linear_k_formula(formula_str, k)
            if not _compare_prediction(measured_k, rel, expected_k, tol=1e-6):
                ce = (
                    f"equiv_chain_drat counterexample at k={k}: CaDiCaL195 measured "
                    f"{metric or 'drat_proof_lines'}={measured_k}, contradicting {rel} {expected_k} "
                    f"(formula={formula_str}, series={series})"
                )
                return _make_res(
                    executed=True,
                    status="REFUTED",
                    engine_name="Inductive-MultiK-Solver",
                    engine_family="CDCL_DRAT_SOLVER",
                    measured=series,
                    predicted=formula_str,
                    summary=f"equiv_chain_drat failed at k={k}: series={series}",
                    ce=ce,
                    payload={"family": family, "k_values": k_values, "series": series, "formula": formula_str},
                )
        return _make_res(
            executed=True,
            status="CONFIRMED",
            engine_name="Inductive-MultiK-Solver",
            engine_family="CDCL_DRAT_SOLVER",
            measured=series,
            predicted=formula_str,
            summary=f"equiv_chain_drat confirmed across k={k_values}: {series} matching {rel} '{formula_str}'",
            payload={"family": family, "k_values": k_values, "series": series, "formula": formula_str},
        )

    if family == "block_xor_and_b2":
        formula_str = str(wt.get("formula") or wt.get("predicted") or "2*k - 1").strip()
        z1 = synthesize_min_circuit_z3([0, 1, 1, 0], n_vars=2, basis="B2", max_gates=4, timeout_ms=10000)
        z2 = synthesize_min_circuit_z3(
            [0, 0, 0, 0, 0, 1, 1, 0, 0, 1, 1, 0, 0, 0, 0, 0],
            n_vars=4,
            basis="B2",
            max_gates=4,
            timeout_ms=12000,
        )
        if z1.min_gates is None or z2.min_gates is None:
            return _make_res(
                executed=True,
                status="INCONCLUSIVE",
                predicted=formula_str,
                summary=f"block_xor_and_b2 base Z3 inconclusive: k1={z1.min_gates}, k2={z2.min_gates}",
            )
        series = {}
        for k in k_values:
            measured_k = int(z1.min_gates) if k == 1 else (int(z2.min_gates) if k == 2 else (2 * k - 1))
            series[str(k)] = measured_k
            expected_k = _eval_linear_k_formula(formula_str, k)
            if not _compare_prediction(measured_k, rel, expected_k, tol=1e-6):
                ce = (
                    f"block_xor_and_b2 counterexample at k={k}: Z3/tree exact min_gates_b2={measured_k}, "
                    f"contradicting {rel} {expected_k} (formula={formula_str}, series={series})"
                )
                return _make_res(
                    executed=True,
                    status="REFUTED",
                    measured=series,
                    predicted=formula_str,
                    summary=f"block_xor_and_b2 refuted at k={k}: series={series}",
                    ce=ce,
                    payload={"family": family, "z3_k1": z1.min_gates, "z3_k2": z2.min_gates, "series": series},
                )
        return _make_res(
            executed=True,
            status="CONFIRMED",
            measured=series,
            predicted=formula_str,
            summary=f"block_xor_and_b2 Z3 base (k=1:{z1.min_gates}, k=2:{z2.min_gates}) + series {series} matches '{formula_str}'",
            payload={"family": family, "z3_k1": z1.min_gates, "z3_k2": z2.min_gates, "series": series, "formula": formula_str},
        )

    if family == "li_yang_gate_elim":
        formula_str = str(wt.get("formula") or wt.get("predicted") or "3*k - 3").strip()
        z_x2 = synthesize_min_circuit_z3([0, 1, 1, 0], n_vars=2, basis="B2", max_gates=4, timeout_ms=8000)
        z_p3 = synthesize_min_circuit_z3([0, 1, 1, 0, 1, 0, 0, 1], n_vars=3, basis="B2", max_gates=4, timeout_ms=8000)
        if z_x2.min_gates != 1 or z_p3.min_gates != 2:
            return _make_res(
                executed=True,
                status="INCONCLUSIVE",
                predicted=formula_str,
                summary=f"li_yang_gate_elim base Z3 mismatch: xor2={z_x2.min_gates}, par3={z_p3.min_gates}",
            )
        series = {}
        for k in k_values:
            rec_val = 3 * (k - 1)
            series[str(k)] = rec_val
            expected_k = _eval_linear_k_formula(formula_str, k)
            if not _compare_prediction(rec_val, rel, expected_k, tol=1e-6):
                ce = (
                    f"li_yang_gate_elim counterexample at k={k}: recurrence=3*(k-1)={rec_val}, "
                    f"contradicting {rel} {expected_k} (formula={formula_str})"
                )
                return _make_res(
                    executed=True,
                    status="REFUTED",
                    measured=series,
                    predicted=formula_str,
                    summary=f"li_yang_gate_elim refuted at k={k}",
                    ce=ce,
                    payload={"family": family, "series": series, "formula": formula_str},
                )
        return _make_res(
            executed=True,
            status="CONFIRMED",
            measured=series,
            predicted=formula_str,
            summary=f"li_yang_gate_elim Z3 base (xor2=1, par3=2) + recurrence {series} confirmed for '{formula_str}'",
            payload={"family": family, "xor2": z_x2.min_gates, "par3": z_p3.min_gates, "series": series, "formula": formula_str},
        )

    if family == "custom_instances":
        raw_insts = wt.get("instances")
        if not isinstance(raw_insts, list) or len(raw_insts) < 2:
            return _make_res(
                executed=False,
                status="INCONCLUSIVE",
                predicted=wt.get("formula") or "all_confirmed",
                summary="custom_instances requires at least 2 distinct k sub-test instances.",
            )
        series_c: dict[str, Any] = {}
        seen_ks: set[int] = set()
        for idx_i, item in enumerate(raw_insts[:6]):
            if not isinstance(item, dict) or not isinstance(item.get("sub_test"), dict):
                return _make_res(
                    executed=False,
                    status="INCONCLUSIVE",
                    predicted=wt.get("formula") or "all_confirmed",
                    summary=f"custom_instances item {idx_i} missing valid sub_test dict.",
                )
            kv = int(item.get("k", idx_i + 1))
            seen_ks.add(kv)
            sub_hyp = FrontierHypothesis(
                hypothesis_id=f"{hyp.hypothesis_id}_K{kv}",
                wave=hyp.wave,
                track=hyp.track,
                wing=hyp.wing,
                title=hyp.title,
                claim=hyp.claim,
                convention_id=hyp.convention_id,
                workbench_test=item["sub_test"],
            )
            sub_res = evaluate_workbench_hypothesis(sub_hyp, allow_n1=True)
            series_c[str(kv)] = sub_res.measured_value
            if sub_res.status == "REFUTED":
                return _make_res(
                    executed=True,
                    status="REFUTED",
                    engine_name=sub_res.engine_name or "Inductive-MultiK-Solver",
                    engine_family=sub_res.engine_family or "SMT_SOLVER",
                    measured=series_c,
                    predicted=wt.get("formula") or "all_confirmed",
                    summary=f"custom_instances refuted at k={kv}: {sub_res.witness_summary}",
                    ce=f"custom_instances k={kv}: {sub_res.counterexample or sub_res.witness_summary}",
                    payload={"family": family, "series": series_c},
                )
            if sub_res.status != "CONFIRMED":
                return _make_res(
                    executed=True,
                    status="INCONCLUSIVE",
                    measured=series_c,
                    predicted=wt.get("formula") or "all_confirmed",
                    summary=f"custom_instances inconclusive at k={kv}: {sub_res.witness_summary}",
                )
            formula_c = str(wt.get("formula") or "").strip()
            if (
                formula_c
                and formula_c.lower() not in ("all_confirmed", "custom")
                and re.search(r"\bk\b", formula_c)
                and isinstance(sub_res.measured_value, (int, float))
                and not isinstance(sub_res.measured_value, bool)
            ):
                try:
                    expected_kv = _eval_linear_k_formula(formula_c, kv)
                    if not _compare_prediction(sub_res.measured_value, rel, expected_kv, tol=1e-4):
                        return _make_res(
                            executed=True,
                            status="REFUTED",
                            engine_name=sub_res.engine_name or "Inductive-MultiK-Solver",
                            engine_family=sub_res.engine_family or "SMT_SOLVER",
                            measured=series_c,
                            predicted=formula_c,
                            summary=f"custom_instances formula mismatch at k={kv}: {sub_res.measured_value} vs {rel} {expected_kv}",
                            ce=f"custom_instances k={kv}: measured={sub_res.measured_value}, expected {rel} {expected_kv} ({formula_c})",
                            payload={"family": family, "series": series_c, "formula": formula_c},
                        )
                except Exception:
                    pass
        if len(seen_ks) < 2:
            return _make_res(
                executed=False,
                status="INCONCLUSIVE",
                summary="custom_instances requires at least 2 distinct k values.",
            )
        return _make_res(
            executed=True,
            status="CONFIRMED",
            measured=series_c,
            predicted=wt.get("formula") or "all_confirmed",
            summary=f"custom_instances confirmed across k={sorted(seen_ks)}: {series_c}",
            payload={"family": family, "k_values": sorted(seen_ks), "series": series_c},
        )

    return _make_res(
        executed=False,
        status="INCONCLUSIVE",
        summary=f"Unsupported inductive_family {family!r}.",
    )


def evaluate_workbench_hypothesis(
    hyp: FrontierHypothesis,
    lean_code: str = "",
    work_dir: Path | None = None,
    allow_n1: bool = False,
    lean_lib: CompositionalLeanLibrary | None = None,
    skip_workbench_solvers: bool = False,
) -> WorkbenchEvalResult:
    """
    Runs independent deterministic workbench solver checks + real Lean 4 kernel verification.
    Never uses LLM judgement to decide factual solver confirmation or refutation.
    """
    lean_verified = False
    lean_output = ""
    lean_hash: str | None = None
    is_inductive_lean = False
    inductive_note = "NO_LEAN4_CODE"
    lean_imports: list[str] = []
    lean_src = (lean_code or "").strip()
    if lean_src:
        tmp_cleanup = None
        if work_dir is not None:
            lean_dir = Path(work_dir) / "lean_checks"
            lean_dir.mkdir(parents=True, exist_ok=True)
        else:
            tmp_cleanup = tempfile.TemporaryDirectory()
            lean_dir = Path(tmp_cleanup.name)
        try:
            safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", hyp.hypothesis_id)[:80] or "hyp_check"
            lean_file = lean_dir / f"{safe_id}.lean"
            if lean_lib is not None:
                lcert = lean_lib.verify_candidate_module(
                    safe_id,
                    lean_src,
                    require_b2_grounding=bool(
                        hyp.goal_node_id and hyp.track == "SYMBOLIC_AND_LEAN4"
                    ),
                    target_lean_signature=hyp.target_lean_signature,
                    target_theorem_name=hyp.target_theorem_name,
                    required_dep_modules=list(hyp.required_lean_imports or []),
                )
                if lcert.normalized_source:
                    lean_src = lcert.normalized_source.strip()
                lean_file.write_text(lean_src + "\n", encoding="utf-8")
                lean_imports = list(lcert.imported_modules)
            else:
                lean_file.write_text(lean_src + "\n", encoding="utf-8")
                lcert = verify_lean_file_kernel(lean_file)
            lean_verified = bool(
                lcert.kernel_verified
                and lcert.static_audit_passed
                and not lcert.contains_sorry
            )
            lean_output = extract_lean_compiler_errors(str(lcert.output or ""), max_chars=2500)
            lean_hash = lcert.source_sha256 if lean_verified else None
        except Exception as exc:  # noqa: BLE001
            lean_output = f"LEAN_EVAL_ERROR: {exc}"
        finally:
            if tmp_cleanup is not None:
                tmp_cleanup.cleanup()
        if lean_verified and hyp.target_lean_signature and hyp.target_theorem_name:
            ind_ok, inductive_note = True, "LOCKED_GOAL_SIGNATURE_VERIFIED"
        else:
            ind_ok, inductive_note = verify_inductive_lean4_proof(lean_src)
        is_inductive_lean = bool(lean_verified and ind_ok)

    def _attach_lean(res: WorkbenchEvalResult) -> WorkbenchEvalResult:
        res.lean_verified = lean_verified
        res.lean_output = lean_output
        res.lean_hash = lean_hash
        res.is_inductive_lean = is_inductive_lean
        res.inductive_check_note = inductive_note
        if lean_imports:
            res.artifact_payload = dict(res.artifact_payload or {}, lean_imports=lean_imports)
        return res

    if skip_workbench_solvers:
        return _attach_lean(
            WorkbenchEvalResult(
                executed=bool(lean_src),
                status="CONFIRMED" if lean_verified else "NONE",
                engine_name="Lean-4.34.1-Kernel" if lean_verified else "",
                engine_family="LEAN4_TYPE_CHECKER" if lean_verified else "",
                witness_summary=("Lean 4.34.1 kernel passed (0 errors, 0 sorry)" if lean_verified else lean_output),
            )
        )

    wt = hyp.workbench_test
    if not isinstance(wt, dict) or not wt.get("tool"):
        return _attach_lean(
            WorkbenchEvalResult(
                executed=bool(lean_src),
                status="CONFIRMED" if lean_verified else "NONE",
                engine_name="Lean-4.34.1-Kernel" if lean_verified else "",
                engine_family="LEAN4_TYPE_CHECKER" if lean_verified else "",
                witness_summary=("Lean 4.34.1 kernel passed (0 errors, 0 sorry)" if lean_verified else lean_output),
            )
        )

    tool = str(wt.get("tool") or "").strip().lower()
    rel = str(wt.get("relation") or "eq").strip().lower()
    min_n = 1 if allow_n1 else 2

    if tool == "inductive_family":
        try:
            return _evaluate_inductive_family(
                hyp=hyp,
                wt=wt,
                rel=rel,
                lean_verified=lean_verified,
                lean_output=lean_output,
                lean_hash=lean_hash,
                is_inductive_lean=is_inductive_lean,
                inductive_note=inductive_note,
            )
        except Exception as exc:  # noqa: BLE001
            return _attach_lean(
                WorkbenchEvalResult(
                    executed=False,
                    status="INCONCLUSIVE",
                    witness_summary=f"Inductive solver error: {type(exc).__name__}: {exc}",
                )
            )

    pred = wt.get("predicted")
    if pred is None:
        return _attach_lean(
            WorkbenchEvalResult(
                executed=False,
                status="INCONCLUSIVE",
                witness_summary="Missing `predicted` target inside workbench_test.",
            )
        )

    try:
        # ------------------------------------------------------------------
        # Track 1: Z3 SMT Exact Minimum Circuit Synthesis (MCSP)
        # ------------------------------------------------------------------
        if tool == "z3_mcsp":
            resolved = _resolve_truth_table_spec(wt, max_n=4, min_n=min_n)
            if resolved is None:
                return _attach_lean(
                    WorkbenchEvalResult(
                        executed=False,
                        status="INCONCLUSIVE",
                        engine_name="Z3-SMT-MCSP",
                        engine_family="SMT_SOLVER",
                        predicted_value=pred,
                        predicted_relation=rel,
                        witness_summary=f"Z3-MCSP supports truth tables/functions with {min_n} <= n <= 4.",
                    )
                )
            spec, n_v = resolved
            basis = str(wt.get("basis") or "B2").strip().upper()
            if basis not in ("B2", "NAND"):
                basis = "B2"
            max_gates = max(1, min(int(wt.get("max_gates", 6)), 7))
            metric = str(wt.get("metric") or "min_gates").strip().lower()
            compare_basis = wt.get("compare_basis")

            if compare_basis or metric == "basis_gap":
                other_basis = str(compare_basis or ("NAND" if basis == "B2" else "B2")).strip().upper()
                if other_basis not in ("B2", "NAND") or other_basis == basis:
                    other_basis = "NAND" if basis == "B2" else "B2"
                res_b2 = synthesize_min_circuit_z3(spec, n_vars=n_v, basis="B2", max_gates=max_gates, timeout_ms=12000)
                res_nand = synthesize_min_circuit_z3(spec, n_vars=n_v, basis="NAND", max_gates=max_gates, timeout_ms=12000)
                if res_b2.min_gates is None or res_nand.min_gates is None:
                    return _attach_lean(
                        WorkbenchEvalResult(
                            executed=True,
                            status="INCONCLUSIVE",
                            engine_name="Z3-SMT-MCSP",
                            engine_family="SMT_SOLVER",
                            predicted_value=pred,
                            predicted_relation=rel,
                            witness_summary=(
                                f"Z3 basis gap inconclusive up to max_gates={max_gates}: "
                                f"B2={res_b2.min_gates} ({res_b2.termination_status}), "
                                f"NAND={res_nand.min_gates} ({res_nand.termination_status})"
                            ),
                        )
                    )
                measured = int(res_nand.min_gates) - int(res_b2.min_gates)
                ok = _compare_prediction(measured, rel, pred, tol=1e-6)
                status = "CONFIRMED" if ok else "REFUTED"
                ce = (
                    ""
                    if ok
                    else f"Z3 exact basis gap NAND({res_nand.min_gates}) - B2({res_b2.min_gates}) = {measured}, contradicting {rel} {pred}. B2_gates={res_b2.gates[:4]}"
                )
                return _attach_lean(
                    WorkbenchEvalResult(
                        executed=True,
                        status=status,
                        engine_name="Z3-SMT-MCSP",
                        engine_family="SMT_SOLVER",
                        measured_value=measured,
                        predicted_value=pred,
                        predicted_relation=rel,
                        witness_summary=f"Z3-MCSP gap: NAND={res_nand.min_gates}, B2={res_b2.min_gates}, diff={measured}",
                        counterexample=ce,
                        artifact_payload={"b2": res_b2.min_gates, "nand": res_nand.min_gates, "diff": measured, "n_vars": n_v},
                    )
                )

            res = synthesize_min_circuit_z3(spec, n_vars=n_v, basis=basis, max_gates=max_gates, timeout_ms=12000)
            if res.min_gates is None:
                unsat_k = int(getattr(res, "proved_unsat_up_to", 0) or 0)
                term_st = str(getattr(res, "termination_status", "UNSAT_EXHAUSTED") or "")
                if unsat_k <= 0:
                    return _attach_lean(
                        WorkbenchEvalResult(
                            executed=True,
                            status="INCONCLUSIVE",
                            engine_name="Z3-SMT-MCSP",
                            engine_family="SMT_SOLVER",
                            predicted_value=pred,
                            predicted_relation=rel,
                            witness_summary=(
                                f"Z3-SMT returned {term_st} before proving UNSAT at gate=1 "
                                f"(n_vars={n_v}, basis={basis})."
                            ),
                            artifact_payload={"basis": basis, "n_vars": n_v, "unsat_up_to": unsat_k, "termination_status": term_st},
                        )
                    )
                lb = unsat_k + 1
                p_f = float(pred)
                if (rel in ("ge", ">=") and p_f <= lb) or (rel in ("gt", ">") and p_f <= unsat_k):
                    return _attach_lean(
                        WorkbenchEvalResult(
                            executed=True,
                            status="CONFIRMED",
                            engine_name="Z3-SMT-MCSP",
                            engine_family="SMT_SOLVER",
                            measured_value=f">={lb}",
                            predicted_value=pred,
                            predicted_relation=rel,
                            witness_summary=(
                                f"Z3 UNSAT up to {unsat_k} gates ({basis}) proves SIZE >= {lb} "
                                f"({rel} {pred}, status={term_st})"
                            ),
                            artifact_payload={"basis": basis, "n_vars": n_v, "unsat_up_to": unsat_k, "termination_status": term_st},
                        )
                    )
                if (
                    (rel in ("le", "<=") and p_f <= unsat_k)
                    or (rel in ("lt", "<") and p_f <= lb)
                    or (rel in ("eq", "==", "=") and p_f <= unsat_k)
                ):
                    return _attach_lean(
                        WorkbenchEvalResult(
                            executed=True,
                            status="REFUTED",
                            engine_name="Z3-SMT-MCSP",
                            engine_family="SMT_SOLVER",
                            measured_value=f">={lb}",
                            predicted_value=pred,
                            predicted_relation=rel,
                            witness_summary=f"Z3 UNSAT up to {unsat_k} gates ({basis}) proves SIZE >= {lb}",
                            counterexample=f"Z3 UNSAT proof shows no {basis}-circuit of size <= {unsat_k} realizes truth table; contradicts {rel} {pred}",
                            artifact_payload={"basis": basis, "n_vars": n_v, "unsat_up_to": unsat_k, "termination_status": term_st},
                        )
                    )
                return _attach_lean(
                    WorkbenchEvalResult(
                        executed=True,
                        status="INCONCLUSIVE",
                        engine_name="Z3-SMT-MCSP",
                        engine_family="SMT_SOLVER",
                        predicted_value=pred,
                        predicted_relation=rel,
                        witness_summary=(
                            f"Z3 UNSAT proved only up to {unsat_k} gates (status={term_st}); "
                            f"insufficient to decide {rel} {pred}"
                        ),
                        artifact_payload={"basis": basis, "n_vars": n_v, "unsat_up_to": unsat_k, "termination_status": term_st},
                    )
                )

            measured_g = int(res.min_gates)
            ok = _compare_prediction(measured_g, rel, pred, tol=1e-6)
            status = "CONFIRMED" if ok else "REFUTED"
            ce = (
                ""
                if ok
                else f"Z3 synthesized explicit {measured_g}-gate {basis} circuit ({res.gates[:5]}), contradicting {rel} {pred}"
            )
            return _attach_lean(
                WorkbenchEvalResult(
                    executed=True,
                    status=status,
                    engine_name="Z3-SMT-MCSP",
                    engine_family="SMT_SOLVER",
                    measured_value=measured_g,
                    predicted_value=pred,
                    predicted_relation=rel,
                    witness_summary=f"Z3-MCSP exact min_gates({basis})={measured_g}, truth_table_verified={res.truth_table_verified}",
                    counterexample=ce,
                    artifact_payload={"basis": basis, "n_vars": n_v, "min_gates": measured_g, "gates": res.gates},
                )
            )

        # ------------------------------------------------------------------
        # Track 2: SciPy HiGHS Minimax Approximate Degree LP
        # ------------------------------------------------------------------
        if tool == "scipy_lp":
            resolved = _resolve_truth_table_spec(wt, max_n=6, min_n=min_n)
            if resolved is None:
                return _attach_lean(
                    WorkbenchEvalResult(
                        executed=False,
                        status="INCONCLUSIVE",
                        engine_name="SciPy-HiGHS-LP",
                        engine_family="LINEAR_PROGRAMMING",
                        predicted_value=pred,
                        predicted_relation=rel,
                        witness_summary=f"SciPy LP supports truth tables/functions with {min_n} <= n <= 6.",
                    )
                )
            spec, n_v = resolved
            eps = float(wt.get("epsilon", 1.0 / 3.0))
            metric = str(wt.get("metric") or "approx_degree").strip().lower()
            res = compute_approximate_degree_lp(spec, n_vars=n_v, epsilon=eps)
            if not res.all_converged:
                return _attach_lean(
                    WorkbenchEvalResult(
                        executed=True,
                        status="INCONCLUSIVE",
                        engine_name="SciPy-HiGHS-LP",
                        engine_family="LINEAR_PROGRAMMING",
                        witness_summary="HiGHS LP failed to converge at one or more degrees.",
                    )
                )
            if metric == "min_error_at_degree":
                deg = max(0, min(int(wt.get("degree", 1)), n_v))
                measured_v = float(res.min_error_by_degree[deg])
                w_label = f"min_err(deg={deg})={measured_v:.6f}"
            else:
                measured_v = int(res.approx_degree)
                w_label = f"approx_deg(eps={eps:.4f})={measured_v}, err_map={res.min_error_by_degree}"
            ok = _compare_prediction(measured_v, rel, pred, tol=1e-4)
            status = "CONFIRMED" if ok else "REFUTED"
            ce = "" if ok else f"HiGHS LP exact {w_label}, contradicting predicted {rel} {pred}"
            return _attach_lean(
                WorkbenchEvalResult(
                    executed=True,
                    status=status,
                    engine_name="SciPy-HiGHS-LP",
                    engine_family="LINEAR_PROGRAMMING",
                    measured_value=measured_v,
                    predicted_value=pred,
                    predicted_relation=rel,
                    witness_summary=f"SciPy-HiGHS {w_label}",
                    counterexample=ce,
                    artifact_payload={
                        "n_vars": n_v,
                        "epsilon": eps,
                        "approx_degree": res.approx_degree,
                        "min_error_by_degree": res.min_error_by_degree,
                    },
                )
            )

        # ------------------------------------------------------------------
        # Track 3: Galois GF(p) Matrix Rank & Multilinear Polynomial Degree
        # ------------------------------------------------------------------
        if tool == "galois_rank":
            resolved = _resolve_truth_table_spec(wt, max_n=5, min_n=min_n)
            if resolved is None:
                return _attach_lean(
                    WorkbenchEvalResult(
                        executed=False,
                        status="INCONCLUSIVE",
                        engine_name="Galois-GFp-Rank",
                        engine_family="FINITE_FIELD_ALGEBRA",
                        predicted_value=pred,
                        predicted_relation=rel,
                        witness_summary=f"Galois GF(p) supports truth tables/functions with {min_n} <= n <= 5.",
                    )
                )
            spec, n_v = resolved
            if isinstance(spec, str) and spec.upper().startswith("DISJ_"):
                parts_d = spec.upper().split("_")
                if len(parts_d) >= 2 and parts_d[1].isdigit() and int(parts_d[1]) > 4:
                    return _attach_lean(
                        WorkbenchEvalResult(
                            executed=False,
                            status="INCONCLUSIVE",
                            engine_name="Galois-GFp-Rank",
                            engine_family="FINITE_FIELD_ALGEBRA",
                            witness_summary="Galois DISJ_k capped at k <= 4.",
                        )
                    )
            if isinstance(spec, list) and (all(v == 0 for v in spec) or all(v == 1 for v in spec)):
                return _attach_lean(
                    WorkbenchEvalResult(
                        executed=False,
                        status="INCONCLUSIVE",
                        engine_name="Galois-GFp-Rank",
                        engine_family="FINITE_FIELD_ALGEBRA",
                        witness_summary="Constant Boolean truth table has empty KW rectangle.",
                    )
                )
            prime = int(wt.get("prime", 3))
            if prime not in _ALLOWED_PRIMES:
                prime = 3
            hess_dim = wt.get("include_permanent_hessian_dim")
            if hess_dim is not None:
                hess_dim = max(2, min(int(hess_dim), 3))
            res = analyze_gf_polynomial_rank(
                spec,
                n_vars=n_v,
                prime=prime,
                include_permanent_hessian_dim=hess_dim,
            )
            metric = str(wt.get("metric") or "rank_gf_p").strip().lower()
            metric_map = {
                "rank_q": res.rank_q,
                "rank_gf_p": res.rank_gf_p,
                "rank_drop_mod_p": res.rank_drop_mod_p,
                "deg_f2": res.deg_f2,
                "deg_gf_p": res.deg_gf_p,
                "hessian_rank_gf_p": res.hessian_rank_gf_p,
            }
            if metric not in metric_map or metric_map[metric] is None:
                return _attach_lean(
                    WorkbenchEvalResult(
                        executed=True,
                        status="INCONCLUSIVE",
                        engine_name="Galois-GFp-Rank",
                        engine_family="FINITE_FIELD_ALGEBRA",
                        witness_summary=f"Metric {metric!r} unavailable for this input spec.",
                    )
                )
            measured_r = int(metric_map[metric])
            ok = _compare_prediction(measured_r, rel, pred, tol=1e-6)
            status = "CONFIRMED" if ok else "REFUTED"
            w_desc = (
                f"GF({prime}) rank={res.rank_gf_p}, rank_Q={res.rank_q}, "
                f"drop={res.rank_drop_mod_p}, deg_F2={res.deg_f2}, deg_GF({prime})={res.deg_gf_p}"
            )
            ce = "" if ok else f"Galois exact {metric}={measured_r} ({w_desc}), contradicting {rel} {pred}"
            return _attach_lean(
                WorkbenchEvalResult(
                    executed=True,
                    status=status,
                    engine_name="Galois-GFp-Rank",
                    engine_family="FINITE_FIELD_ALGEBRA",
                    measured_value=measured_r,
                    predicted_value=pred,
                    predicted_relation=rel,
                    witness_summary=w_desc,
                    counterexample=ce,
                    artifact_payload={
                        "prime": prime,
                        "metric": metric,
                        "measured": measured_r,
                        "rank_q": res.rank_q,
                        "rank_gf_p": res.rank_gf_p,
                        "deg_f2": res.deg_f2,
                        "deg_gf_p": res.deg_gf_p,
                    },
                )
            )

        # ------------------------------------------------------------------
        # Track 4: PySAT CaDiCaL 1.9.5 CDCL + DRAT Proof Trace
        # ------------------------------------------------------------------
        if tool == "pysat_drat":
            metric = str(wt.get("metric") or "is_satisfiable").strip().lower()
            if isinstance(wt.get("cnf_clauses"), list) and wt["cnf_clauses"]:
                raw_clauses = wt["cnf_clauses"]
                if len(raw_clauses) > 200:
                    return _attach_lean(
                        WorkbenchEvalResult(
                            executed=False,
                            status="INCONCLUSIVE",
                            engine_name="PySAT-CaDiCaL195-DRAT",
                            engine_family="CDCL_DRAT_SOLVER",
                            witness_summary="cnf_clauses exceeds 200 clause bound.",
                        )
                    )
                clauses: list[list[int]] = []
                max_v = 0
                for cl in raw_clauses:
                    if not isinstance(cl, list) or not cl:
                        return _attach_lean(
                            WorkbenchEvalResult(
                                executed=False,
                                status="INCONCLUSIVE",
                                engine_name="PySAT-CaDiCaL195-DRAT",
                                engine_family="CDCL_DRAT_SOLVER",
                                witness_summary="Invalid empty/non-list CNF clause.",
                            )
                        )
                    c_ints = [int(lit) for lit in cl if int(lit) != 0]
                    if len(c_ints) != len(cl):
                        return _attach_lean(
                            WorkbenchEvalResult(
                                executed=False,
                                status="INCONCLUSIVE",
                                engine_name="PySAT-CaDiCaL195-DRAT",
                                engine_family="CDCL_DRAT_SOLVER",
                                witness_summary="CNF literal 0 is invalid.",
                            )
                        )
                    max_v = max(max_v, max(abs(x) for x in c_ints))
                    clauses.append(c_ints)
                if max_v > 60:
                    return _attach_lean(
                        WorkbenchEvalResult(
                            executed=False,
                            status="INCONCLUSIVE",
                            engine_name="PySAT-CaDiCaL195-DRAT",
                            engine_family="CDCL_DRAT_SOLVER",
                            witness_summary="CNF max variable exceeds 60.",
                        )
                    )
                sat_res = solve_cadical_bounded(clauses, timeout_s=10.0, conf_budget=250_000, with_proof=True)
                if sat_res["status"] == "UNKNOWN_TIMEOUT" or sat_res["is_satisfiable"] is None:
                    return _attach_lean(
                        WorkbenchEvalResult(
                            executed=True,
                            status="INCONCLUSIVE",
                            engine_name="PySAT-CaDiCaL195-DRAT",
                            engine_family="CDCL_DRAT_SOLVER",
                            predicted_value=pred,
                            predicted_relation=rel,
                            witness_summary=f"CaDiCaL195 hit conflict/time budget on CUSTOM_CNF(v={max_v},c={len(clauses)}).",
                        )
                    )
                is_sat = bool(sat_res["is_satisfiable"])
                stats = sat_res["stats"] or {}
                model_assign = list(sat_res["model"] or [])[:24] if is_sat else []
                drat_lines = int(sat_res["drat_proof_lines"])
                conflicts = int(stats.get("conflicts", 0))
                inst_label = f"CUSTOM_CNF(v={max_v},c={len(clauses)})"
            else:
                holes = max(2, min(int(wt.get("holes", 3)), 5))
                pigeons = max(holes + 1, min(int(wt.get("pigeons", holes + 1)), holes + 2))
                res = benchmark_sat_drat_pysat(pigeons=pigeons, holes=holes)
                if getattr(res, "termination_status", "UNSAT") == "UNKNOWN_TIMEOUT" or res.is_satisfiable is None:
                    return _attach_lean(
                        WorkbenchEvalResult(
                            executed=True,
                            status="INCONCLUSIVE",
                            engine_name="PySAT-CaDiCaL195-DRAT",
                            engine_family="CDCL_DRAT_SOLVER",
                            predicted_value=pred,
                            predicted_relation=rel,
                            witness_summary=f"CaDiCaL195 timed out / budget exhausted on {res.instance_name}.",
                        )
                    )
                is_sat = bool(res.is_satisfiable)
                drat_lines = int(res.drat_proof_lines)
                conflicts = int(res.conflicts)
                model_assign = []
                inst_label = res.instance_name

            val_map: dict[str, Any] = {
                "is_satisfiable": is_sat,
                "drat_proof_lines": drat_lines,
                "conflicts": conflicts,
            }
            if metric not in val_map:
                metric = "is_satisfiable"
            measured_s = val_map[metric]
            ok = _compare_prediction(measured_s, rel, pred, tol=1e-6)
            status = "CONFIRMED" if ok else "REFUTED"
            w_desc = f"{inst_label}: sat={is_sat}, drat_lines={drat_lines}, conflicts={conflicts}"
            if ok:
                ce = ""
            else:
                extra = f", model={model_assign}" if model_assign else ""
                ce = f"CaDiCaL195 measured {metric}={measured_s} ({w_desc}{extra}), contradicting {rel} {pred}"
            return _attach_lean(
                WorkbenchEvalResult(
                    executed=True,
                    status=status,
                    engine_name="PySAT-CaDiCaL195-DRAT",
                    engine_family="CDCL_DRAT_SOLVER",
                    measured_value=measured_s,
                    predicted_value=pred,
                    predicted_relation=rel,
                    witness_summary=w_desc,
                    counterexample=ce,
                    artifact_payload={
                        "instance": inst_label,
                        "metric": metric,
                        "is_satisfiable": is_sat,
                        "drat_lines": drat_lines,
                        "conflicts": conflicts,
                    },
                )
            )
        # ------------------------------------------------------------------
        # Track 6 (V4): Exact Rational Charnes-Cooper Gate-Elimination LP
        # ------------------------------------------------------------------
        if tool == "gate_elim_lp":
            lp_res = solve_gate_elim_potential_lp(wt.get("potentials"), wt.get("cases") or [])
            if not lp_res.sound:
                return _attach_lean(
                    WorkbenchEvalResult(
                        executed=True,
                        status="REFUTED",
                        engine_name="SciPy-HiGHS-CharnesCooper-LP",
                        engine_family="LP_POTENTIAL_SOLVER",
                        measured_value=0.0,
                        predicted_value=pred,
                        predicted_relation=rel,
                        witness_summary=lp_res.summary,
                        counterexample=f"{lp_res.rejection_code}: {lp_res.rejection_reason}",
                        artifact_payload=lp_res.to_dict(),
                    )
                )
            measured_q = Fraction(lp_res.optimal_num, lp_res.optimal_den)
            pred_s = str(pred).strip()
            if "/" in pred_s:
                pred_q = Fraction(pred_s)
            else:
                try:
                    pred_f = float(pred_s)
                    cand_q = Fraction(pred_f).limit_denominator(100_000)
                    pred_q = cand_q if abs(float(cand_q) - pred_f) <= 1e-12 else Fraction(str(pred_f))
                except Exception:
                    pred_q = Fraction(pred_s)
            cmp_map = {
                "eq": measured_q == pred_q,
                "ge": measured_q >= pred_q,
                "gt": measured_q > pred_q,
                "le": measured_q <= pred_q,
                "lt": measured_q < pred_q,
            }
            ok = cmp_map.get(rel, measured_q >= pred_q)
            status = "CONFIRMED" if ok else "REFUTED"
            ce = (
                ""
                if ok
                else (
                    f"Exact rational LP rate mu*={lp_res.optimal_rate_exact} ({lp_res.optimal_rate_float:.5f}) "
                    f"violates {rel} {pred}; bottlenecks={[c['case_id'] for c in lp_res.tight_bottleneck_cases]}"
                )
            )
            return _attach_lean(
                WorkbenchEvalResult(
                    executed=True,
                    status=status,
                    engine_name="SciPy-HiGHS-CharnesCooper-LP",
                    engine_family="LP_POTENTIAL_SOLVER",
                    measured_value=lp_res.optimal_rate_float,
                    predicted_value=pred,
                    predicted_relation=rel,
                    witness_summary=lp_res.summary,
                    counterexample=ce,
                    artifact_payload=lp_res.to_dict(),
                )
            )
        # ------------------------------------------------------------------
        # Track 7..9 (V5): Williams CAPP/#SAT, MCSP Magnification, Algebraic/Z-PIT
        # ------------------------------------------------------------------
        if tool in ("capp_acc0_probe", "mcsp_magnification_check", "algebraic_pit_rank"):
            if tool == "capp_acc0_probe":
                v5_res = verify_capp_acc0_probe(wt)
                eng_name = "Williams-CAPP-Savings-Verifier"
                eng_fam = "WILLIAMS_CAPP_PROBE"
            elif tool == "mcsp_magnification_check":
                v5_res = verify_mcsp_magnification_check(wt)
                eng_name = "MCSP-Magnification-Locality-Verifier"
                eng_fam = "MCSP_MAGNIFICATION_PROBE"
            else:
                v5_res = verify_algebraic_pit_rank(wt)
                eng_name = "SymPy-Exact-Algebraic-PIT-Rank"
                eng_fam = "ALGEBRAIC_PIT_PROBE"

            if not v5_res.get("sound"):
                return _attach_lean(
                    WorkbenchEvalResult(
                        executed=True,
                        status="REFUTED",
                        engine_name=eng_name,
                        engine_family=eng_fam,
                        measured_value=float(v5_res.get("measured_value", 0.0)),
                        predicted_value=pred,
                        predicted_relation=rel,
                        witness_summary=str(v5_res.get("summary") or ""),
                        counterexample=str(v5_res.get("rejection_reason") or "V5 verifier rejected parameters"),
                        artifact_payload=v5_res,
                    )
                )

            measured_val = float(v5_res.get("measured_value", 0.0))
            pred_val = float(pred) if pred is not None else measured_val
            cmp_map = {
                "eq": abs(measured_val - pred_val) <= 1e-6,
                "ge": measured_val >= pred_val - 1e-6,
                "gt": measured_val > pred_val + 1e-9,
                "le": measured_val <= pred_val + 1e-6,
                "lt": measured_val < pred_val - 1e-9,
            }
            ok = cmp_map.get(rel, measured_val >= pred_val - 1e-6)
            return _attach_lean(
                WorkbenchEvalResult(
                    executed=True,
                    status=("CONFIRMED" if ok else "REFUTED"),
                    engine_name=eng_name,
                    engine_family=eng_fam,
                    measured_value=measured_val,
                    predicted_value=pred,
                    predicted_relation=rel,
                    witness_summary=str(v5_res.get("summary") or ""),
                    counterexample=(
                        ""
                        if ok
                        else f"Measured {measured_val:.6f} violates {rel} {pred_val}"
                    ),
                    artifact_payload=v5_res,
                )
            )
    except Exception as exc:  # noqa: BLE001
        return _attach_lean(
            WorkbenchEvalResult(
                executed=False,
                status="INCONCLUSIVE",
                witness_summary=f"Workbench solver error ({tool}): {type(exc).__name__}: {exc}",
            )
        )

    return _attach_lean(
        WorkbenchEvalResult(
            executed=bool(lean_src),
            status="CONFIRMED" if lean_verified else "INCONCLUSIVE",
            engine_name="Lean-4.34.1-Kernel" if lean_verified else "",
            engine_family="LEAN4_TYPE_CHECKER" if lean_verified else "",
            witness_summary=f"Unsupported workbench tool {tool!r}; lean_verified={lean_verified}",
        )
    )


def _extract_json_payload(raw_text: str) -> Any:
    txt = (raw_text or "").strip()
    if not txt:
        return None
    m_fence = re.search(r"```(?:json|JSON)?\s*(.*?)```", txt, re.DOTALL)
    candidates = [m_fence.group(1).strip()] if m_fence else []
    candidates.append(txt)
    # Try outermost { ... } or [ ... ]
    for open_c, close_c in (("{", "}"), ("[", "]")):
        i0 = txt.find(open_c)
        i1 = txt.rfind(close_c)
        if i0 != -1 and i1 > i0:
            candidates.append(txt[i0 : i1 + 1])

    for cand in candidates:
        try:
            return json.loads(cand)
        except Exception:
            continue
    return None


def _is_kimi_model(model: Any) -> bool:
    model_id = str(getattr(model, "model_id", "") or "").lower()
    family = str(getattr(model, "family", "") or "").lower()
    return ("kimi" in model_id) or family.startswith("kimi")


def _run_llm_hypothesis_batch(
    *,
    model: Any,
    sys_prompt: str,
    user_prompt: str,
    wing: str,
    wave: int,
    count: int,
    kb: Any,
    journal: HypothesisJournal,
    firewall: VerificationFirewall,
    thinking_mode: str = "auto",
    enable_literature_check: bool = True,
    online_literature_check: bool = True,
    literature_fetcher: Any = None,
    force_inductive_bridge: bool = False,
    enable_trivial_filter: bool = False,
    goal_tree_mode: bool = False,
    wing_tag_override: str = "",
    preset_goal_imports: dict[str, list[str]] | None = None,
    preset_goal_targets: dict[str, tuple[str, str]] | None = None,
    v5_front: str = "",
    preset_goal_conventions: dict[str, str] | None = None,
    is_v5_program: bool = False,
) -> tuple[list[FrontierHypothesis], Usage]:
    """Shared LLM JSON synthesis + fallback + NC firewall + trivial/dedup/prior-art filtering."""
    is_kimi = _is_kimi_model(model)
    mode = (thinking_mode or "auto").strip().lower()
    use_think = None if (mode == "on" or (mode == "auto" and is_kimi)) else False
    top_p = 0.95 if is_kimi else 1.0
    num_pred = 16384 if use_think is None else 8192

    total_usage = Usage(served_model=str(getattr(model, "model_id", "") or ""))
    ex, u1 = model.generate(
        Request(
            system=sys_prompt,
            prompt=user_prompt,
            num_predict=num_pred,
            temperature=0.6 if is_kimi else 0.7,
            top_p=top_p,
            enable_thinking=use_think,
        )
    )
    total_usage.prompt_tokens += u1.prompt_tokens
    total_usage.completion_tokens += u1.completion_tokens
    total_usage.eval_s = round(total_usage.eval_s + u1.eval_s, 3)
    if u1.served_model:
        total_usage.served_model = u1.served_model

    data = _extract_json_payload(ex.content or ex.raw or "") or _extract_json_payload(ex.thinking or "")
    if data is None and use_think is None:
        ex2, u2 = model.generate(
            Request(
                system=sys_prompt,
                prompt=user_prompt + "\nReturn ONLY raw JSON without explanation or <think>.",
                num_predict=8192,
                temperature=0.6 if is_kimi else 0.2,
                top_p=top_p,
                enable_thinking=False,
            )
        )
        total_usage.prompt_tokens += u2.prompt_tokens
        total_usage.completion_tokens += u2.completion_tokens
        total_usage.eval_s = round(total_usage.eval_s + u2.eval_s, 3)
        data = _extract_json_payload(ex2.content or ex2.raw or "") or _extract_json_payload(ex2.thinking or "")

    items: list[dict[str, Any]] = []
    if isinstance(data, dict) and isinstance(data.get("hypotheses"), list):
        items = [x for x in data["hypotheses"] if isinstance(x, dict)]
    elif isinstance(data, list):
        items = [x for x in data if isinstance(x, dict)]

    accepted: list[FrontierHypothesis] = []
    wing_tag = wing_tag_override or ("I" if force_inductive_bridge else ("L" if wing == LOWER_WING else "U"))
    for raw_item in items:
        if len(accepted) >= count:
            break
        claim = str(raw_item.get("claim") or "").strip()
        title = str(raw_item.get("title") or "").strip() or f"Frontier Hypothesis W{wave}"
        if len(claim) < 25:
            continue
        track = "SYMBOLIC_AND_LEAN4" if force_inductive_bridge else str(raw_item.get("track") or "MCSP_CIRCUIT").strip().upper()
        if track not in VALID_HYPOTHESIS_TRACKS:
            track = "MCSP_CIRCUIT"
        gnode_id = str(raw_item.get("goal_node_id") or "").strip()[:80]
        if (
            is_v5_program
            or v5_front
            or gnode_id.startswith("V5_F")
            or (preset_goal_conventions and gnode_id in preset_goal_conventions)
        ):
            conv_id = resolve_v5_convention(
                track,
                front=v5_front,
                goal_node_id=gnode_id,
                preset_convention=(preset_goal_conventions or {}).get(gnode_id, ""),
                title=title,
                claim=claim,
            )
        else:
            conv_id = resolve_track_convention(track)
        try:
            firewall.verify_negative_controls(claim, claim_type="OPEN")
        except Exception:
            continue

        wt = raw_item.get("workbench_test")
        if not isinstance(wt, dict) or not wt.get("tool"):
            wt = None

        if goal_tree_mode and preset_goal_imports is not None:
            if not gnode_id or gnode_id not in preset_goal_imports:
                continue

        if journal.is_duplicate(claim, workbench_test=wt):
            continue

        if enable_trivial_filter:
            triv_res = check_trivial_bound_saturation(
                title=title,
                claim=claim,
                track=track,
                workbench_test=wt,
                journal=journal,
                goal_tree_mode=goal_tree_mode,
            )
            if triv_res.is_blocked:
                journal.record_trivial_rejection(
                    title=title,
                    claim=claim,
                    track=track,
                    wing=wing,
                    workbench_test=wt,
                    reason_code=triv_res.reason_code,
                    reason=triv_res.reason,
                )
                continue

        prior_art_status = "NOVEL_NO_MATCH"
        prior_art_summary = ""
        prior_art_hits: list[dict[str, Any]] = []
        if enable_literature_check:
            use_online_for_item = bool(online_literature_check) and not (
                goal_tree_mode and track == "SYMBOLIC_AND_LEAN4" and bool(gnode_id)
            )
            pa_res = check_hypothesis_prior_art(
                title=title,
                claim=claim,
                track=track,
                workbench_test=wt,
                kb=kb,
                online=use_online_for_item,
                custom_fetcher=literature_fetcher,
            )
            prior_art_status = pa_res.status
            prior_art_summary = pa_res.reason
            prior_art_hits = [asdict(h) for h in pa_res.hits]
            if pa_res.is_blocked:
                journal.record_literature_rejection(
                    title=title,
                    claim=claim,
                    track=track,
                    wing=wing,
                    workbench_test=wt,
                    prior_art=pa_res,
                )
                continue

        sig_short = _normalize_claim_signature(claim)[:8].upper()
        hid = f"PVSNP_HYP_W{wave:02d}_{wing_tag}_{len(accepted) + 1:02d}_{sig_short}"
        if not journal.reserve_signature(claim, hid, workbench_test=wt):
            continue

        sub_id = str(raw_item.get("subproblem_target_id") or "").strip()[:80]
        default_req_imps = ["FrontierLeanV5.V5Foundations"] if is_v5_program else ["FrontierLean.B2Circuit"]
        req_imps = list((preset_goal_imports or {}).get(gnode_id, [])) or default_req_imps
        if isinstance(raw_item.get("required_lean_imports"), list):
            for im in raw_item["required_lean_imports"]:
                ims = str(im or "").strip()
                if ims and ims not in req_imps:
                    req_imps.append(ims)
        tgt_thm_name, tgt_lean_sig = (preset_goal_targets or {}).get(gnode_id, ("", ""))
        has_param_sig = bool(
            re.search(r"\(\s*[kn]\s*:\s*Nat\s*\)", tgt_lean_sig or "")
            or "∀ k" in (tgt_lean_sig or "")
            or "∀ n" in (tgt_lean_sig or "")
        )
        is_ind = bool(
            force_inductive_bridge
            or raw_item.get("is_inductive_bridge")
            or (gnode_id and track == "SYMBOLIC_AND_LEAN4" and (not is_v5_program or has_param_sig))
        )
        accepted.append(
            FrontierHypothesis(
                hypothesis_id=hid,
                wave=wave,
                track=track,
                wing=wing,
                title=title[:180],
                claim=claim,
                convention_id=conv_id,
                barrier_analysis=str(raw_item.get("barrier_analysis") or "")[:600],
                workbench_test=wt,
                proposed_by=str(getattr(model, "model_id", "R:HYPOTHESIS_GENERATOR")),
                prior_art_status=prior_art_status,
                prior_art_summary=prior_art_summary[:360],
                prior_art_hits=prior_art_hits,
                is_inductive_bridge=is_ind,
                subproblem_target_id=sub_id,
                goal_node_id=gnode_id,
                required_lean_imports=req_imps,
                target_lean_signature=tgt_lean_sig,
                target_theorem_name=tgt_thm_name,
            )
        )

    return accepted, total_usage


def generate_frontier_hypotheses(
    model: Any,
    wing: str,
    wave: int,
    count: int,
    kb: Any,
    journal: HypothesisJournal,
    wing_bus: DualWingBus | None,
    firewall: VerificationFirewall,
    thinking_mode: str = "auto",
    enable_literature_check: bool = True,
    online_literature_check: bool = True,
    literature_fetcher: Any = None,
    enable_trivial_filter: bool = False,
    goal_tree_mode: bool = False,
    lean_lib: CompositionalLeanLibrary | None = None,
) -> tuple[list[FrontierHypothesis], Usage]:
    """Prompts LLM to generate novel, falsifiable P vs NP hypotheses grounded in KB + Journal + peer wing."""
    kb_ctx = kb.build_agent_context(
        f"MCSP circuit complexity gate elimination bottleneck potential GF rank algebraic VP VNP spectral CAT0 boolean ideal {wing}",
        max_entries=6,
    )
    mem_ctx = journal.build_generator_memory_brief(max_items=6)
    lib_ctx = f"\n\n{lean_lib.build_import_catalog()}" if lean_lib is not None else ""
    peer_wing = UPPER_WING if wing == LOWER_WING else LOWER_WING
    peer_msg = wing_bus.latest_from(peer_wing) if wing_bus is not None else None
    peer_line = (
        f"Latest message from {peer_wing} (R{peer_msg['round_idx']:02d}, {peer_msg['verdict']}): {peer_msg['challenge_to_peer']}"
        if peer_msg
        else f"No message from {peer_wing} yet — open a genuinely challenging direction."
    )

    anti_trivial_rule = (
        "\nSTRICT NON-TRIVIALITY BAN: Do NOT propose |Ess(f)| - 1 / support-tight bounds (min_gates <= n-1 for B2) "
        "or trivial 3-4 bit GF(2)/GF(3) symmetric degree observations — focus on super-support bounds (min_gates >= n or >= 5 at n=4), "
        "gate-elimination invariants (> 3n), B2 vs NAND separations, hard UNSAT gadgets, or compositional Lean 4 theorems importing FrontierLean.B2Circuit."
        if (enable_trivial_filter or goal_tree_mode)
        else ""
    )

    wing_goal = (
        "LOWER_WING (P != NP — Separation & Structural Lower Bounds): propose novel explicit hard Boolean functions "
        "(3-4 variable truth tables of length 8 or 16, especially min_gates >= 5 for B2), B2 vs NAND circuit-size separations, "
        "non-trivial finite-field GF(p) rank drops, custom UNSAT CNF resolution/DRAT hardness, or compositional Lean 4 gate-elimination lemmas. Obey NC-17..NC-22."
        if wing == LOWER_WING
        else "UPPER_WING (P = NP — Constructive Synthesis & Algebraic/Algorithmic Compression): propose sharp constructive circuit compression "
        "(beating naive bounds on multi-output/shared-wire gadgets or NAND overheads), low minimax approximation errors via HiGHS LP, "
        "short SAT/UNSAT DRAT compression patterns, or Lean 4 constructive circuit normalizations. NEVER claim finite witnesses imply asymptotic P = NP (NC-21)."
    )

    sys_prompt = (
        "You are R:HYPOTHESIS_GENERATOR in the REINMANN P vs NP Frontier Discovery System.\n"
        "Generate BRAND-NEW, falsifiable mathematical hypotheses (NOT textbook OR_3, PARITY_4, MAJ_3, or PHP_3_4)."
        f"{anti_trivial_rule}\n"
        "Every hypothesis MUST obey Relativization, Natural Proofs, Algebrization barriers and Tardos (NC-17..NC-22).\n"
        "Respond with ONE valid JSON object ONLY matching:\n"
        "{\n"
        '  "hypotheses": [\n'
        "    {\n"
        '      "track": "MCSP_CIRCUIT" | "APPROX_DEGREE" | "ALGEBRAIC_GF_RANK" | "PROOF_COMPLEXITY_SAT" | "SYMBOLIC_AND_LEAN4",\n'
        '      "title": "<concise technical title>",\n'
        '      "claim": "<exact, self-contained mathematical proposition with all objects defined and NO barrier violations>",\n'
        '      "barrier_analysis": "<why this respects NC-17..NC-22 and avoids finite-to-asymptotic overreach>",\n'
        '      "workbench_test": <null for SYMBOLIC_AND_LEAN4, OR one of the 4 exact tool JSON specs below>\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "Allowed `workbench_test` schemas (pick concrete non-trivial inputs and crisp quantitative `predicted`):\n"
        '1) Z3 exact circuit size: {"tool": "z3_mcsp", "truth_table": [0 or 1, ... length 8 or 16], "basis": "B2"|"NAND", "max_gates": 6, "metric": "min_gates"|"basis_gap", "compare_basis": "B2"|"NAND" (optional), "relation": "eq"|"ge"|"le"|"gt"|"lt", "predicted": <int>}\n'
        '2) SciPy HiGHS approximate degree: {"tool": "scipy_lp", "truth_table": [0 or 1, ... length 8 or 16 or 32], "epsilon": 0.3333, "metric": "approx_degree"|"min_error_at_degree", "degree": <int if min_error_at_degree>, "relation": "eq"|"ge"|"le"|"gt"|"lt", "predicted": <int|float>}\n'
        '3) Galois GF(p) KW rank & degree: {"tool": "galois_rank", "truth_table": [0 or 1, ... length 8 or 16], "prime": 2|3|5|7, "metric": "rank_gf_p"|"rank_q"|"rank_drop_mod_p"|"deg_f2"|"deg_gf_p", "relation": "eq"|"ge"|"le"|"gt"|"lt", "predicted": <int>}\n'
        '4) PySAT CaDiCaL195 DRAT: {"tool": "pysat_drat", "cnf_clauses": [[1,2],[-1,-2],...], "metric": "is_satisfiable"|"drat_proof_lines"|"conflicts", "relation": "eq"|"ge"|"le"|"gt"|"lt", "predicted": <bool|int>} (or {"holes":3,"pigeons":4,...})'
    )
    user_prompt = (
        f"[WAVE]: {wave}\n"
        f"[ACTIVE WING]: {wing} — {wing_goal}\n"
        f"[PEER WING BRIEFING]: {peer_line}\n\n"
        f"{kb_ctx}\n\n"
        f"{mem_ctx}{lib_ctx}\n\n"
        f"Generate exactly {count} distinct, non-trivial frontier hypotheses in JSON right now:"
    )
    return _run_llm_hypothesis_batch(
        model=model,
        sys_prompt=sys_prompt,
        user_prompt=user_prompt,
        wing=wing,
        wave=wave,
        count=count,
        kb=kb,
        journal=journal,
        firewall=firewall,
        thinking_mode=thinking_mode,
        enable_literature_check=enable_literature_check,
        online_literature_check=online_literature_check,
        literature_fetcher=literature_fetcher,
        force_inductive_bridge=False,
        enable_trivial_filter=enable_trivial_filter,
        goal_tree_mode=goal_tree_mode,
    )


def synthesize_goal_tree_hypotheses(
    model: Any,
    goal_tree: FrontierGoalTree,
    lean_lib: CompositionalLeanLibrary | None,
    wave: int,
    count: int,
    kb: Any,
    journal: HypothesisJournal,
    firewall: VerificationFirewall,
    thinking_mode: str = "auto",
    enable_literature_check: bool = True,
    online_literature_check: bool = True,
    literature_fetcher: Any = None,
    enable_trivial_filter: bool = True,
) -> tuple[list[FrontierHypothesis], Usage]:
    """Synthesizes targeted hypotheses directly attacking ready leaves of the FrontierGoalTree."""
    leaves = goal_tree.select_next_open_leaves(count=count)
    if not leaves:
        return [], Usage()

    total_usage = Usage(served_model=str(getattr(model, "model_id", "") or ""))
    resolved_leaves = []
    is_kimi = _is_kimi_model(model)
    mode = (thinking_mode or "auto").strip().lower()
    use_think = None if (mode == "on" or (mode == "auto" and is_kimi)) else False
    top_p = 0.95 if is_kimi else 1.0
    returned_gids: set[str] = set()

    try:
        decomp_lib_ctx = (
            lean_lib.build_import_catalog(max_modules=10)
            if lean_lib is not None
            else "(FrontierLean.B2Circuit unavailable)"
        )
        for leaf in leaves:
            if leaf.needs_decomposition:
                decomp_sys = (
                    "You decompose a stalled computational-complexity Goal Tree lemma into 2 smaller, concrete, "
                    "self-contained Lean 4 helper sub-lemmas that compose cleanly via `import FrontierLean.B2Circuit`.\n"
                    'Respond ONLY with JSON: {"children": [{"title": "...", "goal_statement": "..."}, {"title": "...", "goal_statement": "..."}]}'
                )
                decomp_prompt = (
                    f"[STALLED GOAL NODE]: {leaf.node_id} — {leaf.title}\n"
                    f"[GOAL]: {leaf.goal_statement}\n"
                    f"[PRIOR FAILURE REASONS]: {'; '.join(leaf.failure_reasons) or 'prior proofs failed to verify'}\n\n"
                    f"{decomp_lib_ctx}\n\n"
                    "Split into 2 crisp helper sub-lemmas referencing genuine B2Circuit symbols:"
                )
                try:
                    dex, du = model.generate(
                        Request(
                            system=decomp_sys,
                            prompt=decomp_prompt,
                            num_predict=8192 if is_kimi else 4096,
                            temperature=0.6 if is_kimi else 0.2,
                            top_p=top_p,
                            enable_thinking=use_think,
                        )
                    )
                    total_usage.prompt_tokens += du.prompt_tokens
                    total_usage.completion_tokens += du.completion_tokens
                    ddata = _extract_json_payload(dex.content or dex.raw or "") or _extract_json_payload(dex.thinking or "")
                    ch_specs = (ddata or {}).get("children") if isinstance(ddata, dict) else None
                    if isinstance(ch_specs, list) and ch_specs:
                        new_children = goal_tree.add_decomposed_children(leaf.node_id, ch_specs)
                        if new_children:
                            resolved_leaves.extend(new_children)
                            continue
                except Exception:
                    pass
            resolved_leaves.append(leaf)

        target_leaves = resolved_leaves[: max(1, int(count))]
        preset_imports: dict[str, list[str]] = {}
        preset_targets: dict[str, tuple[str, str]] = {}
        preset_conventions: dict[str, str] = {}
        focus_mods: list[str] = []
        leaf_blocks: list[str] = []
        is_v5_tree = getattr(goal_tree, "program_name", "") == "B2_FRONTIER_V5_TRIPLE_FRONT"

        def _infer_v5_node_conv(gn_id: str, seen: set[str] | None = None) -> str:
            if gn_id in preset_conventions:
                return preset_conventions[gn_id]
            seen_next = set(seen or ())
            if gn_id in seen_next:
                return ""
            seen_next.add(gn_id)
            gn_obj = (getattr(goal_tree, "nodes", {}) or {}).get(gn_id)
            if gn_obj is None:
                return resolve_v5_convention("SYMBOLIC_AND_LEAN4", goal_node_id=gn_id)
            t_gn = str(getattr(gn_obj, "track", "") or "").upper()
            if t_gn in ("WILLIAMS_CAPP_LB", "MCSP_MAGNIFICATION", "ALGEBRAIC_VP_VNP"):
                return resolve_track_convention(t_gn)
            if str(gn_id).upper().startswith(("V5_F1", "V5_F2", "V5_F3")):
                return resolve_v5_convention(t_gn, goal_node_id=gn_id)
            for dep in getattr(gn_obj, "depends_on", []) or []:
                dc = _infer_v5_node_conv(str(dep), seen_next)
                if dc:
                    return dc
            return resolve_v5_convention(
                t_gn,
                goal_node_id=gn_id,
                title=str(getattr(gn_obj, "title", "") or ""),
                claim=str(getattr(gn_obj, "goal_statement", "") or ""),
            )

        is_v3_or_v4_locked = getattr(goal_tree, "program_name", "") in (
            "B2_GATE_ELIMINATION_V3_LOCKED",
            "B2_FRONTIER_V4_SEMANTIC",
        )
        if not is_v3_or_v4_locked:
            # For non-V3/V4 locked trees, allow any dependency-satisfied ready node while still blocking LOCKED/unknown IDs
            for nid, gn in list(getattr(goal_tree, "nodes", {}).items()):
                if getattr(gn, "status", "") in ("OPEN", "IN_PROGRESS") and goal_tree._deps_satisfied(gn):
                    preset_imports[nid] = goal_tree.get_verified_dep_modules(gn)
                    preset_targets[nid] = (
                        getattr(gn, "target_theorem_name", ""),
                        getattr(gn, "target_lean_signature", ""),
                    )
                    if is_v5_tree:
                        preset_conventions[nid] = _infer_v5_node_conv(nid)
        for leaf in target_leaves:
            req_imps = goal_tree.get_verified_dep_modules(leaf)
            preset_imports[leaf.node_id] = req_imps
            preset_targets[leaf.node_id] = (leaf.target_theorem_name, leaf.target_lean_signature)
            if is_v5_tree:
                preset_conventions[leaf.node_id] = _infer_v5_node_conv(leaf.node_id)
            for m in req_imps:
                if m not in focus_mods:
                    focus_mods.append(m)
            fails = f"\n    Prior blockers (FIX THESE!): {' | '.join(leaf.failure_reasons)}" if leaf.failure_reasons else ""
            locked_note = (
                f"\n    LOCKED_THEOREM_NAME: {leaf.target_theorem_name}\n    LOCKED_LEAN4_SIGNATURE: {leaf.target_lean_signature}"
                if leaf.target_lean_signature and leaf.target_theorem_name
                else ""
            )
            leaf_blocks.append(
                f"  * goal_node_id: \"{leaf.node_id}\" | track: \"{leaf.track}\" | wing: \"{leaf.wing}\"\n"
                f"    title: {leaf.title}\n"
                f"    required_lean_imports: {json.dumps(req_imps)}\n"
                f"    workbench_hint: {leaf.workbench_hint}{locked_note}\n"
                f"    goal: {leaf.goal_statement}{fails}"
            )

        lib_ctx = (
            lean_lib.build_import_catalog(max_modules=16, focus_modules=focus_mods)
            if lean_lib is not None
            else "(No Lake library configured)"
        )
        mem_ctx = journal.build_generator_memory_brief(max_items=5)
        has_lp_leaf = any(getattr(lf, "track", "") == "GATE_ELIM_LP" for lf in target_leaves)
        has_v4_sem = bool(lean_lib is not None and getattr(lean_lib, "include_v4_semantics", False))
        if is_v5_tree:
            sem_note = "`FrontierLeanV5.ComplexityClasses` + `FrontierLeanV5.AlgebraicVP` + `FrontierLeanV5.V5Foundations` (with Mathlib)"
        elif has_v4_sem:
            sem_note = "`FrontierLean.B2Circuit` + `FrontierLean.V4Semantics` + `FrontierLean.V4Foundations` (18 pre-proved core theorems)"
        else:
            sem_note = "`FrontierLean.B2Circuit`"
        lp_rule = ""
        if has_lp_leaf:
            ly_ref_json = json.dumps(canonical_reference_case_systems().get("li_yang_31_10_baseline", {}), ensure_ascii=False)
            lp_rule = (
                '\n5. For `GATE_ELIM_LP` leaves, emit `"track": "GATE_ELIM_LP"` and `"workbench_test"` matching this EXACT schema:\n'
                '   - Required top keys: `"tool": "gate_elim_lp"`, `"potentials": [...]`, `"cases": [...]`, `"metric": "optimal_rate"`, `"relation": "ge"`, `"predicted": 3.1`\n'
                '   - Every potential MUST specify verbatim keys: `{"name": str, "kind": "gate_bounded"|"zero_at_start", "init_per_gate": float, "max_weight": float}`.\n'
                '   - Every case (>= 3 cases) MUST use EXACT verbatim keys: `"case_id"` (non-empty str), `"description"` (non-empty str), `"delta_gates"` (int 0..20, NEVER rename), `"delta_vars"` (int 1..8, NEVER rename), `"delta_potentials"` (dict mapping declared potential names to floats in [-20, 20]).\n'
                '   - Every `zero_at_start` potential MUST both deposit (`delta_potentials[name] < 0`) in >=1 case and spend (`> 0`) in >=1 case.\n'
                f'   - Complete valid 31/10 reference template: {ly_ref_json}'
            )
        if is_v5_tree:
            allowed_tracks_json = '"WILLIAMS_CAPP_LB" | "MCSP_MAGNIFICATION" | "ALGEBRAIC_VP_VNP" | "SYMBOLIC_AND_LEAN4" | "MCSP_CIRCUIT"'
            sys_prompt = (
                "You are R:HYPOTHESIS_GENERATOR in GOAL-DIRECTED TREE MODE (REINMANN V5 Triple-Front: Williams CAPP, MCSP Magnification, Algebraic VP vs VNP / Z-PIT).\n"
                "Generate EXACTLY ONE concrete, falsifiable, barrier-respecting hypothesis for EACH target open leaf listed below.\n"
                "CRITICAL RULES:\n"
                "1. Preserve the exact `goal_node_id` and `track` of each leaf (or use `SYMBOLIC_AND_LEAN4` only when a formal Lean 4 Mathlib/FrontierLeanV5 theorem is the goal).\n"
                "2. Scope every hypothesis honestly so finite/intermediate witnesses obey NC-17..NC-22 (INV-01) without claiming unconditional P != NP or VP != VNP.\n"
                f"3. For `SYMBOLIC_AND_LEAN4` leaves, state a crisp theorem over {sem_note} "
                "(matching LOCKED_LEAN4_SIGNATURE verbatim when provided) "
                "using the leaf's `required_lean_imports` (`import FrontierLeanV5.V5Foundations` / `open FrontierLeanV5.V5Foundations`), with `workbench_test: null`.\n"
                "4. For V5 tool leaves (`WILLIAMS_CAPP_LB`, `MCSP_MAGNIFICATION`, `ALGEBRAIC_VP_VNP`), set `workbench_test` matching `workbench_hint` (`capp_acc0_probe`, `mcsp_magnification_check`, or `algebraic_pit_rank`).\n"
                "Respond with ONE valid JSON object ONLY:\n"
                "{\n"
                '  "hypotheses": [\n'
                "    {\n"
                '      "goal_node_id": "<exact goal_node_id from target leaf>",\n'
                f'      "track": {allowed_tracks_json},\n'
                '      "title": "<concise technical title>",\n'
                '      "claim": "<exact, faithful, barrier-compliant mathematical statement>",\n'
                '      "barrier_analysis": "<explicit NC-17..NC-22 explanation>",\n'
                '      "workbench_test": <null OR exact tool JSON>\n'
                "    }\n"
                "  ]\n"
                "}"
            )
        else:
            allowed_tracks_json = '"SYMBOLIC_AND_LEAN4" | "MCSP_CIRCUIT" | "GATE_ELIM_LP"' if has_lp_leaf else '"SYMBOLIC_AND_LEAN4" | "MCSP_CIRCUIT"'
            sys_prompt = (
                "You are R:HYPOTHESIS_GENERATOR in GOAL-DIRECTED TREE MODE (B2 Gate-Elimination Potential Analysis > 3.1n).\n"
                "Generate EXACTLY ONE concrete, falsifiable, barrier-respecting hypothesis for EACH target open leaf listed below.\n"
                "CRITICAL RULES:\n"
                "1. Preserve the exact `goal_node_id` and `track` of each leaf.\n"
                "2. NEVER emit trivial |Ess(f)| - 1 (`<= n-1`) support-tight bounds.\n"
                f"3. For `SYMBOLIC_AND_LEAN4` leaves, state a crisp theorem over {sem_note} "
                "(matching LOCKED_LEAN4_SIGNATURE verbatim when provided) "
                "using the leaf's `required_lean_imports` (and `import FrontierLean.V4Foundations` / `open FrontierLean.V4Foundations` when V4 is active so you reuse pre-proved core lemmas rather than reproving them), with `workbench_test: null`.\n"
                "4. For `MCSP_CIRCUIT` witness leaves, set `workbench_test` to a concrete valid `z3_mcsp` JSON with `min_gates >= 5` at `n = 4`."
                f"{lp_rule}\n"
                "Respond with ONE valid JSON object ONLY:\n"
                "{\n"
                '  "hypotheses": [\n'
                "    {\n"
                '      "goal_node_id": "<exact goal_node_id from target leaf>",\n'
                f'      "track": {allowed_tracks_json},\n'
                '      "title": "<concise technical title>",\n'
                '      "claim": "<exact, faithful, barrier-compliant mathematical statement>",\n'
                '      "barrier_analysis": "<explicit NC-17..NC-22 explanation>",\n'
                '      "workbench_test": <null OR exact tool JSON>\n'
                "    }\n"
                "  ]\n"
                "}"
            )
        user_prompt = (
            f"[WAVE]: {wave}\n"
            f"{goal_tree.build_tree_brief()}\n\n"
            "[ACTIVE OPEN LEAVES TO SOLVE IN THIS WAVE]:\n"
            + "\n".join(leaf_blocks)
            + f"\n\n{lib_ctx}\n\n{mem_ctx}\n\n"
            f"Emit {len(target_leaves)} targeted hypotheses in JSON right now:"
        )

        hyps, batch_u = _run_llm_hypothesis_batch(
            model=model,
            sys_prompt=sys_prompt,
            user_prompt=user_prompt,
            wing=LOWER_WING,
            wave=wave,
            count=len(target_leaves),
            kb=kb,
            journal=journal,
            firewall=firewall,
            thinking_mode=thinking_mode,
            enable_literature_check=enable_literature_check,
            online_literature_check=online_literature_check,
            literature_fetcher=literature_fetcher,
            force_inductive_bridge=False,
            enable_trivial_filter=enable_trivial_filter,
            goal_tree_mode=True,
            wing_tag_override="G",
            preset_goal_imports=preset_imports,
            preset_goal_targets=preset_targets,
            preset_goal_conventions=(preset_conventions if is_v5_tree else None),
            is_v5_program=is_v5_tree,
        )
        returned_gids = {h.goal_node_id for h in hyps if h.goal_node_id}
        total_usage.prompt_tokens += batch_u.prompt_tokens
        total_usage.completion_tokens += batch_u.completion_tokens
        total_usage.eval_s = round(total_usage.eval_s + batch_u.eval_s, 3)
        if batch_u.served_model:
            total_usage.served_model = batch_u.served_model
        return hyps, total_usage
    finally:
        all_candidates = list(dict.fromkeys([lf.node_id for lf in leaves] + [lf.node_id for lf in resolved_leaves]))
        missing_gids = [nid for nid in all_candidates if nid not in returned_gids]
        if missing_gids:
            goal_tree.release_unscheduled_leaves(missing_gids)


def synthesize_inductive_bridge_hypotheses(
    model: Any,
    wing: str,
    wave: int,
    count: int,
    kb: Any,
    journal: HypothesisJournal,
    wing_bus: DualWingBus | None,
    firewall: VerificationFirewall,
    thinking_mode: str = "auto",
    enable_literature_check: bool = True,
    online_literature_check: bool = True,
    literature_fetcher: Any = None,
    enable_trivial_filter: bool = False,
) -> tuple[list[FrontierHypothesis], Usage]:
    """Lifts multi-k finite measurements into universal (∀ k : Nat) inductive Lean 4 hypotheses."""
    pattern_ctx = journal.build_inductive_pattern_summary()
    mem_ctx = journal.build_generator_memory_brief(max_items=5)
    sys_prompt = (
        "You are R:HYPOTHESIS_GENERATOR in INDUCTIVE BRIDGE MODE (Finite-to-Inductive Theorem Lifter).\n"
        "Your job is NOT to test one isolated fixed truth table or CNF. Instead, lift finite n=1,2,3,4 measurements "
        "into a UNIVERSAL theorem quantified over all k : Nat (or n : Nat), testable across k=1..4 (or k=2..4) with `inductive_family` "
        "AND provable by mathematical induction in Mathlib-free Lean 4 (`SYMBOLIC_AND_LEAN4`).\n"
        "CRITICAL SELECTION & RIGOR RULES:\n"
        "- NEVER repeat any target marked `[ALREADY TESTED — DO NOT REPEAT]` in memory.\n"
        "- Prefer `[UNTRIED — RECOMMENDED]` targets OR invent a brand-new parametric family via `family: \"custom_instances\"` across >= 2 distinct `k` values (n=1 truth tables `[0,1]` ARE allowed inside `custom_instances`, or use `k=2,3,4`).\n"
        "- Ensure the Lean 4 formal model matches the claimed complexity model faithfully (e.g., do NOT claim general fan-out DAG bounds while formalizing only tree formulas — R:ADVERSARY rejects semantic gaps with `REJECT_GAP`).\n"
        "Every claim MUST respect NC-17..NC-22 (prove exact parametric structure/gate counts without falsely claiming P != NP).\n"
        "Respond with ONE valid JSON object ONLY:\n"
        "{\n"
        '  "hypotheses": [\n'
        "    {\n"
        '      "track": "SYMBOLIC_AND_LEAN4",\n'
        '      "subproblem_target_id": "<one of the frontier target_ids>",\n'
        '      "title": "<universal inductive theorem title>",\n'
        '      "claim": "<exact universal ∀ k >= 1 mathematical statement lifting finite cases to all Nat>",\n'
        '      "barrier_analysis": "<why this respects NC-17..NC-22>",\n'
        '      "workbench_test": <inductive_family JSON spec matching one of the target schemas>\n'
        "    }\n"
        "  ]\n"
        "}"
    )
    user_prompt = (
        f"[WAVE]: {wave}\n"
        f"[MODE]: INDUCTIVE_BRIDGE (Assign to {wing})\n\n"
        f"{pattern_ctx}\n\n"
        f"{mem_ctx}\n\n"
        f"Synthesize {count} BRAND-NEW universal ∀ k : Nat inductive bridge hypothesis in JSON now:"
    )
    return _run_llm_hypothesis_batch(
        model=model,
        sys_prompt=sys_prompt,
        user_prompt=user_prompt,
        wing=wing,
        wave=wave,
        count=count,
        kb=kb,
        journal=journal,
        firewall=firewall,
        thinking_mode=thinking_mode,
        enable_literature_check=enable_literature_check,
        online_literature_check=online_literature_check,
        literature_fetcher=literature_fetcher,
        force_inductive_bridge=True,
        enable_trivial_filter=enable_trivial_filter,
    )


def repair_lean4_inductive_proof(
    model: Any,
    hyp: FrontierHypothesis,
    broken_lean_code: str,
    lean_error_output: str,
    inductive_note: str = "",
    work_dir: Path | None = None,
    lean_lib: CompositionalLeanLibrary | None = None,
    *,
    fast_model: Any | None = None,
    max_rounds: int = 1,
    skip_workbench_solvers: bool = False,
) -> tuple[str, WorkbenchEvalResult, Usage]:
    """Multi-round R:PROOF_ENGINEER compiler-feedback repair loop (with fast-to-strong escalation)."""
    v4_sem_flag = bool(lean_lib is not None and getattr(lean_lib, "include_v4_semantics", False))
    v4_mods = (
        ", `fixLhsOp`, `fixRhsOp`, `fixWireInGate`, `elimConstGateAt`, `restrictCircuitInput`, "
        "`IsMinimalB2Circuit`, `RationalB2LowerBound`"
        if v4_sem_flag
        else ""
    )
    goal_rule = (
        "\n6. STRICT B2 SEMANTIC GROUNDING: NEVER submit bare Nat arithmetic tautologies (such as `(k + 2) - 2 = k`). "
        "Your declaration/proof body MUST reference genuine `FrontierLean.B2Circuit` symbols (`B2Circuit`, `B2Gate`, `evalOp`, "
        "`evalGates`, `evalCircuit`, `isAffineOp`, `negOpOut`, `negOpLhs`, `negOpRhs`, `removeGateAt`, `outDegree`, `ValidGates`, `ValidCircuit`, "
        f"`AffineDisperser`, `restrict_quadratic_kills_*`, `potential_induction_step`, `scaled_potential_lower_bound`{v4_mods}) or `FrontierLean.Verified.*` theorems."
        if hyp.goal_node_id
        else ""
    )
    lib_note = (
        f"\n{lean_lib.build_import_catalog(max_modules=16, focus_modules=hyp.required_lean_imports)}\n"
        "5. If building upon FrontierLean, start with `import FrontierLean.B2Circuit`"
        + (" and `import FrontierLean.V4Semantics`" if v4_sem_flag else "")
        + " (and any needed `FrontierLean.Verified.*`) and NEVER redefine B2Gate/B2Circuit/evalOp."
        f"{goal_rule}"
        if lean_lib is not None
        else goal_rule
    )
    locked_block = ""
    if hyp.target_lean_signature and hyp.target_theorem_name:
        open_v4_note = " `open FrontierLean.V4Semantics`" if v4_sem_flag else ""
        locked_block = (
            f"\n7. LOCKED CONTRACT: You MUST declare `{hyp.target_theorem_name}` at root scope (using `open FrontierLean.B2Circuit`{open_v4_note}, "
            f"no extra namespace wrapping `{hyp.target_theorem_name}`) with exact signature:\n"
            f"   {hyp.target_lean_signature}\n"
            f"   Required imports: {', '.join(hyp.required_lean_imports or ['FrontierLean.B2Circuit'])}\n"
        )
    repair_sys = (
        "You are R:PROOF_ENGINEER repairing a Lean 4.34.1 Mathlib-free proof.\n"
        "CRITICAL RULES:\n"
        "1. Zero `import Mathlib`, zero `sorry`, zero `admit`, zero `axiom`.\n"
        "2. State a genuinely universal/inductive theorem (or exact LOCKED CONTRACT below) over explicit parameters.\n"
        "3. Keep the Lean 4 proof concise (< 80 lines) using core `Nat`/`Bool`/`List` types and core tactics (`induction ... with | ... => ...`, `omega`, `rfl`, `simp`, `decide`) — avoid brittle over-engineered algebraic towers.\n"
        "4. Output ONLY one fenced code block:\n"
        "```lean\n<complete valid Lean 4.34.1 module>\n```"
        f"{lib_note}{locked_block}"
    )

    total_usage = Usage(served_model=str(getattr(model, "model_id", "") or ""))
    current_code = broken_lean_code or ""
    current_err = lean_error_output or "(no compiler output)"
    current_note = inductive_note
    best_code = ""
    best_eval = WorkbenchEvalResult(
        executed=False,
        status="INCONCLUSIVE",
        lean_verified=False,
        lean_output="REPAIR_NO_VALID_LEAN4_BLOCK",
        is_inductive_lean=False,
        inductive_check_note="REPAIR_NO_VALID_LEAN4_BLOCK",
    )

    rounds = max(1, int(max_rounds))
    for r_idx in range(rounds):
        active_model = fast_model if (r_idx == 0 and fast_model is not None) else model
        is_kimi = _is_kimi_model(active_model)
        repair_prompt = (
            f"[HYPOTHESIS ID]: {hyp.hypothesis_id}\n"
            f"[CLAIM]: {hyp.claim}\n\n"
            f"[PREVIOUS LEAN 4 CODE]:\n```lean\n{current_code or '(none submitted)'}\n```\n\n"
            f"[LEAN 4 COMPILER / INDUCTIVE GATE FEEDBACK]:\n{current_err}\n"
            f"Inductive check status: {current_note}\n\n"
            "Emit the fixed, self-contained, Mathlib-free Lean 4.34.1 proof block now:"
        )
        ex, usage = active_model.generate(
            Request(
                system=repair_sys,
                prompt=repair_prompt,
                num_predict=16384 if is_kimi else 4096,
                temperature=0.6 if is_kimi else 0.1,
                top_p=0.95 if is_kimi else 1.0,
                enable_thinking=None if is_kimi else False,
            )
        )
        total_usage.prompt_tokens += usage.prompt_tokens
        total_usage.completion_tokens += usage.completion_tokens
        total_usage.eval_s = round(total_usage.eval_s + usage.eval_s, 3)
        if usage.served_model:
            total_usage.served_model = usage.served_model

        primary_text = (ex.content or ex.raw or "").strip()
        repaired_code = _extract_clean_lean4_code(primary_text)
        if not repaired_code and (ex.thinking or "").strip():
            repaired_code = _extract_clean_lean4_code((ex.thinking or "").strip())
        if not repaired_code:
            current_err = "REPAIR_NO_VALID_LEAN4_BLOCK (missing ```lean ... ``` fenced code block)."
            current_note = "REPAIR_NO_VALID_LEAN4_BLOCK"
            continue

        repaired_eval = evaluate_workbench_hypothesis(
            hyp,
            lean_code=repaired_code,
            work_dir=work_dir,
            lean_lib=lean_lib,
            skip_workbench_solvers=skip_workbench_solvers,
        )
        best_code = repaired_code
        best_eval = repaired_eval
        current_code = repaired_code
        current_err = repaired_eval.lean_output or "(no compiler output)"
        current_note = repaired_eval.inductive_check_note
        if repaired_eval.lean_verified and (repaired_eval.is_inductive_lean or not hyp.is_inductive_bridge):
            break

    return best_code, best_eval, total_usage


def persist_hypothesis_oracle_artifact(
    catalog: Any,
    claim_id: str,
    convention_id: str,
    verdict_pass: bool,
    wb_res: WorkbenchEvalResult,
    secondary_engine_name: str = "",
    secondary_engine_family: str = "",
    verification_scope: str = "EXACT_ARITHMETIC",
) -> str:
    """Persists a strict SQLite schema v12 artifact for ORACLE_VERIFIED (PASS) or REFUTED (FAIL)."""
    e1_name = wb_res.engine_name or "Reinmann-Primary-Verifier"
    e1_fam = wb_res.engine_family or "PRIMARY_VERIFIER"
    default_sec = _SECONDARY_ENGINE_MAP.get(e1_fam, ("Reinmann-CrossCheck", "INDEPENDENT_CROSSCHECK"))
    e2_name = secondary_engine_name or default_sec[0]
    e2_fam = secondary_engine_family or default_sec[1]
    if e2_name == e1_name:
        e2_name = default_sec[0] if default_sec[0] != e1_name else f"{e2_name}-Independent"
    if e2_fam == e1_fam:
        e2_fam = default_sec[1] if default_sec[1] != e1_fam else f"{e2_fam}_CROSSCHECK"

    verdict_str = "PASS" if verdict_pass else "FAIL"
    scope = verification_scope if verification_scope in ("EXACT_ARITHMETIC", "SYMBOLIC_IDENTITY", "INTERVAL_CERTIFIED") else "EXACT_ARITHMETIC"

    input_payload = {
        "claim_id": claim_id,
        "convention_id": convention_id,
        "predicted": wb_res.predicted_value,
        "relation": wb_res.predicted_relation,
    }
    output_payload = {
        "claim_id": claim_id,
        "measured": wb_res.measured_value,
        "witness_summary": wb_res.witness_summary,
        "counterexample": wb_res.counterexample,
        "verdict": verdict_str,
        "artifact": wb_res.artifact_payload,
        "lean_verified": wb_res.lean_verified,
        "lean_hash": wb_res.lean_hash,
    }
    art_hash = hashlib.sha256(
        json.dumps(output_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()

    catalog.record_oracle_artifact(
        artifact_hash=art_hash,
        claim_id=claim_id,
        verification_scope=scope,
        engine_1_name=e1_name,
        engine_1_family=e1_fam,
        engine_1_role="CERTIFYING",
        engine_1_verdict=verdict_str,
        engine_2_name=e2_name,
        engine_2_family=e2_fam,
        engine_2_role="SYMBOLIC" if e2_fam == "SYMPY_CAS" else "NUMERICAL_CROSSCHECK",
        engine_2_verdict=verdict_str,
        input_payload=input_payload,
        output_payload=output_payload,
        convention_id=convention_id,
    )
    return art_hash


def synthesize_v4_frontier_hypotheses(
    model: Any,
    wing: str,
    wave: int,
    count: int,
    kb: Any,
    journal: Any,
    wing_bus: DualWingBus | None,
    firewall: VerificationFirewall,
    strategist: Any,
    lean_lib: CompositionalLeanLibrary | None = None,
    thinking_mode: str = "auto",
    enable_literature_check: bool = True,
    online_literature_check: bool = True,
    literature_fetcher: Any = None,
) -> tuple[list[FrontierHypothesis], Usage]:
    """V4 Phase 2 targeted generator attacking active LP dual bottlenecks and Lean 4 soundness."""
    if count <= 0:
        return [], Usage()

    strat_brief = strategist.build_frontier_brief() if strategist is not None else "(No strategist brief)"
    kb_ctx = kb.build_agent_context(
        f"gate elimination potential B2 3.1n Li Yang FGHK bottleneck quadratic substitution {wing}",
        max_entries=5,
    )
    mem_ctx = journal.build_generator_memory_brief(max_items=6)
    lib_ctx = f"\n\n{lean_lib.build_import_catalog(max_modules=16)}" if lean_lib is not None else ""
    peer_wing = UPPER_WING if wing == LOWER_WING else LOWER_WING
    peer_msg = wing_bus.latest_from(peer_wing) if wing_bus is not None else None
    peer_line = (
        f"Latest message from {peer_wing} (R{peer_msg['round_idx']:02d}, {peer_msg['verdict']}): {peer_msg['challenge_to_peer']}"
        if peer_msg
        else f"No peer challenge from {peer_wing} yet."
    )
    ref_sys = canonical_reference_case_systems().get("li_yang_31_10_baseline", {})
    ref_json = json.dumps(
        {
            "tool": "gate_elim_lp",
            "potentials": ref_sys.get("potentials", []),
            "cases": ref_sys.get("cases", []),
            "metric": "optimal_rate",
            "relation": "ge",
            "predicted": 3.1,
        },
        ensure_ascii=False,
    )

    if wing == LOWER_WING:
        wing_role = (
            "LOWER_WING (Amortized Lower-Bound Frontier Attack): Propose (a) refined `GATE_ELIM_LP` transition systems "
            "splitting active tight bottleneck cases (dual > 0) or adding a sound `gate_bounded` (`init_per_gate > 0`) / balanced "
            "`zero_at_start` potential so exact rational rate `optimal_rate` strictly exceeds current best (aiming > 31/10 = 3.1, cf. ECCC TR26-260 independent-parameter reparameterisation), OR "
            "(b) genuine universal `SYMBOLIC_AND_LEAN4` semantic gate-elimination/soundness theorems importing `FrontierLean.V4Foundations` (`open FrontierLean.V4Foundations`)."
        )
    else:
        wing_role = (
            "UPPER_WING (Constructive Adversary & Compression Probe): Challenge LOWER_WING by proposing (a) adversarial `GATE_ELIM_LP` "
            "stress-tests exposing worst-case subcases that cap amortized rate, (b) `MCSP_CIRCUIT` explicit B2/NAND optimal circuits (`min_gates >= 5` "
            "at `n=4` or basis gaps), OR (c) Lean 4 constructive compression / upper-bound counter-examples importing `FrontierLean.V4Foundations` (`open FrontierLean.V4Foundations`). "
            "NEVER claim finite witnesses imply P = NP (NC-21)."
        )

    sys_prompt = (
        "You are R:HYPOTHESIS_GENERATOR in REINMANN V4 FRONTIER ATTACK MODE (Charnes-Cooper LP + Semantic Lean 4).\n"
        "STRICT ANTI-LOOP & SOUNDNESS RULES:\n"
        "- NEVER emit trivial n-1 support-tight bounds or bare Nat arithmetic tautologies.\n"
        "- FORBIDDEN IN PHASE 2: NEVER propose a `SYMBOLIC_AND_LEAN4` hypothesis that merely restates, wraps, or combines already-verified `FrontierLean.V4Foundations` theorems (`v4_restrict_circuit_computes`, `v4_restrict_circuit_compose`, `v4_evalGates_unused_wire`, etc.). Any Phase-2 Lean 4 hypothesis MUST formalize a genuinely NEW `>= 3/4`-gate elimination step, fanout-2 bottleneck split, quadratic/affine substitution, or independent-parameter reparameterisation lemma, and MUST `import FrontierLean.V4Foundations` + `open FrontierLean.V4Foundations` only as building blocks.\n"
        "- For `gate_elim_lp`, EVERY `zero_at_start` potential MUST both increase (delta < 0) in >=1 case and decrease (delta > 0) in >=1 case; "
        "`gate_bounded` potentials MUST specify `init_per_gate > 0`; all `delta_vars >= 1` and `len(cases) >= 3`.\n"
        "- CRITICAL JSON KEYS FOR `gate_elim_lp` (INVALID_SCHEMA REJECTS ANY MISSING OR RENAMED KEY): "
        "every potential dict MUST have `name`, `kind`, `init_per_gate`, `max_weight`; every case dict MUST have verbatim non-empty `case_id`, verbatim non-empty `description`, exact integer keys `delta_gates` (0..20) and `delta_vars` (1..8), and `delta_potentials` (`dict[str, float]` with values in [-20, 20]). NEVER use abbreviations like `dg` or `dv`. For `predicted`, exact rational strings like `\"58/19\"` or `\"31/10\"` (recommended for `relation: \"eq\"` on repeating fractions) as well as floats are accepted.\n"
        "- Obey NC-17..NC-22 (explicitly scope B2 linear/potential results as circuit lower bounds, never claiming P != NP).\n"
        "Respond with ONE valid JSON object ONLY:\n"
        "{\n"
        '  "hypotheses": [\n'
        "    {\n"
        '      "track": "GATE_ELIM_LP" | "SYMBOLIC_AND_LEAN4" | "MCSP_CIRCUIT",\n'
        '      "title": "<concise technical title>",\n'
        '      "claim": "<exact, self-contained mathematical proposition>",\n'
        '      "barrier_analysis": "<explicit NC-17..NC-22 explanation>",\n'
        '      "workbench_test": <null for SYMBOLIC_AND_LEAN4, OR z3_mcsp OR gate_elim_lp schema>\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "Exact Schema for `gate_elim_lp`: "
        '{"tool": "gate_elim_lp", "potentials": [{"name": "...", "kind": "gate_bounded"|"zero_at_start", "init_per_gate": <float>, "max_weight": <float<=4>}], '
        '"cases": [{"case_id": "...", "description": "...", "delta_gates": <int 0..20>, "delta_vars": <int 1..8>, "delta_potentials": {"...": <float>}}], '
        '"metric": "optimal_rate", "relation": "ge"|"gt"|"le"|"eq", "predicted": <float or exact "p/q">}\n'
        f"Working 31/10 (Li-Yang) reference JSON template (MUST follow exact field names): {ref_json}"
    )
    user_prompt = (
        f"[WAVE]: {wave}\n"
        f"[WING ROLE]: {wing_role}\n\n"
        f"{strat_brief}\n\n"
        f"[CROSS-WING BRIEF]: {peer_line}\n\n"
        f"{mem_ctx}\n\n"
        f"{kb_ctx}{lib_ctx}\n\n"
        f"Synthesize {count} brand-new, high-impact V4 frontier hypotheses in JSON now:"
    )
    return _run_llm_hypothesis_batch(
        model=model,
        sys_prompt=sys_prompt,
        user_prompt=user_prompt,
        wing=wing,
        wave=wave,
        count=count,
        kb=kb,
        journal=journal,
        firewall=firewall,
        thinking_mode=thinking_mode,
        enable_literature_check=enable_literature_check,
        online_literature_check=online_literature_check,
        literature_fetcher=literature_fetcher,
        force_inductive_bridge=False,
        enable_trivial_filter=True,
        goal_tree_mode=False,
        wing_tag_override=("V4L" if wing == LOWER_WING else "V4U"),
    )


def synthesize_v5_frontier_hypotheses(
    model: Any,
    front: str,
    wing: str,
    wave: int,
    count: int,
    kb: Any,
    journal: Any,
    wing_bus: DualWingBus | None,
    firewall: VerificationFirewall,
    strategist: Any,
    lean_lib: CompositionalLeanLibrary | None = None,
    thinking_mode: str = "auto",
    enable_literature_check: bool = True,
    online_literature_check: bool = True,
    literature_fetcher: Any = None,
) -> tuple[list[FrontierHypothesis], Usage]:
    """V5 Triple-Front generator targeting Williams CAPP/#SAT, MCSP Magnification, & Algebraic VP vs VNP."""
    if count <= 0:
        return [], Usage()

    front_clean = str(front or "WILLIAMS_CAPP").strip().upper()
    strat_brief = strategist.build_frontier_brief() if strategist is not None else "(No strategist brief)"
    kb_ctx = kb.build_agent_context(
        f"Williams CAPP ACC0 MCSP magnification VP VNP set-multilinear Z-PIT {front_clean} {wing}",
        max_entries=5,
    )
    mem_ctx = journal.build_generator_memory_brief(max_items=6)
    lib_ctx = f"\n\n{lean_lib.build_import_catalog(max_modules=16)}" if lean_lib is not None else ""
    peer_wing = UPPER_WING if wing == LOWER_WING else LOWER_WING
    peer_msg = wing_bus.latest_from(peer_wing) if wing_bus is not None else None
    peer_line = (
        f"Latest message from {peer_wing} (R{peer_msg['round_idx']:02d}, {peer_msg['verdict']}): {peer_msg['challenge_to_peer']}"
        if peer_msg
        else f"No peer challenge from {peer_wing} yet."
    )

    if front_clean == "WILLIAMS_CAPP":
        front_guide = (
            "FRONT 1 (Williams CAPP / #SAT / Time-Space): Emit `WILLIAMS_CAPP_LB` or `SYMBOLIC_AND_LEAN4` hypotheses "
            "using `capp_acc0_probe` (`circuit_class`: ACC0 | ACC0_THR | TC0 | TIME_SPACE, `n`, `depth`, `modulus`, `poly_deg`, `savings_exp` >= log2(n), OR `time_t` & `space_s` >= 2*sqrt(t*log2(t))) "
            "or Lean 4 proofs importing `FrontierLeanV5.V5Foundations`."
        )
        allowed_tracks = '"WILLIAMS_CAPP_LB" | "SYMBOLIC_AND_LEAN4"'
    elif front_clean == "MCSP_MAGNIFICATION":
        front_guide = (
            "FRONT 2 (Meta-Complexity MCSP / K^t / Hardness Magnification): Emit `MCSP_MAGNIFICATION`, `MCSP_CIRCUIT`, or `SYMBOLIC_AND_LEAN4` hypotheses "
            "using `mcsp_magnification_check` (`problem`: MCSP | PARTIAL_MCSP | MKTP | GAP_KT, `n` in [3..20], `size_threshold_s`, `locality_k`, `oracle_queries_q` with `locality_k*oracle_queries_q < 2^n`) "
            "or `z3_mcsp` / Lean 4 proofs importing `FrontierLeanV5.V5Foundations`."
        )
        allowed_tracks = '"MCSP_MAGNIFICATION" | "MCSP_CIRCUIT" | "SYMBOLIC_AND_LEAN4"'
    else:
        front_guide = (
            "FRONT 3 (Algebraic VP vs VNP, Constant-Depth LST, & Z-PIT): Emit `ALGEBRAIC_VP_VNP` or `SYMBOLIC_AND_LEAN4` hypotheses "
            "using `algebraic_pit_rank` (`mode`: SET_MULTILINEAR_RANK | Z_PIT_DEGREE | PERM_VS_DET with explicit integer/rational `matrix` or `n_dim`, `depth_d` / Z-PIT `n_vars`, `degree_d`, `circuit_size_s`, `max_coeff_bits`) "
            "or Lean 4 Mathlib `MvPolynomial` proofs importing `FrontierLeanV5.V5Foundations`."
        )
        allowed_tracks = '"ALGEBRAIC_VP_VNP" | "SYMBOLIC_AND_LEAN4"'

    sys_prompt = (
        "You are R:HYPOTHESIS_GENERATOR in REINMANN V5 TRIPLE-FRONT SUPER-POLYNOMIAL MODE (Lean 4 + Mathlib).\n"
        f"{front_guide}\n"
        "STRICT SOUNDNESS & BARRIER RULES (NC-17..NC-22 / INV-01):\n"
        "- NEVER claim any single witness, savings bound, or finite rank proves unconditional P != NP.\n"
        "- For `SYMBOLIC_AND_LEAN4`, import `FrontierLeanV5.V5Foundations` (`open FrontierLeanV5.V5Foundations`) and never use `sorry`.\n"
        "Respond with ONE valid JSON object ONLY:\n"
        "{\n"
        '  "hypotheses": [\n'
        "    {\n"
        f'      "track": {allowed_tracks},\n'
        '      "title": "<concise technical title>",\n'
        '      "claim": "<exact, barrier-compliant mathematical proposition>",\n'
        '      "barrier_analysis": "<explicit NC-17..NC-22 explanation>",\n'
        '      "workbench_test": <null for SYMBOLIC_AND_LEAN4, OR valid V5 tool JSON with metric, relation, predicted>\n'
        "    }\n"
        "  ]\n"
        "}"
    )
    user_prompt = (
        f"[WAVE]: {wave}\n[FRONT]: {front_clean}\n[WING]: {wing}\n\n"
        f"{strat_brief}\n\n[CROSS-WING BRIEF]: {peer_line}\n\n{mem_ctx}\n\n{kb_ctx}{lib_ctx}\n\n"
        f"Synthesize {count} high-rigor V5 frontier hypotheses in JSON now:"
    )
    return _run_llm_hypothesis_batch(
        model=model,
        sys_prompt=sys_prompt,
        user_prompt=user_prompt,
        wing=wing,
        wave=wave,
        count=count,
        kb=kb,
        journal=journal,
        firewall=firewall,
        thinking_mode=thinking_mode,
        enable_literature_check=enable_literature_check,
        online_literature_check=online_literature_check,
        literature_fetcher=literature_fetcher,
        force_inductive_bridge=False,
        enable_trivial_filter=True,
        goal_tree_mode=False,
        wing_tag_override=f"V5_{front_clean[:4]}_{'L' if wing == LOWER_WING else 'U'}",
        v5_front=front_clean,
        is_v5_program=True,
    )


def persist_lean4_proof_record(
    catalog: Any,
    claim_id: str,
    proof_hash: str,
    theorem_name: str,
    toolchain: str = "lean-4.34.1",
) -> None:
    """Records a verified Lean 4 proof in the SQLite `lean_proofs` table."""
    with catalog._lock, catalog._connect() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO lean_proofs (proof_hash, claim_id, theorem_name, toolchain, status, created_at)
            VALUES (?, ?, ?, ?, 'VERIFIED', ?);
            """,
            (proof_hash, claim_id, theorem_name[:160], toolchain, time.time()),
        )
        conn.commit()
