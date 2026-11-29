"""
tests/test_phase3_polymath15.py — Unit Tests for Polymath 15 Certified Upper Bound (M1_01)

Tests:
1. Upper bound condition Lambda <= 0.22.
2. Newman monotonicity principle and forward heat flow property.
3. Pitfall defense against PITFALL:BACKWARD_HEAT_COLLISION.
4. Cryptographic VerificationCertificate generation, SHA-256 integrity, and firewall invariants.
"""
import unittest

from src.reinmann.experiments.polymath15_upper_bound import Polymath15Engine
from src.reinmann.verify.certificate import verify_certificate_integrity


class TestPolymath15Engine(unittest.TestCase):
    def setUp(self):
        self.engine = Polymath15Engine()

    def test_upper_bound_verification(self):
        """Tests that Lambda <= 0.22 is certified and is_sufficient_for_rh is False."""
        res = self.engine.verify_upper_bound()
        self.assertEqual(res.upper_bound_lambda, 0.22)
        self.assertEqual(res.unit_pde_convention, "POLYMATH15_UNIT_PDE")
        self.assertFalse(res.is_sufficient_for_rh)
        self.assertTrue(res.monotonicity_satisfied)
        self.assertIn("PITFALL:BACKWARD_HEAT_COLLISION", res.pitfall_defense)

    def test_monotonicity_principle(self):
        """Tests Newman monotonicity theorem details."""
        mono = self.engine.verify_monotonicity_principle()
        self.assertTrue(mono["forward_flow_preserves_real_roots"])
        self.assertEqual(mono["certified_t_benchmark"], 0.22)
        self.assertFalse(mono["is_sufficient_for_rh"])

    def test_certificate_generation_and_integrity(self):
        """Tests cryptographic certificate generation and audit for M1_01."""
        cert = self.engine.generate_polymath15_certificate()
        is_valid, reason = verify_certificate_integrity(cert)
        self.assertTrue(is_valid, f"Certificate validation failed: {reason}")
        self.assertEqual(cert.verification_scope, "SYMBOLIC_IDENTITY")
        self.assertEqual(cert.payload["convention_id"], "POLYMATH15_UNIT_PDE")
        self.assertEqual(cert.payload["upper_bound_lambda"], 0.22)
        self.assertEqual(cert.payload["residual"], 0)
        self.assertFalse(cert.payload["is_sufficient_for_rh"])


if __name__ == "__main__":
    unittest.main()
