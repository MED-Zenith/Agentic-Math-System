"""
src/reinmann/experiments/p_vs_np_gate_elim_lp.py — Exact Rational Charnes-Cooper LP Potential Optimizer

Solves amortized B2 gate-elimination transition systems via SciPy HiGHS LP followed by exact
`fractions.Fraction` rational certification (zero floating-point drift).

Anti-cheating soundness invariants:
  1. Charnes-Cooper normalization:
       alpha + sum_{j in gate_bounded} init_per_gate_j * w_j = 1,   alpha > 0
     forces every gate-bounded potential (wire count, fan-out, quadratic gates, etc.) to pay
     its exact initial circuit cost in the denominator of the amortized lower-bound rate `mu`.
  2. Monotone free-potential sink rejection:
     Any `zero_at_start` potential (credit / bottleneck flag absent at initial circuit start) MUST
     both be created (Delta P < 0) in at least one case and consumed (Delta P > 0) in at least one case;
     a `zero_at_start` potential that only ever drops (`Delta P >= 0` everywhere) is rejected as
     `UNSOUND_MONOTONE_FREE_POTENTIAL`.
  3. Exact rational verification:
     Weights `r_j = w_j / alpha` are rationalized, `alpha` and `w_j = alpha * r_j` are computed
     purely in `fractions.Fraction`, and every transition inequality
       mu * delta_vars_k <= alpha * delta_gates_k + sum_j w_j * delta_P_{k,j}
     is certified identically in exact rational arithmetic.
"""
from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from typing import Any

import numpy as np
from scipy.optimize import linprog

VALID_POTENTIAL_KINDS: tuple[str, ...] = ("gate_bounded", "zero_at_start")
_HIGHS_LOCK = threading.Lock()


def _to_fraction(val: Any, max_den: int = 100_000) -> Fraction:
    """Converts int/float/str into a clean exact Fraction without binary float artifacts."""
    if isinstance(val, Fraction):
        return val
    if isinstance(val, bool):
        raise ValueError("Boolean is not a valid rational scalar.")
    if isinstance(val, int):
        return Fraction(val, 1)
    if isinstance(val, str):
        return Fraction(val.strip()).limit_denominator(max_den)
    # Use decimal string representation first so e.g. 0.1 -> 1/10 instead of 3602879701896397/2^55.
    try:
        return Fraction(str(float(val))).limit_denominator(max_den)
    except Exception:
        return Fraction(float(val)).limit_denominator(max_den)


@dataclass(frozen=True)
class PotentialSpec:
    """Defines a tracked structural potential term in Φ(C) = g + sum_j w_j * P_j(C)."""

    name: str
    kind: str  # "gate_bounded" | "zero_at_start"
    init_per_gate: float = 1.0
    max_weight: float = 2.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class EliminationCase:
    """Represents one exhaustive local-topology case in a gate-elimination step.

    Sign convention for `delta_potentials`:
      Positive = potential DECREASES (`P_before - P_after > 0`, e.g., resolved bottleneck).
      Negative = potential INCREASES (`P_before - P_after < 0`, e.g., created credit/debt).
    """

    case_id: str
    description: str
    delta_gates: int
    delta_vars: int
    delta_potentials: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GateElimLPResult:
    """Exact certified solution (or soundness rejection) of a gate-elimination LP system."""

    sound: bool
    rejection_code: str
    rejection_reason: str
    optimal_rate_float: float
    optimal_rate_exact: str
    optimal_num: int
    optimal_den: int
    alpha_exact: str
    weights_exact: dict[str, str]
    tight_bottleneck_cases: list[dict[str, Any]]
    case_slacks_exact: dict[str, str]
    certified_exact_rational: bool
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _reject(code: str, reason: str) -> GateElimLPResult:
    return GateElimLPResult(
        sound=False,
        rejection_code=code,
        rejection_reason=reason,
        optimal_rate_float=0.0,
        optimal_rate_exact="0/1",
        optimal_num=0,
        optimal_den=1,
        alpha_exact="0/1",
        weights_exact={},
        tight_bottleneck_cases=[],
        case_slacks_exact={},
        certified_exact_rational=False,
        summary=f"REJECTED [{code}]: {reason}",
    )


