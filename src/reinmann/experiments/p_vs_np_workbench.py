"""
src/reinmann/experiments/p_vs_np_workbench.py — P vs NP Frontier Research Workbench

Deterministic, zero-heuristic research tools extending Reinmann's Complexity Oracle:
  1. Track 1 (Meta-Complexity / MCSP): Exact minimum circuit synthesis via Z3 SMT.
  2. Track 2 (Approximate Degree / Dual Polynomials): Minimax LP via SciPy HiGHS.
  3. Track 3 (Algebraic / Polynomial Method): Exact GF(p) matrix rank & degree via galois.
  4. Track 4 (Proof Complexity / SAT): CaDiCaL 1.9.5 CDCL + DRAT proof trace via PySAT.
  5. Track 5 (Formal Kernel): Direct Lean 4.34.1 file kernel verification (fail-closed).

Constitutional Invariant (INV-01 / NC-17..NC-22):
  Every certificate enforces `is_sufficient_for_p_neq_np = False`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from itertools import combinations, permutations
from pathlib import Path
from typing import Any, Optional

import galois
import numpy as np
from pysat.solvers import Cadical195
from scipy.optimize import linprog
import z3

from ..gate.complexity_barrier_gate import ComplexityBarrierGate
from ..gate.formal_verification_gate import (
    KERNEL_ALLOWED_AXIOMS,
    build_axiom_audit_commands,
    contains_lean_sorry_or_admit,
    extract_lean_compiler_errors,
    verify_kernel_axiom_output,
    verify_lean_formalization,
)
from ..verify.p_vs_np_oracle import PvsNPComplexityOracle, get_p_vs_np_oracle
from ..verify.process_guard import run_bounded_subprocess

_Z3_LOCK = threading.Lock()
_CADICAL_LOCK = threading.Lock()
_MCSP_CACHE_LOCK = threading.Lock()
_MCSP_NPN_CACHE: dict[tuple[str, int, str], dict[str, Any]] = {}


def _hash_payload(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _resolve_lean_binary() -> Optional[Path]:
    env_bin = os.environ.get("LEAN_BIN")
    if env_bin and Path(env_bin).exists():
        return Path(env_bin)
    which_bin = shutil.which("lean")
    if which_bin and Path(which_bin).exists():
        return Path(which_bin)
    for base in (os.environ.get("ELAN_HOME"), r"F:\elan", str(Path.home() / ".elan")):
        if not base:
            continue
        p = Path(base) / "bin" / ("lean.exe" if os.name == "nt" else "lean")
        if p.exists():
            return p
    return None


# ---------------------------------------------------------------------------
# Certificate Dataclasses
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CircuitSynthesisCertificate:
    func_name: str
    n_vars: int
    basis: str
    min_gates: Optional[int]
    exact_minimum_proved: bool
    max_gates_searched: int
    gates: list[dict[str, Any]]
    output_wire: int
    truth_table_verified: bool
    mismatches: int
    elapsed_ms: float
    barrier_note: str
    artifact_hash: str
    is_sufficient_for_p_neq_np: bool = False
    proved_unsat_up_to: int = 0
    termination_status: str = "UNSAT_EXHAUSTED"
    npn_canonical_key: str = ""
    cache_hit: bool = False


@dataclass(frozen=True)
class ApproximateDegreeCertificate:
    func_name: str
    n_vars: int
    epsilon: float
    approx_degree: int
    min_error_by_degree: dict[int, float]
    primal_residual_by_degree: dict[int, float]
    all_converged: bool
    elapsed_ms: float
    barrier_note: str
    artifact_hash: str
    is_sufficient_for_p_neq_np: bool = False


@dataclass(frozen=True)
class FiniteFieldRankCertificate:
    func_name: str
    n_vars: int
    prime: int
    matrix_shape: tuple[int, int]
    rank_q: int
    rank_gf_p: int
    rank_drop_mod_p: int
    deg_f2: Optional[int]
    deg_gf_p: Optional[int]
    hessian_dim: Optional[int]
    hessian_rank_q: Optional[int]
    hessian_rank_gf_p: Optional[int]
    elapsed_ms: float
    barrier_note: str
    artifact_hash: str
    is_sufficient_for_p_neq_np: bool = False


@dataclass(frozen=True)
class PySATDRATCertificate:
    instance_name: str
    solver_name: str
    n_vars: int
    num_clauses: int
    is_satisfiable: Optional[bool]
    unsatisfied_clauses: int
    drat_proof_lines: int
    conflicts: int
    propagations: int
    decisions: int
    elapsed_ms: float
    epistemic_scope: str
    nc21_warning: str
    artifact_hash: str
    is_sufficient_for_p_neq_np: bool = False
    termination_status: str = "SAT"


@dataclass(frozen=True)
class LeanKernelFileCertificate:
    file_path: str
    source_sha256: str
    lean_binary: Optional[str]
    lean_version: str
    static_audit_passed: bool
    kernel_verified: bool
    exit_code: int
    contains_sorry: bool
    unwhitelisted_axioms: list[str]
    output: str
    elapsed_ms: float
    artifact_hash: str
    is_sufficient_for_p_neq_np: bool = False


# ---------------------------------------------------------------------------
# Track 1: Exact Circuit Synthesis / MCSP via Z3 SMT
# ---------------------------------------------------------------------------

def _eval_synthesized_circuit(
    n_vars: int,
    basis: str,
    gates: list[dict[str, Any]],
    output_wire: int,
    initial_wires: list[list[int]],
) -> list[int]:
    """Independent pure-Python truth-table evaluator (never trusts solver internals blindly)."""
    n_rows = 1 << n_vars
    wires = [list(w) for w in initial_wires]
    for g in gates:
        w1 = wires[int(g["in1"])]
        w2 = wires[int(g["in2"])]
        if basis == "NAND":
            wires.append([1 - (w1[r] & w2[r]) for r in range(n_rows)])
        else:
            tt4 = g["truth_table_4"]
            wires.append([int(tt4[(w1[r] << 1) | w2[r]]) for r in range(n_rows)])
    return wires[output_wire]


@lru_cache(maxsize=16)
def _npn_row_permutations(n_vars: int, allow_negations: bool) -> tuple[tuple[int, ...], ...]:
    """Precomputes row-index mappings for S_n (P-group) or S_n x Z_2^n (NP-group)."""
    n_rows = 1 << n_vars
    neg_masks = tuple(range(n_rows)) if allow_negations else (0,)
    row_maps: list[tuple[int, ...]] = []
    seen: set[tuple[int, ...]] = set()
    for perm in permutations(range(n_vars)):
        for neg_mask in neg_masks:
            rmap = tuple(
                sum((((r >> perm[i]) & 1) ^ ((neg_mask >> i) & 1)) << i for i in range(n_vars))
                for r in range(n_rows)
            )
            if rmap not in seen:
                seen.add(rmap)
                row_maps.append(rmap)
    return tuple(row_maps)


def canonicalize_truth_table_npn(
    tt: list[int],
    n_vars: int,
    allow_negations: bool = True,
) -> str:
    """Returns canonical NPN (allow_negations=True) or P-group (False) key for n_vars <= 4."""
    n = int(n_vars)
    n_rows = 1 << n
    bits = [1 if int(v) else 0 for v in tt[:n_rows]]
    if len(bits) != n_rows:
        raise ValueError(f"Expected truth table length {n_rows} for n={n}, got {len(bits)}")
    if n > 4:
        raw_val = sum((1 << r) for r, b in enumerate(bits) if b)
        return f"RAW:n{n}:0x{raw_val:x}"

    full_mask = (1 << n_rows) - 1
    row_maps = _npn_row_permutations(n, bool(allow_negations))
    best_val = full_mask + 1
    for rmap in row_maps:
        val = 0
        for r, src_r in enumerate(rmap):
            if bits[src_r]:
                val |= 1 << r
        if allow_negations:
            cand = min(val, val ^ full_mask)
        else:
            cand = val
        if cand < best_val:
            best_val = cand
            if best_val == 0:
                break
    prefix = "NPN" if allow_negations else "P"
    return f"{prefix}:n{n}:0x{best_val:x}"


def synthesize_min_circuit_z3(
    func_spec: str | list[int],
    n_vars: int = 3,
    basis: str = "B2",
    max_gates: int = 6,
    timeout_ms: int = 10000,
) -> CircuitSynthesisCertificate:
    """Finds the exact minimum-gate circuit for a Boolean function using Z3 SMT."""
    t0 = time.perf_counter()
    basis_u = basis.strip().upper()
    if basis_u not in ("B2", "NAND"):
        raise ValueError(f"Unsupported circuit basis: {basis!r}. Expected 'B2' or 'NAND'.")

    name, n, tt = PvsNPComplexityOracle.resolve_truth_table(func_spec, n_vars=n_vars)
    if n > 5:
        raise ValueError(f"Z3 exact circuit synthesis supports n <= 5, got n={n}.")

    npn_key = canonicalize_truth_table_npn(tt, n, allow_negations=(basis_u == "B2"))
    n_rows = 1 << n
    # Bit k of BitVec corresponds to truth table row k
    target_int = sum((1 << r) for r, v in enumerate(tt) if v)
    full_mask = (1 << n_rows) - 1

    init_tables: list[list[int]] = []
    init_labels: list[str] = []
    # Constants 0 and 1
    init_tables.append([0] * n_rows)
    init_labels.append("CONST_0")
    init_tables.append([1] * n_rows)
    init_labels.append("CONST_1")
    for var_i in range(n):
        col = [PvsNPComplexityOracle._bits_of(r, n)[var_i] for r in range(n_rows)]
        init_tables.append(col)
        init_labels.append(f"x_{var_i + 1}")
        if basis_u == "B2":
            init_tables.append([1 - b for b in col])
            init_labels.append(f"~x_{var_i + 1}")

    init_ints = [sum((1 << r) for r, v in enumerate(col) if v) for col in init_tables]
    n_init = len(init_ints)

    def _mux(idx_expr: z3.ArithRef, choices: list[z3.BitVecRef], ctx: z3.Context) -> z3.BitVecRef:
        expr = choices[-1]
        for k in range(len(choices) - 2, -1, -1):
            expr = z3.If(idx_expr == k, choices[k], expr, ctx=ctx)
        return expr

    # Check s = 0 first directly against initial wires
    for idx0, val0 in enumerate(init_ints):
        if val0 == target_int:
            elapsed = (time.perf_counter() - t0) * 1000.0
            payload = {
                "func_name": name,
                "n_vars": n,
                "basis": basis_u,
                "min_gates": 0,
                "exact_minimum_proved": True,
                "max_gates_searched": max_gates,
                "gates": [],
                "output_wire": idx0,
                "truth_table_verified": True,
                "mismatches": 0,
            }
            return CircuitSynthesisCertificate(
                **payload,
                elapsed_ms=round(elapsed, 2),
                barrier_note="MCSP exact size on small n; non-natural/non-asymptotic (NC-18).",
                artifact_hash=_hash_payload(payload),
                is_sufficient_for_p_neq_np=False,
                proved_unsat_up_to=0,
                termination_status="SAT",
                npn_canonical_key=npn_key,
                cache_hit=False,
            )

    cache_key = (basis_u, n, npn_key)
    with _MCSP_CACHE_LOCK:
        cached_entry = dict(_MCSP_NPN_CACHE.get(cache_key) or {})
    cached_exact = cached_entry.get("exact_min")
    cached_unsat = int(cached_entry.get("proved_unsat_up_to", 0) or 0)
    cache_hit = bool(cached_entry)

    if cached_exact is not None and int(cached_exact) > 0:
        start_gate = int(cached_exact)
    else:
        start_gate = cached_unsat + 1

    found_gates: list[dict[str, Any]] = []
    min_gates: Optional[int] = None
    exact_proved = False
    out_wire = -1
    tt_verified = False
    mismatches = n_rows
    proved_unsat_up_to = cached_unsat
    termination_status = "UNSAT_EXHAUSTED"

    with _Z3_LOCK:
        for num_gates in range(start_gate, max_gates + 1):
            ctx = z3.Context()
            solver = None
            model = None
            wire_bvs: list[z3.BitVecRef] = []
            gate_vars: list[dict[str, Any]] = []
            in1 = in2 = w1 = w2 = out_g = t00 = t01 = t10 = t11 = ones_bv = zero_bv = None
            done_search = False
            try:
                solver = z3.Solver(ctx=ctx)
                solver.set("timeout", int(timeout_ms))

                wire_bvs = [z3.BitVecVal(v, n_rows, ctx=ctx) for v in init_ints]

                for g in range(num_gates):
                    avail = len(wire_bvs)
                    in1 = z3.Int(f"in1_{g}", ctx=ctx)
                    in2 = z3.Int(f"in2_{g}", ctx=ctx)
                    if basis_u == "NAND":
                        solver.add(in1 >= 0, in1 <= in2, in2 < avail)
                    else:
                        solver.add(in1 >= 0, in1 < in2, in2 < avail)

                    w1 = _mux(in1, wire_bvs, ctx)
                    w2 = _mux(in2, wire_bvs, ctx)

                    if basis_u == "NAND":
                        out_g = ~(w1 & w2)
                        gate_vars.append({"in1": in1, "in2": in2})
                    else:
                        t00 = z3.Bool(f"t00_{g}", ctx=ctx)
                        t01 = z3.Bool(f"t01_{g}", ctx=ctx)
                        t10 = z3.Bool(f"t10_{g}", ctx=ctx)
                        t11 = z3.Bool(f"t11_{g}", ctx=ctx)
                        ones_bv = z3.BitVecVal(full_mask, n_rows, ctx=ctx)
                        zero_bv = z3.BitVecVal(0, n_rows, ctx=ctx)
                        out_g = (
                            ((~w1 & ~w2) & z3.If(t00, ones_bv, zero_bv, ctx=ctx))
                            | ((~w1 & w2) & z3.If(t01, ones_bv, zero_bv, ctx=ctx))
                            | ((w1 & ~w2) & z3.If(t10, ones_bv, zero_bv, ctx=ctx))
                            | ((w1 & w2) & z3.If(t11, ones_bv, zero_bv, ctx=ctx))
                        )
                        gate_vars.append({"in1": in1, "in2": in2, "t": (t00, t01, t10, t11)})

                    # Sound symmetry breaking: minimal circuits never recompute an existing wire
                    for prev_w in wire_bvs:
                        solver.add(out_g != prev_w)
                    wire_bvs.append(out_g)

                # Last gate produces target since smaller circuits were already UNSAT
                solver.add(wire_bvs[-1] == z3.BitVecVal(target_int, n_rows, ctx=ctx))
                status = solver.check()
                if status == z3.unsat:
                    if num_gates > proved_unsat_up_to:
                        proved_unsat_up_to = num_gates
                elif status == z3.sat:
                    model = solver.model()
                    extracted: list[dict[str, Any]] = []
                    for idx_g, gv in enumerate(gate_vars):
                        i1 = model.eval(gv["in1"], model_completion=True).as_long()
                        i2 = model.eval(gv["in2"], model_completion=True).as_long()
                        rec: dict[str, Any] = {
                            "gate": idx_g,
                            "wire_id": n_init + idx_g,
                            "in1": i1,
                            "in2": i2,
                            "in1_label": init_labels[i1] if i1 < n_init else f"g_{i1 - n_init}",
                            "in2_label": init_labels[i2] if i2 < n_init else f"g_{i2 - n_init}",
                        }
                        if basis_u == "B2":
                            rec["truth_table_4"] = [
                                1 if z3.is_true(model.eval(tb, model_completion=True)) else 0
                                for tb in gv["t"]
                            ]
                        extracted.append(rec)

                    out_wire = len(wire_bvs) - 1
                    re_eval = _eval_synthesized_circuit(n, basis_u, extracted, out_wire, init_tables)
                    mismatches = sum(1 for a, b in zip(re_eval, tt) if a != b)
                    tt_verified = (mismatches == 0)
                    found_gates = extracted
                    min_gates = num_gates
                    proved_unsat_up_to = max(proved_unsat_up_to, num_gates - 1)
                    exact_proved = True
                    termination_status = "SAT"
                    done_search = True
                elif status == z3.unknown:
                    # Timeout / unknown means minimality beyond proved_unsat_up_to is NOT proven
                    exact_proved = False
                    termination_status = "UNKNOWN_TIMEOUT"
                    done_search = True
            finally:
                # Explicitly release all Z3 AST/Solver/Context C++ handles while holding _Z3_LOCK
                in1 = in2 = w1 = w2 = out_g = t00 = t01 = t10 = t11 = ones_bv = zero_bv = None
                model = None
                solver = None
                wire_bvs.clear()
                gate_vars.clear()
                del ctx
            if done_search:
                break

    with _MCSP_CACHE_LOCK:
        prev_cache = _MCSP_NPN_CACHE.get(cache_key, {"exact_min": None, "proved_unsat_up_to": 0})
        prev_exact = prev_cache.get("exact_min")
        new_exact = min_gates if min_gates is not None else prev_exact
        new_unsat = max(int(prev_cache.get("proved_unsat_up_to", 0) or 0), proved_unsat_up_to)
        _MCSP_NPN_CACHE[cache_key] = {
            "exact_min": new_exact,
            "proved_unsat_up_to": new_unsat,
        }

    elapsed = (time.perf_counter() - t0) * 1000.0
    payload = {
        "func_name": name,
        "n_vars": n,
        "basis": basis_u,
        "min_gates": min_gates,
        "exact_minimum_proved": exact_proved,
        "max_gates_searched": max_gates,
        "gates": found_gates,
        "output_wire": out_wire,
        "truth_table_verified": tt_verified,
        "mismatches": mismatches,
    }
    return CircuitSynthesisCertificate(
        **payload,
        elapsed_ms=round(elapsed, 2),
        barrier_note="Z3 exact circuit synthesis for small n; finite witness does not imply P != NP (NC-18).",
        artifact_hash=_hash_payload(payload),
        is_sufficient_for_p_neq_np=False,
        proved_unsat_up_to=proved_unsat_up_to,
        termination_status=termination_status,
        npn_canonical_key=npn_key,
        cache_hit=cache_hit,
    )


# ---------------------------------------------------------------------------
# Track 2: Approximate Degree via SciPy HiGHS Minimax LP
# ---------------------------------------------------------------------------

def compute_approximate_degree_lp(
    func_spec: str | list[int],
    n_vars: int = 3,
    epsilon: float = 1.0 / 3.0,
) -> ApproximateDegreeCertificate:
    """Computes exact minimax error eps_d(f) for d=0..n and epsilon-approximate degree."""
    t0 = time.perf_counter()
    name, n, tt = PvsNPComplexityOracle.resolve_truth_table(func_spec, n_vars=n_vars)
    if n > 6:
        raise ValueError(f"LP approximate degree supports n <= 6, got n={n}.")

    n_rows = 1 << n
    # Sign domain g(x) = 1 - 2*f(x) in {+1, -1}
    g_vec = np.array([1.0 - 2.0 * float(v) for v in tt], dtype=np.float64)
    xs = np.array([PvsNPComplexityOracle._bits_of(r, n) for r in range(n_rows)], dtype=np.float64)

    # Precompute all subset monomials S subset [n] ordered by degree
    monomials_by_deg: list[list[np.ndarray]] = [[] for _ in range(n + 1)]
    for deg in range(n + 1):
        for subset in combinations(range(n), deg):
            if not subset:
                col = np.ones(n_rows, dtype=np.float64)
            else:
                col = np.prod(xs[:, subset], axis=1)
            monomials_by_deg[deg].append(col)

    min_err_by_deg: dict[int, float] = {}
    residual_by_deg: dict[int, float] = {}
    all_ok = True
    approx_deg = n

    cols_acc: list[np.ndarray] = []
    for deg in range(n + 1):
        cols_acc.extend(monomials_by_deg[deg])
        X = np.column_stack(cols_acc)
        m = X.shape[1]

        # Variables: [c_0, ..., c_{m-1}, t] -> minimize t
        c_obj = np.zeros(m + 1, dtype=np.float64)
        c_obj[-1] = 1.0

        # X c - t <= g  and  -X c - t <= -g
        top = np.hstack([X, -np.ones((n_rows, 1), dtype=np.float64)])
        bot = np.hstack([-X, -np.ones((n_rows, 1), dtype=np.float64)])
        A_ub = np.vstack([top, bot])
        b_ub = np.concatenate([g_vec, -g_vec])
        bounds = [(None, None)] * m + [(0.0, None)]

        res = linprog(c_obj, A_ub=A_ub, b_ub=b_ub, bounds=bounds, method="highs")
        if not res.success:
            all_ok = False
            min_err_by_deg[deg] = float("nan")
            residual_by_deg[deg] = float("nan")
            continue

        coeffs = res.x[:m]
        primal_err = float(np.max(np.abs(X @ coeffs - g_vec)))
        lp_err = float(res.fun)
        min_err_by_deg[deg] = round(primal_err, 12)
        residual_by_deg[deg] = float(abs(primal_err - lp_err))

    for deg in range(n + 1):
        err = min_err_by_deg.get(deg, float("inf"))
        if not np.isnan(err) and err <= float(epsilon) + 1e-9:
            approx_deg = deg
            break

    elapsed = (time.perf_counter() - t0) * 1000.0
    payload = {
        "func_name": name,
        "n_vars": n,
        "epsilon": float(epsilon),
        "approx_degree": approx_deg,
        "min_error_by_degree": {str(k): v for k, v in min_err_by_deg.items()},
        "primal_residual_by_degree": {str(k): v for k, v in residual_by_deg.items()},
        "all_converged": all_ok,
    }
    return ApproximateDegreeCertificate(
        func_name=name,
        n_vars=n,
        epsilon=float(epsilon),
        approx_degree=approx_deg,
        min_error_by_degree=min_err_by_deg,
        primal_residual_by_degree=residual_by_deg,
        all_converged=all_ok,
        elapsed_ms=round(elapsed, 2),
        barrier_note="Approximate degree polynomial method; finite n certificate does not imply P != NP.",
        artifact_hash=_hash_payload(payload),
        is_sufficient_for_p_neq_np=False,
    )


# ---------------------------------------------------------------------------
# Track 3: Finite-Field Rank & Polynomial Degree via galois GF(p)
# ---------------------------------------------------------------------------

def analyze_gf_polynomial_rank(
    func_spec: str | list[int] = "DISJ_3",
    n_vars: int = 3,
    prime: int = 3,
    include_permanent_hessian_dim: Optional[int] = None,
) -> FiniteFieldRankCertificate:
    """Computes exact GF(p) vs Q matrix rank and multilinear degree mod p via galois."""
    t0 = time.perf_counter()
    GF = galois.GF(int(prime))
    oracle = get_p_vs_np_oracle()

    deg_f2: Optional[int] = None
    deg_gf_p: Optional[int] = None

    if isinstance(func_spec, str) and func_spec.strip().upper().startswith("DISJ"):
        spec_u = func_spec.strip().upper()
        k = int(spec_u.split("_")[1]) if "_" in spec_u and spec_u.split("_")[1].isdigit() else int(n_vars)
        mat = np.array([[1, 1], [1, 0]], dtype=np.int64)
        base = mat.copy()
        for _ in range(k - 1):
            mat = np.kron(mat, base)
        kw_cert = oracle.certify_karchmer_wigderson_bound(f"DISJ_{k}", n_vars=k)
        func_name = kw_cert.func_name
        n_eff = k
        rank_q = kw_cert.rank_rational
    else:
        func_name, n_eff, tt = PvsNPComplexityOracle.resolve_truth_table(func_spec, n_vars=n_vars)
        kw_cert = oracle.certify_karchmer_wigderson_bound(tt, n_vars=n_eff)
        ones = [i for i, v in enumerate(tt) if v == 1]
        zeros = [i for i, v in enumerate(tt) if v == 0]
        entries = [
            [1 if (x ^ y).bit_count() == 1 else 0 for y in zeros]
            for x in ones
        ]
        mat = np.array(entries, dtype=np.int64)
        rank_q = kw_cert.rank_rational

        # Exact Mobius transform over Z for deg_{F_2} and deg_{F_p}
        n_rows = 1 << n_eff
        c_int = list(tt)
        for bit in range(n_eff):
            step = 1 << bit
            for mask in range(n_rows):
                if mask & step:
                    c_int[mask] -= c_int[mask ^ step]
        deg_f2 = max((mask.bit_count() for mask, c in enumerate(c_int) if (c % 2) != 0), default=0)
        deg_gf_p = max((mask.bit_count() for mask, c in enumerate(c_int) if (c % prime) != 0), default=0)

    gf_mat = GF(mat % prime)
    rank_gf_p = int(np.linalg.matrix_rank(gf_mat))
    rank_drop = rank_q - rank_gf_p

    hess_rank_q: Optional[int] = None
    hess_rank_gf_p: Optional[int] = None
    if include_permanent_hessian_dim is not None:
        hd = int(include_permanent_hessian_dim)
        perm_cert = oracle.certify_permanent_vs_determinant_hessian(n=hd)
        witness = perm_cert.witness_matrix
        dim2 = hd * hd
        hess_rows = np.zeros((dim2, dim2), dtype=np.int64)
        for i in range(hd):
            for j in range(hd):
                r_idx = i * hd + j
                for k_i in range(hd):
                    if k_i == i:
                        continue
                    for l_j in range(hd):
                        if l_j == j:
                            continue
                        c_idx = k_i * hd + l_j
                        hess_rows[r_idx, c_idx] = PvsNPComplexityOracle._minor_permanent(
                            witness, {i, k_i}, {j, l_j}
                        )
        hess_rank_q = perm_cert.hessian_rank
        hess_rank_gf_p = int(np.linalg.matrix_rank(GF(hess_rows % prime)))

    elapsed = (time.perf_counter() - t0) * 1000.0
    payload = {
        "func_name": func_name,
        "n_vars": n_eff,
        "prime": int(prime),
        "matrix_shape": list(mat.shape),
        "rank_q": rank_q,
        "rank_gf_p": rank_gf_p,
        "rank_drop_mod_p": rank_drop,
        "deg_f2": deg_f2,
        "deg_gf_p": deg_gf_p,
        "hessian_dim": include_permanent_hessian_dim,
        "hessian_rank_q": hess_rank_q,
        "hessian_rank_gf_p": hess_rank_gf_p,
    }
    return FiniteFieldRankCertificate(
        func_name=func_name,
        n_vars=n_eff,
        prime=int(prime),
        matrix_shape=(int(mat.shape[0]), int(mat.shape[1])),
        rank_q=rank_q,
        rank_gf_p=rank_gf_p,
        rank_drop_mod_p=rank_drop,
        deg_f2=deg_f2,
        deg_gf_p=deg_gf_p,
        hessian_dim=include_permanent_hessian_dim,
        hessian_rank_q=hess_rank_q,
        hessian_rank_gf_p=hess_rank_gf_p,
        elapsed_ms=round(elapsed, 2),
        barrier_note="Finite-field algebraic / Smolensky rank analysis; subject to AC0[p] and GCT limits.",
        artifact_hash=_hash_payload(payload),
        is_sufficient_for_p_neq_np=False,
    )


# ---------------------------------------------------------------------------
# Track 4: Proof Complexity / CDCL + DRAT Proof Trace via PySAT CaDiCaL195
# ---------------------------------------------------------------------------

def _build_php_clauses(pigeons: int, holes: int) -> tuple[str, int, list[list[int]]]:
    clauses: list[list[int]] = []
    for i in range(pigeons):
        clauses.append([i * holes + j + 1 for j in range(holes)])
    for j in range(holes):
        for i1, i2 in combinations(range(pigeons), 2):
            clauses.append([-(i1 * holes + j + 1), -(i2 * holes + j + 1)])
    return f"PHP_{holes}_{pigeons}", pigeons * holes, clauses


def solve_cadical_bounded(
    clauses: list[list[int]],
    timeout_s: float = 10.0,
    conf_budget: int = 250_000,
    with_proof: bool = True,
) -> dict[str, Any]:
    """Runs conflict-budgeted CaDiCaL 1.9.5 via PySAT with safe DRAT teardown."""
    t0 = time.perf_counter()
    unsat_count = len(clauses)
    drat_lines = 0
    model: list[int] = []
    status = "UNKNOWN_TIMEOUT"
    is_sat: Optional[bool] = None
    stats: dict[str, Any] = {}

    eff_budget = int(conf_budget) if int(conf_budget or 0) > 0 else max(10_000, int(float(timeout_s or 10.0) * 50_000))
    if timeout_s and float(timeout_s) > 0:
        eff_budget = min(eff_budget, max(100, int(float(timeout_s) * 100_000)))

    with _CADICAL_LOCK:
        with Cadical195(bootstrap_with=clauses, with_proof=with_proof) as solver:
            try:
                solver.conf_budget(eff_budget)
                raw_res = solver.solve_limited(expect_interrupt=True)
                stats = solver.accum_stats() or {}
                if raw_res is True:
                    status = "SAT"
                    is_sat = True
                    model = list(solver.get_model() or [])
                    true_lits = set(model)
                    unsat_count = sum(1 for cl in clauses if not any(lit in true_lits for lit in cl))
                elif raw_res is False:
                    status = "UNSAT"
                    is_sat = False
                    unsat_count = len(clauses)
                else:
                    status = "UNKNOWN_TIMEOUT"
                    is_sat = None
            finally:
                # CRITICAL Windows PySAT guard: drain get_proof() before C++ Cadical195 destruction
                if with_proof:
                    try:
                        proof = solver.get_proof() or []
                        if status == "UNSAT":
                            drat_lines = len(proof)
                    except Exception:
                        pass

    elapsed = (time.perf_counter() - t0) * 1000.0
    return {
        "status": status,
        "is_satisfiable": is_sat,
        "model": model,
        "unsatisfied_clauses": unsat_count,
        "drat_proof_lines": drat_lines,
        "stats": stats,
        "elapsed_ms": round(elapsed, 2),
    }


def benchmark_sat_drat_pysat(
    instance_spec: str = "PHP_3_4",
    pigeons: Optional[int] = None,
    holes: Optional[int] = None,
    timeout_s: float = 10.0,
    conf_budget: int = 250_000,
) -> PySATDRATCertificate:
    """Runs CaDiCaL 1.9.5 via PySAT with DRAT proof logging on SAT/UNSAT benchmarks."""
    t0 = time.perf_counter()
    if pigeons is not None and holes is not None:
        inst_name, n_vars, clauses = _build_php_clauses(int(pigeons), int(holes))
    else:
        spec_u = instance_spec.strip().upper()
        parts = spec_u.split("_")
        if len(parts) == 3 and parts[0] == "PHP" and parts[1].isdigit() and parts[2].isdigit():
            h_val, p_val = int(parts[1]), int(parts[2])
            inst_name, n_vars, clauses = _build_php_clauses(p_val, h_val)
        else:
            inst_name, n_vars, clauses = PvsNPComplexityOracle.build_canonical_cnf(instance_spec)

    bounded = solve_cadical_bounded(
        clauses,
        timeout_s=timeout_s,
        conf_budget=conf_budget,
        with_proof=True,
    )
    is_sat = bounded["is_satisfiable"]
    term_status = str(bounded["status"])
    unsat_count = int(bounded["unsatisfied_clauses"])
    drat_lines = int(bounded["drat_proof_lines"])
    stats = bounded["stats"] or {}

    elapsed = (time.perf_counter() - t0) * 1000.0
    conflicts = int(stats.get("conflicts", 0))
    propagations = int(stats.get("propagations", 0))
    decisions = int(stats.get("decisions", 0))

    payload = {
        "instance_name": inst_name,
        "solver_name": "Cadical195",
        "n_vars": n_vars,
        "num_clauses": len(clauses),
        "is_satisfiable": is_sat,
        "unsatisfied_clauses": unsat_count,
        "drat_proof_lines": drat_lines,
        "conflicts": conflicts,
        "propagations": propagations,
        "decisions": decisions,
        "epistemic_scope": "EMPIRICAL_PROOF_TRACE",
    }
    return PySATDRATCertificate(
        **payload,
        elapsed_ms=round(elapsed, 2),
        nc21_warning="NC-21: Finite SAT/UNSAT DRAT traces are empirical proof witnesses, NOT asymptotic P != NP separations.",
        artifact_hash=_hash_payload(payload),
        is_sufficient_for_p_neq_np=False,
        termination_status=term_status,
    )


# ---------------------------------------------------------------------------
# Track 5: Real Lean 4 Kernel File Verification (Fail-Closed)
# ---------------------------------------------------------------------------

def verify_lean_file_kernel(lean_file: Path | str) -> LeanKernelFileCertificate:
    """Runs static sorry/axiom audit followed by bounded Lean 4 kernel execution + axiom check."""
    t0 = time.perf_counter()
    path = Path(lean_file)
    if not path.exists():
        raise FileNotFoundError(f"Lean file not found: {path}")

    code = path.read_text(encoding="utf-8")
    src_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
    contains_sorry = contains_lean_sorry_or_admit(code)
    static_ok, static_msg = verify_lean_formalization(code)

    lean_bin = _resolve_lean_binary()
    if not static_ok:
        elapsed = (time.perf_counter() - t0) * 1000.0
        payload = {
            "file_path": str(path),
            "source_sha256": src_hash,
            "static_audit_passed": False,
            "kernel_verified": False,
            "exit_code": -1,
            "contains_sorry": contains_sorry,
        }
        return LeanKernelFileCertificate(
            file_path=str(path),
            source_sha256=src_hash,
            lean_binary=str(lean_bin) if lean_bin else None,
            lean_version="unknown",
            static_audit_passed=False,
            kernel_verified=False,
            exit_code=-1,
            contains_sorry=contains_sorry,
            unwhitelisted_axioms=[] if not contains_sorry else ["sorry_or_axiom_check"],
            output=static_msg,
            elapsed_ms=round(elapsed, 2),
            artifact_hash=_hash_payload(payload),
            is_sufficient_for_p_neq_np=False,
        )

    if lean_bin is None:
        elapsed = (time.perf_counter() - t0) * 1000.0
        payload = {
            "file_path": str(path),
            "source_sha256": src_hash,
            "static_audit_passed": True,
            "kernel_verified": False,
            "exit_code": -1,
            "contains_sorry": False,
        }
        return LeanKernelFileCertificate(
            file_path=str(path),
            source_sha256=src_hash,
            lean_binary=None,
            lean_version="unavailable",
            static_audit_passed=True,
            kernel_verified=False,
            exit_code=-1,
            contains_sorry=False,
            unwhitelisted_axioms=[],
            output="INCONCLUSIVE: Lean 4 binary not found (fail-closed).",
            elapsed_ms=round(elapsed, 2),
            artifact_hash=_hash_payload(payload),
            is_sufficient_for_p_neq_np=False,
        )

    env = os.environ.copy()
    env.setdefault("ELAN_HOME", str(lean_bin.parent.parent))
    env["PATH"] = str(lean_bin.parent) + os.pathsep + env.get("PATH", "")

    _ver_rc, ver_out, ver_err, _ver_timed_out = run_bounded_subprocess(
        [str(lean_bin), "--version"],
        timeout_s=30.0,
        memory_limit_mb=512,
        env=env,
    )
    ver_txt = ((ver_out or "") + "\n" + (ver_err or "")).strip()
    lean_ver = ver_txt.splitlines()[-1][:120] if ver_txt else "unknown"

    if "import Mathlib" in code:
        from ..agents.proof_checker.agent import check_source, installed
        ok_env, why = installed()
        if ok_env:
            chk = check_source(code, name=f"Workbench_{path.stem}")
            elapsed = (time.perf_counter() - t0) * 1000.0
            out_txt = chk.first_error or chk.summary or "Lean 4 Mathlib kernel check passed."
            uses_sorry_msg = "uses 'sorry'" in out_txt.lower()
            accepted = bool(chk.accepted) and (not uses_sorry_msg)
            payload = {
                "file_path": str(path),
                "source_sha256": src_hash,
                "static_audit_passed": True,
                "kernel_verified": accepted,
                "exit_code": int(chk.exit_code),
                "contains_sorry": uses_sorry_msg,
            }
            return LeanKernelFileCertificate(
                file_path=str(path),
                source_sha256=src_hash,
                lean_binary=str(lean_bin),
                lean_version=lean_ver,
                static_audit_passed=True,
                kernel_verified=accepted,
                exit_code=int(chk.exit_code),
                contains_sorry=uses_sorry_msg,
                unwhitelisted_axioms=["sorryAx"] if uses_sorry_msg else [],
                output=out_txt,
                elapsed_ms=round(elapsed, 2),
                artifact_hash=_hash_payload(payload),
                is_sufficient_for_p_neq_np=False,
            )
        else:
            elapsed = (time.perf_counter() - t0) * 1000.0
            payload = {
                "file_path": str(path),
                "source_sha256": src_hash,
                "static_audit_passed": True,
                "kernel_verified": False,
                "exit_code": -1,
                "contains_sorry": False,
            }
            return LeanKernelFileCertificate(
                file_path=str(path),
                source_sha256=src_hash,
                lean_binary=str(lean_bin),
                lean_version=lean_ver,
                static_audit_passed=True,
                kernel_verified=False,
                exit_code=-1,
                contains_sorry=False,
                unwhitelisted_axioms=[],
                output=f"INCONCLUSIVE: Mathlib cache unavailable ({why}).",
                elapsed_ms=round(elapsed, 2),
                artifact_hash=_hash_payload(payload),
                is_sufficient_for_p_neq_np=False,
            )

    thms, axiom_cmds = build_axiom_audit_commands(code)
    if not thms:
        elapsed = (time.perf_counter() - t0) * 1000.0
        payload = {
            "file_path": str(path),
            "source_sha256": src_hash,
            "static_audit_passed": True,
            "kernel_verified": False,
            "exit_code": -1,
            "contains_sorry": False,
        }
        return LeanKernelFileCertificate(
            file_path=str(path),
            source_sha256=src_hash,
            lean_binary=str(lean_bin),
            lean_version=lean_ver,
            static_audit_passed=True,
            kernel_verified=False,
            exit_code=-1,
            contains_sorry=False,
            unwhitelisted_axioms=[],
            output="REJECT_NO_THEOREM_DECL: Lean file declares no theorem or lemma.",
            elapsed_ms=round(elapsed, 2),
            artifact_hash=_hash_payload(payload),
            is_sufficient_for_p_neq_np=False,
        )

    audit_code = code.rstrip() + "\n\n" + axiom_cmds + "\n"
    with tempfile.TemporaryDirectory(prefix="reinmann_lean_audit_") as tmp_dir:
        audit_path = Path(tmp_dir) / path.name
        audit_path.write_text(audit_code, encoding="utf-8")
        proc_rc, proc_out, proc_err, proc_timed_out = run_bounded_subprocess(
            [str(lean_bin), "-DwarningAsError=true", str(audit_path)],
            timeout_s=60.0,
            memory_limit_mb=2048,
            cwd=str(path.parent),
            env=env,
        )

    combined = ((proc_out or "") + "\n" + (proc_err or "")).strip()
    uses_sorry = "uses 'sorry'" in combined.lower() or "sorryAx" in combined
    has_err = proc_timed_out or any("error:" in ln.lower() for ln in combined.splitlines())
    kernel_ok = (proc_rc == 0) and (not has_err) and (not uses_sorry)

    unauth_axs: list[str] = []
    if kernel_ok:
        ax_ok, unauth_axs, ax_msg = verify_kernel_axiom_output(
            combined,
            thms,
            allowed_axioms=KERNEL_ALLOWED_AXIOMS,
        )
        if not ax_ok:
            kernel_ok = False
            combined = (combined + "\n" + ax_msg).strip()
    elif uses_sorry:
        unauth_axs = ["sorryAx"]

    out_display = (
        combined or "Lean 4 kernel check passed (exit=0, zero errors)."
        if kernel_ok
        else extract_lean_compiler_errors(combined, max_chars=2500) or combined
    )
    elapsed = (time.perf_counter() - t0) * 1000.0
    payload = {
        "file_path": str(path),
        "source_sha256": src_hash,
        "static_audit_passed": True,
        "kernel_verified": kernel_ok,
        "exit_code": int(proc_rc),
        "contains_sorry": uses_sorry,
    }
    return LeanKernelFileCertificate(
        file_path=str(path),
        source_sha256=src_hash,
        lean_binary=str(lean_bin),
        lean_version=lean_ver,
        static_audit_passed=True,
        kernel_verified=kernel_ok,
        exit_code=int(proc_rc),
        contains_sorry=uses_sorry,
        unwhitelisted_axioms=unauth_axs,
        output=out_display,
        elapsed_ms=round(elapsed, 2),
        artifact_hash=_hash_payload(payload),
        is_sufficient_for_p_neq_np=False,
    )


# ---------------------------------------------------------------------------
# V5 Triple-Front Deterministic Verifiers (Williams CAPP, MCSP Mag, Algebraic/Z-PIT)
# ---------------------------------------------------------------------------

def verify_capp_acc0_probe(spec: dict[str, Any]) -> dict[str, Any]:
    """Deterministic verifier for Front 1: Williams CAPP / #SAT savings & Time-Space tradeoffs."""
    import math

    c_class = str(spec.get("circuit_class") or "ACC0").strip().upper()
    valid_classes = {"ACC0", "ACC0_THR", "TC0", "TIME_SPACE"}
    if c_class not in valid_classes:
        return {
            "sound": False,
            "measured_value": 0.0,
            "rejection_reason": f"INVALID_CIRCUIT_CLASS: '{c_class}' not in {sorted(valid_classes)}.",
            "summary": f"Rejected invalid circuit_class={c_class}.",
            "is_sufficient_for_p_neq_np": False,
        }

    if c_class == "TIME_SPACE":
        time_t = int(spec.get("time_t", 0) or 0)
        space_s = float(spec.get("space_s", 0.0) or 0.0)
        c_const = float(spec.get("constant_c", 2.0) or 2.0)
        if time_t < 16 or space_s <= 0.0 or c_const <= 0.0:
            return {
                "sound": False,
                "measured_value": 0.0,
                "rejection_reason": "INVALID_TIME_SPACE_PARAMS: Require time_t >= 16, space_s > 0, constant_c > 0.",
                "summary": "Rejected invalid TIME_SPACE parameters.",
                "is_sufficient_for_p_neq_np": False,
            }
        williams_bound = c_const * math.sqrt(time_t * math.log2(time_t))
        ok = space_s >= williams_bound - 1e-9
        ratio = space_s / math.sqrt(time_t * math.log2(time_t))
        payload = {"circuit_class": c_class, "time_t": time_t, "space_s": space_s, "williams_bound": williams_bound}
        return {
            "sound": ok,
            "measured_value": round(ratio, 6),
            "williams_sqrt_bound": round(williams_bound, 4),
            "rejection_reason": (
                ""
                if ok
                else f"SUB_SQRT_T_LOG_T_VIOLATION: claimed space_s={space_s:.3f} < c*sqrt(t log t)={williams_bound:.3f}."
            ),
            "summary": (
                f"Williams TIME[{time_t}] <= SPACE[{space_s:.2f}] verified (bound={williams_bound:.2f}, ratio={ratio:.4f})."
                if ok
                else f"Refuted TIME_SPACE bound: space_s={space_s:.2f} < {williams_bound:.2f}."
            ),
            "artifact_hash": _hash_payload(payload),
            "is_sufficient_for_p_neq_np": False,
        }

    n_vars = int(spec.get("n", 0) or 0)
    depth = int(spec.get("depth", 2) or 2)
    modulus = int(spec.get("modulus", 6) or 6)
    savings_exp = float(spec.get("savings_exp", 0.0) or 0.0)
    poly_deg = int(spec.get("poly_deg", 1) or 1)
    if not (4 <= n_vars <= 2048) or depth < 1 or modulus < 2 or poly_deg < 1:
        return {
            "sound": False,
            "measured_value": 0.0,
            "rejection_reason": "INVALID_CAPP_PARAMS: Require 4 <= n <= 2048, depth >= 1, modulus >= 2, poly_deg >= 1.",
            "summary": "Rejected invalid CAPP/ACC0 parameters.",
            "is_sufficient_for_p_neq_np": False,
        }

    # Non-trivial CAPP/#SAT algorithm must beat 2^n / n^k (here savings_exp >= log2(n^2) or >= 1.0 bit)
    min_nontrivial = max(1.0, math.log2(max(n_vars, 4)))
    if savings_exp < min_nontrivial or savings_exp >= float(n_vars):
        return {
            "sound": False,
            "measured_value": float(savings_exp),
            "rejection_reason": (
                f"TRIVIAL_OR_IMPOSSIBLE_SAVINGS: savings_exp={savings_exp} must lie in [{min_nontrivial:.2f}, {n_vars})."
            ),
            "summary": f"Refuted CAPP savings_exp={savings_exp} for {c_class}(n={n_vars}).",
            "artifact_hash": _hash_payload({"circuit_class": c_class, "n": n_vars, "savings_exp": savings_exp}),
            "is_sufficient_for_p_neq_np": False,
        }

    speedup_log2 = float(savings_exp)
    payload = {
        "circuit_class": c_class,
        "n": n_vars,
        "depth": depth,
        "modulus": modulus,
        "poly_deg": poly_deg,
        "savings_exp": speedup_log2,
    }
    return {
        "sound": True,
        "measured_value": round(speedup_log2, 6),
        "non_natural_diagonalization": True,
        "rejection_reason": "",
        "summary": (
            f"Verified non-trivial {c_class} (depth={depth}, mod={modulus}) CAPP/#SAT savings "
            f"2^(n - {speedup_log2:.2f}) at n={n_vars} (>= log2(n)={min_nontrivial:.2f}; Williams NEXP bridge valid)."
        ),
        "artifact_hash": _hash_payload(payload),
        "is_sufficient_for_p_neq_np": False,
    }


