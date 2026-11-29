"""
tests/test_p_vs_np_workbench_and_env.py — Verification Tests for P vs NP Frontier Workbench,
Lean 4 Kernel Proof File, Environment Doctor, and CLI Integration.
"""
from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from reinmann.cli import main as cli_main
from reinmann.experiments.p_vs_np_workbench import (
    analyze_gf_polynomial_rank,
    benchmark_sat_drat_pysat,
    compute_approximate_degree_lp,
    synthesize_min_circuit_z3,
    verify_lean_file_kernel,
)


class TestPvsNPWorkbenchAndEnv(unittest.TestCase):
    def test_01_z3_exact_circuit_synthesis_parity3_and_maj3(self) -> None:
        p3 = synthesize_min_circuit_z3("PARITY", n_vars=3, basis="B2", max_gates=4)
        self.assertEqual(p3.min_gates, 2)
        self.assertTrue(p3.exact_minimum_proved)
        self.assertTrue(p3.truth_table_verified)
        self.assertEqual(p3.mismatches, 0)
        self.assertFalse(p3.is_sufficient_for_p_neq_np)

        m3 = synthesize_min_circuit_z3("MAJ", n_vars=3, basis="B2", max_gates=5)
        self.assertIsNotNone(m3.min_gates)
        self.assertTrue(m3.exact_minimum_proved)
        self.assertTrue(m3.truth_table_verified)
        self.assertEqual(m3.mismatches, 0)
        self.assertFalse(m3.is_sufficient_for_p_neq_np)

    def test_02_scipy_approximate_degree_lp(self) -> None:
        lp_parity = compute_approximate_degree_lp("PARITY", n_vars=3, epsilon=1.0 / 3.0)
        self.assertTrue(lp_parity.all_converged)
        self.assertEqual(lp_parity.approx_degree, 3)
        self.assertGreaterEqual(lp_parity.min_error_by_degree[2], 0.999)
        self.assertLessEqual(lp_parity.min_error_by_degree[3], 1e-8)
        for deg, resid in lp_parity.primal_residual_by_degree.items():
            self.assertLess(resid, 1e-8, f"Residual too large at deg={deg}: {resid}")

        lp_or = compute_approximate_degree_lp("OR", n_vars=3, epsilon=1.0 / 3.0)
        self.assertTrue(lp_or.all_converged)
        self.assertEqual(lp_or.approx_degree, 2)
        self.assertAlmostEqual(lp_or.min_error_by_degree[1], 2.0 / 3.0, places=6)
        self.assertAlmostEqual(lp_or.min_error_by_degree[2], 0.25, places=6)
        for deg, resid in lp_or.primal_residual_by_degree.items():
            self.assertLess(resid, 1e-8, f"Residual too large at deg={deg}: {resid}")

    def test_03_galois_finite_field_rank(self) -> None:
        gf2 = analyze_gf_polynomial_rank("DISJ_3", n_vars=3, prime=2, include_permanent_hessian_dim=3)
        self.assertEqual(gf2.rank_q, 8)
        self.assertEqual(gf2.rank_gf_p, 8)
        self.assertEqual(gf2.rank_drop_mod_p, 0)
        self.assertEqual(gf2.hessian_rank_q, 8)
        self.assertIsNotNone(gf2.hessian_rank_gf_p)
        self.assertFalse(gf2.is_sufficient_for_p_neq_np)

        gf3 = analyze_gf_polynomial_rank("DISJ_3", n_vars=3, prime=3, include_permanent_hessian_dim=3)
        self.assertEqual(gf3.rank_q, 8)
        self.assertEqual(gf3.rank_gf_p, 8)
        self.assertEqual(gf3.hessian_rank_q, 8)
        self.assertEqual(gf3.hessian_rank_gf_p, 8)
        self.assertFalse(gf3.is_sufficient_for_p_neq_np)

    def test_04_pysat_cadical_drat_php_and_sat(self) -> None:
        for spec in ("PHP_3_4", "PHP_4_5"):
            with self.subTest(spec=spec):
                cert = benchmark_sat_drat_pysat(spec)
                self.assertFalse(cert.is_satisfiable)
                self.assertGreater(cert.drat_proof_lines, 0)
                self.assertEqual(cert.epistemic_scope, "EMPIRICAL_PROOF_TRACE")
                self.assertFalse(cert.is_sufficient_for_p_neq_np)

        sat_cert = benchmark_sat_drat_pysat("3SAT_SAT_WITNESS")
        self.assertTrue(sat_cert.is_satisfiable)
        self.assertEqual(sat_cert.unsatisfied_clauses, 0)
        self.assertFalse(sat_cert.is_sufficient_for_p_neq_np)

    def test_05_lean4_pvsnp_file_kernel_verified(self) -> None:
        lean_path = Path(__file__).resolve().parents[1] / "proofs" / "lean" / "PvsNP.lean"
        self.assertTrue(lean_path.exists())
        cert = verify_lean_file_kernel(lean_path)
        self.assertTrue(cert.static_audit_passed, cert.output)
        self.assertTrue(cert.kernel_verified, cert.output)
        self.assertEqual(cert.exit_code, 0)
        self.assertFalse(cert.contains_sorry)
        self.assertEqual(cert.unwhitelisted_axioms, [])

    def test_06_env_doctor_and_cli_pvsnp_env(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["pvsnp-env", "--json", "--skip-network"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(data["ok"])
        self.assertEqual(data["status"], "READY")
        self.assertTrue(data["lean4"]["kernel_verified"])
        self.assertEqual(data["barrier_gate"]["nc_passed"], 8)
        self.assertFalse(data["barrier_gate"]["is_sufficient_for_p_neq_np"])


if __name__ == "__main__":
    unittest.main()
