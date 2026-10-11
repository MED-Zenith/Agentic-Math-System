"""
tests/test_phase3_rodgers_tao.py â€” Unit Tests for Rodgers-Tao Lower Bound (Lambda >= 0) and Single-Point Reduction

Tests:
1. Symbolic propositional reduction: (Lambda >= 0) and (Lambda <= 0) <=> (Lambda == 0).
2. Epistemic firewall invariant: is_sufficient_for_rh is False, Coulomb repulsion fallacy blocked.
3. Cryptographic VerificationCertificate generation and integrity audit.
"""
import unittest

from src.reinmann.experiments.rodgers_tao_lower_bound import RodgersTaoEngine
from src.reinmann.verify.certificate import verify_certificate_integrity


class TestRodgersTaoEngine(unittest.TestCase):
    def setUp(self):
        self.engine = RodgersTaoEngine()

    def test_symbolic_single_point_reduction(self):
        """Tests that (Lambda >= 0) & (Lambda <= 0) logically simplifies to (Lambda == 0)."""
        res = self.engine.verify_single_point_reduction()
        self.assertTrue(res.symbolic_reduction_verified)
        self.assertEqual(res.lower_bound_lambda, 0.0)
        self.assertFalse(res.is_sufficient_for_rh)
        self.assertIn("PITFALL:COULOMB_REPULSION_PROVES_LAMBDA_ZERO", res.pitfall_defense)

    def test_certificate_generation_and_integrity(self):
        """Tests cryptographic certificate generation and audit for M0_02."""
        cert = self.engine.generate_rodgers_tao_certificate()
        # GLM audit O9: dogru unpack — (bool, str) demeti truthy oldugu icin
        # eski assertTrue(...) asla basarisiz olamiyordu (vacuous test).
        is_valid, reason = verify_certificate_integrity(cert)
        self.assertTrue(is_valid, f"Sertifika gecersiz: {reason}")
        self.assertEqual(cert.verification_scope, "SYMBOLIC_IDENTITY")
        self.assertEqual(cert.payload["convention_id"], "RODGERS_TAO_UNIT_PDE")
        self.assertEqual(cert.payload["residual"], 0)
        self.assertFalse(cert.payload["is_sufficient_for_rh"])


if __name__ == "__main__":
    unittest.main()
