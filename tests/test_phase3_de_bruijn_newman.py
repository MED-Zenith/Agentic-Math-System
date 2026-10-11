"""
tests/test_phase3_de_bruijn_newman.py â€” Test Suite for Phase 3 Root Enclosure & Epistemic Safeguards

Tests:
1. Origin certified sign evaluation: H_0(0) > 0.
2. First Riemann Xi zero bracket and bisection refinement near gamma_1 ~ 14.1347.
3. Epistemic firewall invariant: is_certified_global_rh_bound is strictly False.
4. Certificate generation and cryptographic audit for local interval scans.
5. Literature bounds integrity (Rodgers-Tao Lambda >= 0, Polymath15 Lambda <= 0.22).
6. Lean 4 specification export.
"""
import tempfile
import unittest
from pathlib import Path

from src.reinmann.experiments.de_bruijn_newman_phase3 import (
    DeBruijnNewmanPhase3Engine,
    POLYMATH15_UPPER_BOUND,
    RIEMANN_FIRST_ZERO_GAMMA,
    RODGERS_TAO_LOWER_BOUND,
)
from src.reinmann.verify.certificate import verify_certificate_integrity


class TestPhase3DeBruijnNewmanEngine(unittest.TestCase):
    def setUp(self):
        # Use fast quadrature settings for unit testing
        self.engine = DeBruijnNewmanPhase3Engine(
            prec_bits=128,
            u_cut=2.5,
            quadrature_steps=80,
        )

    def test_origin_sign_certified_positive(self):
        """Tests that H_0(0) > 0 is certified positive with sign +1."""
        sign, eval_res = self.engine.evaluate_sign(t_val=0.0, z_val=0.0)
        self.assertEqual(sign, +1)
        self.assertTrue(eval_res.is_positive)
        self.assertGreater(eval_res.midpoint, 0.05)

    def test_first_riemann_zero_bracket_and_refinement(self):
        """
        Tests bracketing and refining the first non-trivial zero of Xi(z/2) = H_0(z)
        near z_1 = 2 * gamma_1 ~ 28.26945.
        """
        # H_0(28.0) > 0 and H_0(28.5) < 0 straddle z_1 ~ 28.26945
        sign_28, _ = self.engine.evaluate_sign(t_val=0.0, z_val=28.0)
        sign_285, _ = self.engine.evaluate_sign(t_val=0.0, z_val=28.5)

        self.assertEqual(sign_28, +1, "H_0(28.0) must be positive")
        self.assertEqual(sign_285, -1, "H_0(28.5) must be negative")

        # Refine root
        root_enclosure = self.engine.refine_root_bisection(
            t_val=0.0,
            z_low=28.0,
            z_high=28.5,
            sign_low=sign_28,
            sign_high=sign_285,
            target_tol=1e-3,
            max_iter=15,
        )

        expected_z = 2.0 * RIEMANN_FIRST_ZERO_GAMMA
        self.assertAlmostEqual(root_enclosure.z_mid, expected_z, delta=0.05)
        self.assertLessEqual(root_enclosure.radius, 1e-2)

    def test_interval_scan_and_epistemic_firewall_guard(self):
        """
        Tests that interval scanning strictly sets is_certified_global_rh_bound = False
        in compliance with Astra R22 Â§5 mandate.
        """
        report = self.engine.scan_interval_zeros(
            t_val=0.0,
            z_start=27.5,
            z_end=29.5,
            step_size=0.5,
            target_tol=1e-3,
        )

        self.assertGreaterEqual(len(report.roots_found), 1)
        self.assertFalse(report.is_certified_global_rh_bound, "Finite scan must NEVER claim global RH bound!")
        self.assertIn("EPISTEMIC SAFETY INVARIANT", report.epistemic_warning)

        # Generate cryptographic certificate
        cert = self.engine.generate_root_enclosure_certificate(report)
        # GLM audit O9: dogru unpack — (bool, str) demeti truthy oldugu icin
        # eski assertTrue(...) asla basarisiz olamiyordu (vacuous test).
        is_valid, reason = verify_certificate_integrity(cert)
        self.assertTrue(is_valid, f"Sertifika gecersiz: {reason}")
        self.assertFalse(cert.payload["is_certified_global_rh_bound"])
        self.assertEqual(cert.verification_scope, "INTERVAL_CERTIFIED")
        self.assertEqual(cert.payload["epistemic_scope"], "LOCAL_INTERVAL_SCAN")

    def test_literature_bounds_constants(self):
        """Verifies historical bounds: Rodgers-Tao Lambda >= 0 and Polymath15 Lambda <= 0.22."""
        self.assertEqual(RODGERS_TAO_LOWER_BOUND, 0.0)
        self.assertEqual(POLYMATH15_UPPER_BOUND, 0.22)
        self.assertLess(RODGERS_TAO_LOWER_BOUND, POLYMATH15_UPPER_BOUND)

    def test_lean4_specification_export(self):
        """Verifies that the Lean 4 specification exports successfully."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_file = Path(tmp_dir) / "DeBruijnNewman.lean"
            code = self.engine.export_lean4_specification(out_file)
            self.assertTrue(out_file.exists())
            self.assertIn("debruijn_newman_heat_pde", code)
            self.assertIn("rodgers_tao_lower_bound", code)
    def test_scan_first_three_riemann_zeros(self):
        """Tests simultaneous certified isolation of the first three Riemann zeros and gap computation."""
        report = self.engine.scan_first_three_zeros(t_val=0.0, target_tol=1e-3)
        self.assertEqual(len(report.roots), 3)

        z1 = report.roots[0].z_mid
        z2 = report.roots[1].z_mid
        z3 = report.roots[2].z_mid

        # Verify coordinates match 2 * gamma_n
        self.assertAlmostEqual(z1, 28.269, delta=0.1)
        self.assertAlmostEqual(z2, 42.044, delta=0.1)
        self.assertAlmostEqual(z3, 50.022, delta=0.2)

        # Verify gaps
        self.assertGreater(report.gap_12, 13.0)
        self.assertGreater(report.gap_23, 7.0)
        self.assertFalse(report.is_certified_global_rh_bound)


if __name__ == "__main__":
    unittest.main()
