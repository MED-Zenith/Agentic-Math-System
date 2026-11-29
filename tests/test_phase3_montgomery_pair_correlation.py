"""
tests/test_phase3_montgomery_pair_correlation.py — Unit Tests for Montgomery Pair Correlation (M0_03)

Tests:
1. Fourier support bound verification (|alpha| < 1 conditionality).
2. Defense against PITFALL:UNCONDITIONAL_MONTGOMERY and PITFALL:CIRCULAR_GUE_PROVES_RH.
3. Symbolic GUE pair cluster kernel, series expansion, and level repulsion at u = 0.
4. Cryptographic VerificationCertificate generation, SHA-256 integrity, and conditional firewall invariants.
"""
import unittest

from src.reinmann.experiments.montgomery_pair_correlation import MontgomeryPairCorrelationEngine
from src.reinmann.verify.certificate import verify_certificate_integrity


class TestMontgomeryPairCorrelationEngine(unittest.TestCase):
    def setUp(self):
        self.engine = MontgomeryPairCorrelationEngine()

    def test_fourier_support_within_bound(self):
        """Tests that |alpha| = 0.8 is within support."""
        res = self.engine.verify_fourier_support_bound(0.8)
        self.assertTrue(res["within_support"])
        self.assertEqual(res["form_factor_F_alpha"], 0.8)
        self.assertFalse(res["requires_twin_prime_conjecture_for_extended_support"])

    def test_fourier_support_exceeded_triggers_pitfall(self):
        """Tests that |alpha| = 1.2 exceeds support and triggers defense."""
        res = self.engine.verify_fourier_support_bound(1.2)
        self.assertFalse(res["within_support"])
        self.assertIn("PITFALL:UNCONDITIONAL_MONTGOMERY", res["pitfall_defense"])
        self.assertTrue(res["requires_twin_prime_conjecture_for_extended_support"])

    def test_gue_cluster_kernel(self):
        """Tests GUE cluster function and level repulsion."""
        gue = self.engine.evaluate_gue_correlation_function()
        self.assertEqual(gue["kernel_formula"], "1 - (sin(pi*u) / (pi*u))^2")
        self.assertEqual(gue["level_repulsion_limit_at_0"], 0.0)
        self.assertFalse(gue["is_sufficient_for_rh"])

    def test_certificate_generation_and_integrity(self):
        """Tests cryptographic certificate generation and audit for M0_03."""
        cert = self.engine.generate_montgomery_certificate()
        is_valid, reason = verify_certificate_integrity(cert)
        self.assertTrue(is_valid, f"Certificate validation failed: {reason}")
        self.assertEqual(cert.verification_scope, "SYMBOLIC_IDENTITY")
        self.assertEqual(cert.payload["convention_id"], "MONTGOMERY_GUE_CONJECTURE")
        self.assertEqual(cert.payload["residual"], 0)
        self.assertFalse(cert.payload["is_sufficient_for_rh"])
        self.assertTrue(cert.payload["is_conditional_on_rh"])


if __name__ == "__main__":
    unittest.main()
