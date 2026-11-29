"""
research/p_vs_np/experiments/run_frontier_baseline.py — 5-Track P vs NP Baseline Runner

Executes all 5 deterministic P vs NP frontier tracks plus Three Great Barriers & NC-17..NC-22
checks, and writes a cryptographically hashed baseline artifact to:
  research/p_vs_np/artifacts/frontier_baseline.json
"""
from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from reinmann.experiments.p_vs_np_barriers import PvsNPNegativeControlsSuite
from reinmann.experiments.p_vs_np_workbench import (
    analyze_gf_polynomial_rank,
    benchmark_sat_drat_pysat,
    compute_approximate_degree_lp,
    synthesize_min_circuit_z3,
    verify_lean_file_kernel,
)
from reinmann.gate.complexity_barrier_gate import ComplexityBarrierGate
from reinmann.verify.certificate import verify_certificate_integrity


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    artifacts_dir = ROOT / "research" / "p_vs_np" / "artifacts"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    out_path = artifacts_dir / "frontier_baseline.json"
    lean_file = ROOT / "proofs" / "lean" / "PvsNP.lean"

    # Track 1: Z3 Exact Minimum Circuit Synthesis (MCSP)
    t1_parity = synthesize_min_circuit_z3("PARITY", n_vars=3, basis="B2", max_gates=4)
    t1_maj = synthesize_min_circuit_z3("MAJ", n_vars=3, basis="B2", max_gates=5)

    # Track 2: SciPy HiGHS Approximate Degree LP
    t2_or = compute_approximate_degree_lp("OR", n_vars=3, epsilon=1.0 / 3.0)
    t2_parity = compute_approximate_degree_lp("PARITY", n_vars=3, epsilon=1.0 / 3.0)

    # Track 3: Galois GF(2) & GF(3) Rank + Permanent Hessian
    t3_gf2 = analyze_gf_polynomial_rank("DISJ_3", n_vars=3, prime=2, include_permanent_hessian_dim=3)
    t3_gf3 = analyze_gf_polynomial_rank("DISJ_3", n_vars=3, prime=3, include_permanent_hessian_dim=3)

    # Track 4: PySAT CaDiCaL 1.9.5 DRAT Proof Complexity Trace
    t4_php45 = benchmark_sat_drat_pysat("PHP_4_5")

    # Track 5: Lean 4.34.1 Kernel Check on proofs/lean/PvsNP.lean
    t5_lean = verify_lean_file_kernel(lean_file)

    # Barriers & Negative Controls
    barrier_cert = ComplexityBarrierGate.generate_barrier_gate_certificate(n_vars=4)
    barrier_ok, barrier_msg = verify_certificate_integrity(barrier_cert)
    nc_report = PvsNPNegativeControlsSuite().run_all_negative_controls()

    all_ok = bool(
        t1_parity.truth_table_verified
        and t1_parity.exact_minimum_proved
        and t1_maj.truth_table_verified
        and t1_maj.exact_minimum_proved
        and t2_or.all_converged
        and t2_parity.all_converged
        and t3_gf3.rank_gf_p == 8
        and (not t4_php45.is_satisfiable)
        and t4_php45.drat_proof_lines > 0
        and t5_lean.kernel_verified
        and barrier_ok
        and nc_report["all_defenses_intact"]
    )

    body = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "all_checks_passed": all_ok,
        "is_sufficient_for_p_neq_np": False,
        "track_1_z3_mcsp": {
            "PARITY_3": asdict(t1_parity),
            "MAJ_3": asdict(t1_maj),
        },
        "track_2_approx_degree_lp": {
            "OR_3": asdict(t2_or),
            "PARITY_3": asdict(t2_parity),
        },
        "track_3_galois_gf_rank": {
            "DISJ_3_GF2": asdict(t3_gf2),
            "DISJ_3_GF3": asdict(t3_gf3),
        },
        "track_4_pysat_drat": asdict(t4_php45),
        "track_5_lean4_kernel": asdict(t5_lean),
        "barrier_gate": {
            "certificate_id": barrier_cert.certificate_id,
            "certificate_hash": barrier_cert.certificate_hash,
            "integrity_ok": barrier_ok,
            "integrity_msg": barrier_msg,
            "is_sufficient_for_p_neq_np": False,
        },
        "negative_controls": nc_report,
    }
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    body["baseline_sha256"] = hashlib.sha256(canonical).hexdigest()

    out_path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Frontier baseline written: {out_path}")
    print(
        f"Summary: ok={all_ok} | PARITY_3_B2_min={t1_parity.min_gates} | MAJ_3_B2_min={t1_maj.min_gates} | "
        f"deg~_1/3(OR_3)={t2_or.approx_degree} | GF2_hess_rk={t3_gf2.hessian_rank_gf_p} | "
        f"GF3_hess_rk={t3_gf3.hessian_rank_gf_p} | PHP_4_5_DRAT={t4_php45.drat_proof_lines} | "
        f"Lean4={t5_lean.kernel_verified} | NC={nc_report['passed_rejections']}/{nc_report['total_negative_controls']}"
    )
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