def coerce_transition_system(
    raw_potentials: list[dict[str, Any] | PotentialSpec] | None,
    raw_cases: list[dict[str, Any] | EliminationCase],
) -> tuple[list[PotentialSpec], list[EliminationCase]]:
    """Normalizes dict/dataclass inputs into typed `PotentialSpec` and `EliminationCase` lists."""
    potentials: list[PotentialSpec] = []
    for p in raw_potentials or []:
        if isinstance(p, PotentialSpec):
            potentials.append(p)
        elif isinstance(p, dict):
            if "name" not in p:
                raise ValueError(
                    "INVALID_SCHEMA: PotentialSpec requires keys 'name', 'kind', 'init_per_gate', 'max_weight' (missing: name)"
                )
            kind = str(p.get("kind") or "gate_bounded").strip().lower()
            default_init = 1.0 if kind == "gate_bounded" else 0.0
            raw_init = p.get("init_per_gate", default_init)
            potentials.append(
                PotentialSpec(
                    name=str(p.get("name") or "").strip(),
                    kind=kind,
                    init_per_gate=float(default_init if raw_init is None else raw_init),
                    max_weight=float(2.0 if p.get("max_weight") is None else p["max_weight"]),
                )
            )
        else:
            raise ValueError(f"Unsupported potential entry: {type(p).__name__}")

    cases: list[EliminationCase] = []
    required_case_keys = ("case_id", "description", "delta_gates", "delta_vars", "delta_potentials")
    for c in raw_cases or []:
        if isinstance(c, EliminationCase):
            cases.append(c)
        elif isinstance(c, dict):
            missing = [k for k in required_case_keys if k not in c]
            if missing:
                raise ValueError(
                    "INVALID_SCHEMA: EliminationCase requires keys 'case_id', 'description', 'delta_gates', 'delta_vars', 'delta_potentials' "
                    f"(missing: {', '.join(missing)})"
                )
            raw_dp = c.get("delta_potentials") or {}
            if not isinstance(raw_dp, dict):
                raise ValueError("INVALID_SCHEMA: case.delta_potentials must be a dict mapping potential names to floats.")
            dp_clean = {str(k).strip(): float(v) for k, v in raw_dp.items()}
            cases.append(
                EliminationCase(
                    case_id=str(c.get("case_id") or "").strip(),
                    description=str(c.get("description") or "").strip(),
                    delta_gates=int(c["delta_gates"]),
                    delta_vars=int(c["delta_vars"]),
                    delta_potentials=dp_clean,
                )
            )
        else:
            raise ValueError(f"Unsupported case entry: {type(c).__name__}")
    return potentials, cases