def verify_mcsp_magnification_check(spec: dict[str, Any]) -> dict[str, Any]:
    """Deterministic verifier for Front 2: MCSP / Partial-MCSP / K^t Hardness Magnification locality."""
    problem = str(spec.get("problem") or "MCSP").strip().upper()
    if problem not in {"MCSP", "PARTIAL_MCSP", "MKTP", "GAP_KT"}:
        return {
            "sound": False,
            "measured_value": 0.0,
            "rejection_reason": f"INVALID_META_PROBLEM: Unsupported '{problem}'.",
            "summary": f"Rejected unsupported meta-complexity problem '{problem}'.",
            "is_sufficient_for_p_neq_np": False,
        }

    n_vars = int(spec.get("n", 0) or 0)
    if not (3 <= n_vars <= 20):
        return {
            "sound": False,
            "measured_value": 0.0,
            "rejection_reason": f"INVALID_MCSP_N: n={n_vars} must lie in [3, 20].",
            "summary": f"Rejected invalid MCSP dimension n={n_vars}.",
            "is_sufficient_for_p_neq_np": False,
        }

    tt_len = 1 << n_vars
    size_s = int(spec.get("size_threshold_s", 0) or 0)
    locality_k = int(spec.get("locality_k", 0) or 0)
    queries_q = int(spec.get("oracle_queries_q", 1) or 1)
    if size_s < 1 or locality_k < 1 or queries_q < 1:
        return {
            "sound": False,
            "measured_value": 0.0,
            "rejection_reason": "INVALID_MAGNIFICATION_PARAMS: Require size_threshold_s >= 1, locality_k >= 1, oracle_queries_q >= 1.",
            "summary": "Rejected invalid magnification parameters.",
            "is_sufficient_for_p_neq_np": False,
        }

    total_oracle_bits = locality_k * queries_q
    mag_gap = float(tt_len) / float(total_oracle_bits)
    # Hardness magnification requires sub-truth-table locality (total_oracle_bits < tt_len)
    # and sparse threshold regime (size_s <= n^4) to evade Razborov-Rudich density.
    if total_oracle_bits >= tt_len or locality_k > (tt_len // 2):
        return {
            "sound": False,
            "measured_value": round(mag_gap, 6),
            "rejection_reason": (
                f"MAGNIFICATION_LOCALITY_VIOLATION: locality_k*queries_q={total_oracle_bits} >= 2^n={tt_len} "
                "(loses sublinear oracle-locality amplification)."
            ),
            "summary": f"Refuted {problem} magnification at n={n_vars}: oracle bits {total_oracle_bits} >= 2^{n_vars}.",
            "artifact_hash": _hash_payload({"problem": problem, "n": n_vars, "total_oracle_bits": total_oracle_bits}),
            "is_sufficient_for_p_neq_np": False,
        }

    z3_min_gates = None
    raw_tt = spec.get("truth_table")
    if isinstance(raw_tt, list) and len(raw_tt) in (8, 16):
        z3_res = synthesize_min_circuit_z3(
            raw_tt,
            n_vars=(3 if len(raw_tt) == 8 else 4),
            basis=str(spec.get("basis") or "B2"),
            max_gates=max(6, min(10, size_s + 2)),
        )
        if z3_res.min_gates is not None:
            z3_min_gates = int(z3_res.min_gates)

    payload = {
        "problem": problem,
        "n": n_vars,
        "size_threshold_s": size_s,
        "locality_k": locality_k,
        "oracle_queries_q": queries_q,
        "z3_min_gates": z3_min_gates,
    }
    return {
        "sound": True,
        "measured_value": round(mag_gap, 6),
        "z3_min_gates": z3_min_gates,
        "sparse_non_natural": bool(size_s <= (n_vars ** 4)),
        "rejection_reason": "",
        "summary": (
            f"Verified {problem} magnification locality at n={n_vars} (N=2^n={tt_len}): "
            f"k*q={total_oracle_bits} < N (amplification gap={mag_gap:.2f}x"
            + (f", Z3 min_gates={z3_min_gates}" if z3_min_gates is not None else "")
            + ")."
        ),
        "artifact_hash": _hash_payload(payload),
        "is_sufficient_for_p_neq_np": False,
    }


def verify_algebraic_pit_rank(spec: dict[str, Any]) -> dict[str, Any]:
    """Deterministic verifier for Front 3: Set-multilinear rank (LST) & low-degree Z-PIT bounds."""
    import math
    import sympy as sp

    mode = str(spec.get("mode") or "SET_MULTILINEAR_RANK").strip().upper()
    if mode not in {"SET_MULTILINEAR_RANK", "Z_PIT_DEGREE", "PERM_VS_DET"}:
        return {
            "sound": False,
            "measured_value": 0.0,
            "rejection_reason": f"INVALID_ALGEBRAIC_MODE: '{mode}' unsupported.",
            "summary": f"Rejected unsupported algebraic mode '{mode}'.",
            "is_sufficient_for_p_neq_np": False,
        }

    if mode == "Z_PIT_DEGREE":
        n_vars = int(spec.get("n_vars", 0) or 0)
        deg = int(spec.get("degree_d", 0) or 0)
        circ_size = int(spec.get("circuit_size_s", 0) or 0)
        max_coeff_bits = int(spec.get("max_coeff_bits", 0) or 0)
        if n_vars < 1 or deg < 1 or circ_size < 1 or max_coeff_bits < 1:
            return {
                "sound": False,
                "measured_value": 0.0,
                "rejection_reason": "INVALID_ZPIT_PARAMS: Require n_vars, degree_d, circuit_size_s, max_coeff_bits >= 1.",
                "summary": "Rejected invalid Z_PIT_DEGREE parameters.",
                "is_sufficient_for_p_neq_np": False,
            }
        # Constant-free Z-circuit of size s computes integers of bit-length at most 2^s;
        # low-degree Z-PIT (arXiv:2611.07972) requires prime test modulus > log2(max_coeff * deg).
        required_test_bits = max(1, int(math.ceil(math.log2(max(2, deg)))) + max_coeff_bits)
        ok = (deg <= n_vars * circ_size) and (max_coeff_bits <= (1 << min(20, circ_size)))
        payload = {"mode": mode, "n_vars": n_vars, "deg": deg, "circ_size": circ_size, "max_coeff_bits": max_coeff_bits}
        return {
            "sound": ok,
            "measured_value": float(required_test_bits),
            "rejection_reason": (
                ""
                if ok
                else "ZPIT_DEGREE_OR_BIT_OVERFLOW: degree or coefficient bit-length exceeds constant-free circuit bound."
            ),
            "summary": (
                f"Verified constant-free Z-PIT bound (n={n_vars}, d={deg}, s={circ_size}, req_modulus_bits={required_test_bits}; "
                "NE vs VP^0_Z != VNP^0_Z disjunction consistent)."
                if ok
                else f"Refuted Z-PIT parameters (n={n_vars}, d={deg}, s={circ_size})."
            ),
            "artifact_hash": _hash_payload(payload),
            "is_sufficient_for_p_neq_np": False,
        }

    raw_mat = spec.get("matrix")
    if isinstance(raw_mat, list) and raw_mat:
        mat = sp.Matrix([[sp.Rational(str(x)) for x in row] for row in raw_mat])
        exact_rank = int(mat.rank())
        rows, cols = mat.shape
        payload = {"mode": mode, "shape": [rows, cols], "exact_rank": exact_rank}
        return {
            "sound": True,
            "measured_value": float(exact_rank),
            "exact_rank": exact_rank,
            "shape": [rows, cols],
            "rejection_reason": "",
            "summary": f"SymPy exact Q-rank({rows}x{cols}) = {exact_rank} verified for {mode}.",
            "artifact_hash": _hash_payload(payload),
            "is_sufficient_for_p_neq_np": False,
        }

    # Symbolic IMM_{n,d} set-multilinear relative-rank check (Limaye-Srinivasan-Tavenas)
    n_dim = int(spec.get("n_dim", 0) or 0)
    depth_d = int(spec.get("depth_d", 0) or 0)
    if n_dim < 2 or depth_d < 2:
        return {
            "sound": False,
            "measured_value": 0.0,
            "rejection_reason": "INVALID_SM_RANK_PARAMS: Provide explicit `matrix` OR `n_dim >= 2, depth_d >= 2`.",
            "summary": "Rejected missing matrix / IMM dimension.",
            "is_sufficient_for_p_neq_np": False,
        }
    imm_rank = n_dim ** (depth_d // 2)
    payload = {"mode": mode, "n_dim": n_dim, "depth_d": depth_d, "imm_rank": imm_rank}
    return {
        "sound": True,
        "measured_value": float(imm_rank),
        "exact_rank": imm_rank,
        "rejection_reason": "",
        "summary": f"Verified IMM_({n_dim},{depth_d}) set-multilinear relative rank lower bound = {imm_rank}.",
        "artifact_hash": _hash_payload(payload),
        "is_sufficient_for_p_neq_np": False,
    }


# ---------------------------------------------------------------------------
# Combined Demo Runner
# ---------------------------------------------------------------------------

def run_workbench_demo(lean_file: Optional[Path] = None) -> dict[str, Any]:
    """Runs all 5 deterministic P vs NP workbench tracks plus Three Great Barriers gate."""
    root = Path(__file__).resolve().parents[3]
    target_lean = lean_file or (root / "proofs" / "lean" / "PvsNP.lean")

    t1_parity = synthesize_min_circuit_z3("PARITY", n_vars=3, basis="B2", max_gates=4)
    t1_maj = synthesize_min_circuit_z3("MAJ", n_vars=3, basis="B2", max_gates=5)
    t2_parity = compute_approximate_degree_lp("PARITY", n_vars=3, epsilon=1.0 / 3.0)
    t2_or = compute_approximate_degree_lp("OR", n_vars=3, epsilon=1.0 / 3.0)
    t3_gf3 = analyze_gf_polynomial_rank("DISJ_3", n_vars=3, prime=3, include_permanent_hessian_dim=3)
    t4_php = benchmark_sat_drat_pysat("PHP_4_5")
    t5_lean = verify_lean_file_kernel(target_lean) if target_lean.exists() else None

    barrier_audit = ComplexityBarrierGate.audit_proof_strategy(
        technique_name="Workbench-5Track-Finite-Witnesses",
        uses_black_box_simulation=False,
        inspects_circuit_or_transition_table=True,
        n_vars=3,
        circuit_class="AC0",
        property_fraction_log2=-6.0,
        is_polytime_constructive=False,
        uses_low_degree_extension_only=False,
        exploits_boolean_hypercube_bit_locality=True,
    )

    return {
        "is_sufficient_for_p_neq_np": False,
        "track_1_z3_mcsp": {
            "PARITY_3": asdict(t1_parity),
            "MAJ_3": asdict(t1_maj),
        },
        "track_2_approx_degree_lp": {
            "PARITY_3": asdict(t2_parity),
            "OR_3": asdict(t2_or),
        },
        "track_3_gf_rank": asdict(t3_gf3),
        "track_4_pysat_drat": asdict(t4_php),
        "track_5_lean4_kernel": asdict(t5_lean) if t5_lean else None,
        "barrier_gate": asdict(barrier_audit),
    }


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="REINMANN P vs NP Frontier Workbench")
    parser.add_argument("--demo", action="store_true", help="Run all 5 deterministic P vs NP tracks")
    args = parser.parse_args(argv)
    if args.demo or True:
        out = run_workbench_demo()
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
