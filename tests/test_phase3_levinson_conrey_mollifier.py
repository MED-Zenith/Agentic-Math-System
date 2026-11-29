"""
tests/test_phase3_levinson_conrey_mollifier.py — Unit Tests for Levinson-Conrey Mollifier Proportion Barrier (M2_01)

Tests:
1. Unconditional theta barrier verification (theta <= 1/2 strictly enforced).
2. Pitfall defense against PITFALL:UNCONDITIONAL_THETA_EXCEEDS_HALF when theta > 1/2 is proposed unconditionally.
3. Asymptotic mean square formulas and historical milestone proportion values.
4. Cryptographic VerificationCertificate generation, SHA-256 integrity, and firewall invariants.
"""
import unittest

from src.reinmann.experiments.levinson_conrey_mollifier import LevinsonConreyMollifierEngine
from src.reinmann.verify.certificate import verify_certificate_integrity


class TestLevinsonConreyMollifierEngine(unittest.TestCase):
    def setUp(self):
        self.engine = LevinsonConreyMollifierEngine()

    def test_unconditional_theta_barrier(self):
        """Tests that theta <= 0.5 is valid unconditionally."""
        res = self.engine.verify_theta_barrier(0.5)
        self.assertTrue(res.unconditional_theta_valid)
        self.assertEqual(res.theta_unconditional_limit, 0.5)
        self.assertEqual(res.bui_conrey_young_proportion, 0.4128)
        self.assertFalse(res.is_sufficient_for_rh)

    def test_theta_exceeds_half_pitfall_rejected(self):
        """Tests that claiming theta = 0.55 unconditionally triggers pitfall defense."""
        res = self.engine.verify_theta_barrier(0.55)
        self.assertFalse(res.unconditional_theta_valid)
        self.assertIn("PITFALL:UNCONDITIONAL_THETA_EXCEEDS_HALF", res.pitfall_defense)

    def test_mean_square_asymptotics(self):
        """Tests asymptotic factors and historical milestones."""
        res = self.engine.evaluate_mollified_mean_square_asymptotics()
        self.assertEqual(res["mollifier_length"], "y = T^theta")
        self.assertIn("theta in (0, 1/2)", res["unconditional_domain"])
        milestones = res["historical_milestones"]
        self.assertEqual(milestones["Bui_Conrey_Young_2011"], 0.4128)
        self.assertEqual(milestones["Conrey_1989"], 0.4088)
        self.assertEqual(milestones["Levinson_1974"], 0.3424)

    def test_certificate_generation_and_integrity(self):
        """Tests cryptographic certificate generation and audit for M2_01."""
        cert = self.engine.generate_mollifier_certificate()
        is_valid, reason = verify_certificate_integrity(cert)
        self.assertTrue(is_valid, f"Certificate validation failed: {reason}")
        self.assertEqual(cert.verification_scope, "SYMBOLIC_IDENTITY")
        self.assertEqual(cert.payload["convention_id"], "LEVINSON_CONREY_MOLLIFIER")
        self.assertEqual(cert.payload["residual"], 0)
        self.assertFalse(cert.payload["is_sufficient_for_rh"])
        self.assertEqual(cert.payload["proportion_bound"], "0.4128")
        self.assertEqual(cert.payload["theta_unconditional_limit"], "1/2")


if __name__ == "__main__":
    unittest.main()