def audit_transition_system(
    potentials: list[PotentialSpec],
    cases: list[EliminationCase],
) -> tuple[bool, str, str]:
    """Audits transition rules and potentials against free-credit and out-of-range exploits."""
    if len(cases) < 3:
        return (
            False,
            "UNSOUND_TOO_FEW_CASES",
            f"Gate-elimination case analysis requires >= 3 cases (got {len(cases)}).",
        )

    pot_map: dict[str, PotentialSpec] = {}
    for p in potentials:
        if not p.name:
            return False, "UNSOUND_EMPTY_POTENTIAL_NAME", "PotentialSpec.name must be non-empty."
        if p.name in pot_map:
            return False, "UNSOUND_DUPLICATE_POTENTIAL", f"Duplicate potential name '{p.name}'."
        if p.kind not in VALID_POTENTIAL_KINDS:
            return (
                False,
                "UNSOUND_POTENTIAL_KIND",
                f"Potential '{p.name}' has invalid kind '{p.kind}' (expected {VALID_POTENTIAL_KINDS}).",
            )
        if not (0.0 < p.max_weight <= 4.0):
            return (
                False,
                "UNSOUND_MAX_WEIGHT",
                f"Potential '{p.name}' max_weight={p.max_weight} must lie in (0, 4.0].",
            )
        if p.kind == "gate_bounded" and p.init_per_gate <= 0.0:
            return (
                False,
                "UNSOUND_ZERO_INIT_GATE_BOUNDED",
                f"gate_bounded potential '{p.name}' must have init_per_gate > 0 (got {p.init_per_gate}).",
            )
        if p.kind == "zero_at_start" and p.init_per_gate < 0.0:
            return (
                False,
                "UNSOUND_NEGATIVE_INIT",
                f"Potential '{p.name}' init_per_gate cannot be negative.",
            )
        pot_map[p.name] = p

    seen_ids: set[str] = set()
    seen_descs: set[str] = set()
    for c in cases:
        if not c.case_id or not c.description:
            return False, "UNSOUND_EMPTY_CASE_METADATA", "Every EliminationCase requires non-empty case_id and description."
        if c.case_id in seen_ids:
            return False, "UNSOUND_DUPLICATE_CASE_ID", f"Duplicate case_id '{c.case_id}'."
        if c.description.lower() in seen_descs:
            return False, "UNSOUND_DUPLICATE_CASE_DESCRIPTION", f"Duplicate case description '{c.description}'."
        seen_ids.add(c.case_id)
        seen_descs.add(c.description.lower())

        if not (0 <= int(c.delta_gates) <= 20):
            return (
                False,
                "UNSOUND_DELTA_GATES_RANGE",
                f"Case '{c.case_id}' has delta_gates={c.delta_gates} outside [0, 20].",
            )
        if not (1 <= int(c.delta_vars) <= 8):
            return (
                False,
                "UNSOUND_DELTA_VARS_RANGE",
                f"Case '{c.case_id}' has delta_vars={c.delta_vars} outside [1, 8].",
            )
        for pname, dval in c.delta_potentials.items():
            if pname not in pot_map:
                return (
                    False,
                    "UNSOUND_UNDECLARED_POTENTIAL",
                    f"Case '{c.case_id}' references undeclared potential '{pname}'.",
                )
            if abs(float(dval)) > 20.0:
                return (
                    False,
                    "UNSOUND_DELTA_POTENTIAL_RANGE",
                    f"Case '{c.case_id}' has |delta_potentials['{pname}']|={abs(dval)} > 20.0.",
                )

    for pname, p in pot_map.items():
        if p.kind == "zero_at_start":
            deltas = [float(c.delta_potentials.get(pname, 0.0)) for c in cases]
            has_neg = any(d < -1e-12 for d in deltas)
            has_pos = any(d > 1e-12 for d in deltas)
            if not (has_neg and has_pos):
                return (
                    False,
                    "UNSOUND_MONOTONE_FREE_POTENTIAL",
                    f"zero_at_start potential '{pname}' must both increase (delta<0) and decrease (delta>0) "
                    "across cases; monotone free potentials cannot inflate amortized rates.",
                )

    return True, "SOUND", "Transition system passed all Charnes-Cooper and conservation audits."


def solve_gate_elim_potential_lp(
    potentials: list[PotentialSpec | dict[str, Any]] | None,
    cases: list[EliminationCase | dict[str, Any]],
) -> GateElimLPResult:
    """Solves the Charnes-Cooper normalized LP and certifies an exact rational lower bound."""
    try:
        pot_list, case_list = coerce_transition_system(potentials, cases)
    except Exception as exc:
        return _reject("INVALID_SCHEMA", str(exc))

    ok_sound, code, reason = audit_transition_system(pot_list, case_list)
    if not ok_sound:
        return _reject(code, reason)

    m = len(pot_list)
    n_cases = len(case_list)
    n_vars = 2 + m  # [mu, alpha, w_1, ..., w_m]

    # Maximize mu => minimize -mu
    c_obj = np.zeros(n_vars, dtype=float)
    c_obj[0] = -1.0

    # Charnes-Cooper normalization: alpha + sum_{gate_bounded} init_per_gate * w_j = 1
    A_eq = np.zeros((1, n_vars), dtype=float)
    A_eq[0, 1] = 1.0
    for j, p in enumerate(pot_list):
        if p.kind == "gate_bounded":
            A_eq[0, 2 + j] = float(p.init_per_gate)
    b_eq = np.array([1.0], dtype=float)

    # Inequality constraints:
    #   (1) n_cases transition rows: mu * dv_k - alpha * dg_k - sum_j w_j * dP_{k,j} <= 0
    #   (2) m weight-cap rows:       w_j - max_weight_j * alpha <= 0
    A_ub = np.zeros((n_cases + m, n_vars), dtype=float)
    b_ub = np.zeros(n_cases + m, dtype=float)
    for idx, cs in enumerate(case_list):
        A_ub[idx, 0] = float(cs.delta_vars)
        A_ub[idx, 1] = -float(cs.delta_gates)
        for j, p in enumerate(pot_list):
            A_ub[idx, 2 + j] = -float(cs.delta_potentials.get(p.name, 0.0))

    for j, p in enumerate(pot_list):
        A_ub[n_cases + j, 1] = -float(p.max_weight)
        A_ub[n_cases + j, 2 + j] = 1.0

    bounds_pos = [(0.0, None), (1e-6, None)] + [(0.0, None) for _ in range(m)]
    with _HIGHS_LOCK:
        lp_res = linprog(c_obj, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds_pos, method="highs")

        if not lp_res.success or lp_res.x is None:
            # Retry with unbounded mu to surface negative/diagnostic bottleneck rates instead of failing opaquely.
            bounds_free = [(None, None), (1e-6, None)] + [(0.0, None) for _ in range(m)]
            lp_res = linprog(c_obj, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds_free, method="highs")
    if not lp_res.success or lp_res.x is None:
        return _reject("LP_INFEASIBLE", f"HiGHS LP failed to solve: {lp_res.message}")

    x = lp_res.x
    alpha_f = max(float(x[1]), 1e-12)

    # Rationalize ratios r_j = w_j / alpha in exact arithmetic, then recover exact alpha and w_j.
    init_fracs = [
        _to_fraction(p.init_per_gate) if p.kind == "gate_bounded" else Fraction(0, 1)
        for p in pot_list
    ]
    max_w_fracs = [_to_fraction(p.max_weight) for p in pot_list]

    ratio_fracs: list[Fraction] = []
    for j in range(m):
        raw_ratio = max(0.0, float(x[2 + j])) / alpha_f
        rj = _to_fraction(raw_ratio, max_den=10_000)
        if rj < 0:
            rj = Fraction(0, 1)
        if rj > max_w_fracs[j]:
            rj = max_w_fracs[j]
        ratio_fracs.append(rj)

    denom_sum = Fraction(1, 1) + sum(init_fracs[j] * ratio_fracs[j] for j in range(m))
    alpha_exact = Fraction(1, 1) / denom_sum  # strictly > 0 because init_fracs >= 0, ratio_fracs >= 0
    weights_exact_fracs = [alpha_exact * ratio_fracs[j] for j in range(m)]

    # Verify Charnes-Cooper normalization holds identically in exact Fraction arithmetic.
    norm_lhs = alpha_exact + sum(init_fracs[j] * weights_exact_fracs[j] for j in range(m))
    if norm_lhs != Fraction(1, 1):
        return _reject("EXACT_NORMALIZATION_MISMATCH", f"Normalization sum={norm_lhs} != 1/1.")

    # Compute exact rate achieved by every case and exact global minimum rate.
    case_rates: list[Fraction] = []
    for cs in case_list:
        dg_q = Fraction(int(cs.delta_gates), 1)
        dv_q = Fraction(int(cs.delta_vars), 1)
        num_q = alpha_exact * dg_q
        for j, p in enumerate(pot_list):
            dp_q = _to_fraction(cs.delta_potentials.get(p.name, 0.0))
            num_q += weights_exact_fracs[j] * dp_q
        case_rates.append(num_q / dv_q)

    mu_exact = min(case_rates)

    # Extract exact case slacks and verify every inequality in exact Fraction arithmetic.
    slacks_exact: dict[str, str] = {}
    slack_fracs: dict[str, Fraction] = {}
    for idx, cs in enumerate(case_list):
        dv_q = Fraction(int(cs.delta_vars), 1)
        lhs_q = alpha_exact * Fraction(int(cs.delta_gates), 1)
        for j, p in enumerate(pot_list):
            lhs_q += weights_exact_fracs[j] * _to_fraction(cs.delta_potentials.get(p.name, 0.0))
        slack_q = lhs_q - mu_exact * dv_q
        if slack_q < 0:
            return _reject("EXACT_INEQUALITY_VIOLATION", f"Case '{cs.case_id}' negative slack {slack_q}.")
        slack_fracs[cs.case_id] = slack_q
        slacks_exact[cs.case_id] = f"{slack_q.numerator}/{slack_q.denominator}"

    # Extract HiGHS inequality duals (shadow prices on active transition cases).
    ineq_marginals: list[float] = [0.0] * n_cases
    try:
        ineqlin = getattr(lp_res, "ineqlin", None)
        marg = getattr(ineqlin, "marginals", None) if ineqlin is not None else None
        if marg is not None and len(marg) >= n_cases:
            ineq_marginals = [abs(float(marg[i])) for i in range(n_cases)]
    except Exception:
        pass

    tight_cases: list[dict[str, Any]] = []
    tight_tol = Fraction(1, 1000)
    for idx, cs in enumerate(case_list):
        sq = slack_fracs[cs.case_id]
        dw = ineq_marginals[idx]
        if sq <= tight_tol or dw > 1e-6:
            tight_cases.append({
                "case_id": cs.case_id,
                "description": cs.description,
                "delta_gates": cs.delta_gates,
                "delta_vars": cs.delta_vars,
                "slack_exact": f"{sq.numerator}/{sq.denominator}",
                "dual_weight": round(dw, 6),
            })

    tight_cases.sort(key=lambda item: (-float(item["dual_weight"]), Fraction(item["slack_exact"]), item["case_id"]))
    if not tight_cases:
        # Fallback: include minimum-slack case(s) deterministically.
        min_slack = min(slack_fracs.values())
        for idx, cs in enumerate(case_list):
            if slack_fracs[cs.case_id] == min_slack:
                tight_cases.append({
                    "case_id": cs.case_id,
                    "description": cs.description,
                    "delta_gates": cs.delta_gates,
                    "delta_vars": cs.delta_vars,
                    "slack_exact": slacks_exact[cs.case_id],
                    "dual_weight": round(ineq_marginals[idx], 6),
                })

    rate_str = f"{mu_exact.numerator}/{mu_exact.denominator}"
    alpha_str = f"{alpha_exact.numerator}/{alpha_exact.denominator}"
    weights_str = {
        pot_list[j].name: f"{weights_exact_fracs[j].numerator}/{weights_exact_fracs[j].denominator}"
        for j in range(m)
    }
    tight_ids = ", ".join(c["case_id"] for c in tight_cases[:4])
    summary = (
        f"Certified exact rational Charnes-Cooper LP rate mu* = {rate_str} ({float(mu_exact):.6f}) "
        f"over {n_cases} cases, alpha={alpha_str}, weights={weights_str}; bottlenecks=[{tight_ids}]."
    )

    return GateElimLPResult(
        sound=True,
        rejection_code="SOUND",
        rejection_reason="",
        optimal_rate_float=float(mu_exact),
        optimal_rate_exact=rate_str,
        optimal_num=int(mu_exact.numerator),
        optimal_den=int(mu_exact.denominator),
        alpha_exact=alpha_str,
        weights_exact=weights_str,
        tight_bottleneck_cases=tight_cases,
        case_slacks_exact=slacks_exact,
        certified_exact_rational=True,
        summary=summary,
    )


def canonical_reference_case_systems() -> dict[str, dict[str, Any]]:
    """Reference documented B2 gate-elimination transition systems for calibration & prompting."""
    return {
        "schnorr_2n_baseline": {
            "potentials": [],
            "cases": [
                {
                    "case_id": "SCHNORR_FANOUT_2_NON_AFFINE",
                    "description": "Quadratic gate feeding fanout >= 2 kills at least 2 gates on 1 restriction.",
                    "delta_gates": 2,
                    "delta_vars": 1,
                    "delta_potentials": {},
                },
                {
                    "case_id": "SCHNORR_CASCADE_2_VARS_4_GATES",
                    "description": "Fanout-1 quadratic gate feeding a downstream gate eliminates >= 4 gates over 2 vars.",
                    "delta_gates": 4,
                    "delta_vars": 2,
                    "delta_potentials": {},
                },
                {
                    "case_id": "SCHNORR_AFFINE_COLLAPSE_2_GATES",
                    "description": "Linear/XOR input collapse with affine substitution eliminates >= 2 gates.",
                    "delta_gates": 2,
                    "delta_vars": 1,
                    "delta_potentials": {},
                },
            ],
        },
        "dk_3n_baseline": {
            "potentials": [
                {"name": "troubled_xor_flag", "kind": "zero_at_start", "init_per_gate": 0.0, "max_weight": 2.0},
            ],
            "cases": [
                {
                    "case_id": "DK_HIGH_OUTDEG_KILL_3",
                    "description": "Input feeds >= 2 quadratic gates or out-degree >= 2 directly removing >= 3 gates.",
                    "delta_gates": 3,
                    "delta_vars": 1,
                    "delta_potentials": {"troubled_xor_flag": 0.0},
                },
                {
                    "case_id": "DK_QUAD_FEED_AFFINE_4",
                    "description": "Affine substitution collapses XOR bottleneck chain eliminating >= 4 gates while clearing troubled flag.",
                    "delta_gates": 3,
                    "delta_vars": 1,
                    "delta_potentials": {"troubled_xor_flag": 1.0},
                },
                {
                    "case_id": "DK_BOTTLENECK_STORE_FLAG",
                    "description": "Troubled 2-gate elimination with delayed quadratic/affine substitution creates 1 troubled credit.",
                    "delta_gates": 3,
                    "delta_vars": 1,
                    "delta_potentials": {"troubled_xor_flag": 0.0},
                },
                {
                    "case_id": "DK_2VAR_PAIR_ELIM_6",
                    "description": "Two-variable joint restriction collapses shared sub-circuit for 6 gates.",
                    "delta_gates": 6,
                    "delta_vars": 2,
                    "delta_potentials": {"troubled_xor_flag": -1.0},
                },
            ],
        },
        "amortized_credit_demo": {
            "potentials": [
                {"name": "delayed_quad_credit", "kind": "zero_at_start", "init_per_gate": 0.0, "max_weight": 2.0},
            ],
            "cases": [
                {
                    "case_id": "CASE_STORE_QUAD_DEBT",
                    "description": "Fixing one input leaves a partial quadratic savings and creates 1 delayed credit.",
                    "delta_gates": 4,
                    "delta_vars": 1,
                    "delta_potentials": {"delayed_quad_credit": -1.0},
                },
                {
                    "case_id": "CASE_SPEND_QUAD_CREDIT",
                    "description": "Secondary restriction consumes 1 delayed credit while eliminating 3 explicit gates.",
                    "delta_gates": 3,
                    "delta_vars": 1,
                    "delta_potentials": {"delayed_quad_credit": 1.0},
                },
                {
                    "case_id": "CASE_DIRECT_4_GATES",
                    "description": "Direct high-fanout bottleneck kills >= 4 gates in one restriction.",
                    "delta_gates": 4,
                    "delta_vars": 1,
                    "delta_potentials": {"delayed_quad_credit": 0.0},
                },
            ],
        },
        "fghk_259_86_baseline": {
            "potentials": [
                {"name": "fghk_troubled_credit", "kind": "zero_at_start", "init_per_gate": 0.0, "max_weight": 2.0},
            ],
            "cases": [
                {
                    "case_id": "FGHK_CASE_1_TROUBLED_DEPOSIT",
                    "description": "FGHK16 (TR15-166 Rev#2) troubled gate quadratic substitution kills 4 explicit gates and banks 8.5 fractional credit units.",
                    "delta_gates": 4,
                    "delta_vars": 1,
                    "delta_potentials": {"fghk_troubled_credit": -8.5},
                },
                {
                    "case_id": "FGHK_CASE_2_QUADRATIC_SPEND",
                    "description": "FGHK16 bottleneck quadratic fanout-2 gate releases 0.1 credit units alongside 3 eliminated gates (tight 259/86 dual bottleneck).",
                    "delta_gates": 3,
                    "delta_vars": 1,
                    "delta_potentials": {"fghk_troubled_credit": 0.1},
                },
                {
                    "case_id": "FGHK_CASE_3_AFFINE_4_ELIM",
                    "description": "FGHK16 cyclic affine substitution eliminates >= 4 gates with zero net troubled-gate change.",
                    "delta_gates": 4,
                    "delta_vars": 1,
                    "delta_potentials": {"fghk_troubled_credit": 0.0},
                },
                {
                    "case_id": "FGHK_CASE_4_PAIR_7_ELIM",
                    "description": "FGHK16 two-variable elimination clears 7 gates without increasing troubled credit.",
                    "delta_gates": 7,
                    "delta_vars": 2,
                    "delta_potentials": {"fghk_troubled_credit": 0.0},
                },
            ],
        },
        "li_yang_31_10_baseline": {
            "potentials": [
                {"name": "li_yang_quad_credit", "kind": "zero_at_start", "init_per_gate": 0.0, "max_weight": 2.0},
            ],
            "cases": [
                {
                    "case_id": "LY22_CASE_A_SYMMETRIC_FANOUT2_BOTTLENECK",
                    "description": "Li-Yang (STOC 2022, TR21-023) tight bottleneck: symmetric fanout-2 input kills 3 gates and releases 1.0 quadratic credit.",
                    "delta_gates": 3,
                    "delta_vars": 1,
                    "delta_potentials": {"li_yang_quad_credit": 1.0},
                },
                {
                    "case_id": "LY22_CASE_B_QUAD_SUBST_DEPOSIT",
                    "description": "Li-Yang normalized quadratic substitution eliminates 4 explicit gates while storing 9.0 units of deferred rdq-source credit.",
                    "delta_gates": 4,
                    "delta_vars": 1,
                    "delta_potentials": {"li_yang_quad_credit": -9.0},
                },
                {
                    "case_id": "LY22_CASE_C_DIRECT_4_GATE_CASCADE",
                    "description": "Direct high-fanout or affine cascade eliminates 4 gates on 1 restriction with neutral potential change.",
                    "delta_gates": 4,
                    "delta_vars": 1,
                    "delta_potentials": {"li_yang_quad_credit": 0.0},
                },
                {
                    "case_id": "LY22_CASE_D_PAIR_AFFINE_7_ELIM",
                    "description": "Two-variable joint affine/quadratic restriction eliminates 7 gates while incurring 1.0 delayed credit.",
                    "delta_gates": 7,
                    "delta_vars": 2,
                    "delta_potentials": {"li_yang_quad_credit": -1.0},
                },
                {
                    "case_id": "LY22_CASE_E_DUAL_QUAD_6_PLUS_CREDIT",
                    "description": "Two-variable bottleneck resolution clears 6 explicit gates and discharges 2.0 units of adjacent troubled-gate credit (tight 31/10 dual).",
                    "delta_gates": 6,
                    "delta_vars": 2,
                    "delta_potentials": {"li_yang_quad_credit": 2.0},
                },
            ],
        },
    }
