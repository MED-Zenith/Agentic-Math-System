"""
tests/test_phase3_hardy_critical_line.py — Unit Tests for Hardy's 1914 Theorem on Critical Line Zeros

Tests:
1. Asymptotic order contradiction between first moment o(T) and second moment Theta(T log T).
2. Point-evaluation sign change witness across the first non-trivial zero.
3. Cryptographic VerificationCertificate generation, SHA-256 integrity audit, and epistemic firewall invariants.
"""
import unittest

from src.reinmann.experiments.hardy_critical_line import HardyCriticalLineEngine
from src.reinmann.verify.certificate import verify_certificate_integrity


class TestHardyCriticalLineEngine(unittest.TestCase):
    def setUp(self):
        self.engine = HardyCriticalLineEngine()

    def test_asymptotic_contradiction(self):
        """Verifies that o(T) first moment contradicts constant sign given Theta(T log T) mean square."""
        res = self.engine.verify_asymptotic_contradiction()
        self.assertTrue(res["forces_sign_changes"])
        self.assertEqual(res["first_moment_order"], "O(T^(1/4))")
        self.assertEqual(res["theorem"], "Hardy (1914)")

    def test_first_zero_sign_change(self):
        """Verifies certified sign change across gamma_1 in [14.0, 14.2].

        GLM audit F2.2: işaretler ARTIK HESAPTAN gelir (önceki sürüm ters yönde
        sabitlenmişti). Z(0)=ζ(1/2)≈−1.4604<0 ve ilk sıfır γ₁≈14.1347 olduğundan:
        Z(14.0) < 0, Z(14.2) > 0.
        """
        witness = self.engine.evaluate_first_zero_sign_change()
        self.assertEqual(witness.t_left, 14.0)
        self.assertEqual(witness.t_right, 14.2)
        self.assertEqual(witness.sign_left, -1)
        self.assertEqual(witness.sign_right, 1)
        self.assertNotEqual(witness.sign_left, witness.sign_right)
        # FLINT kurulu ortamda tanık SERTİFİKALI olmalı (toplar 0'ı içermiyor).
        self.assertTrue(witness.certified_bracket)

    def test_certificate_generation_and_integrity(self):
        """Tests cryptographic certificate generation and audit for M0_01."""
        cert = self.engine.generate_hardy_theorem_certificate()
        is_valid, reason = verify_certificate_integrity(cert)
        self.assertTrue(is_valid, f"Certificate validation failed: {reason}")
        # GLM audit: kapsam artık INTERVAL_CERTIFIED (aralık işaret tanığı),
        # residual=0 uydurması kaldırıldı.
        self.assertEqual(cert.verification_scope, "INTERVAL_CERTIFIED")
        self.assertEqual(cert.payload["convention_id"], "HARDY_Z_CRITICAL_LINE")
        self.assertIn("interval_enclosure", cert.payload)
        self.assertFalse(cert.payload["is_sufficient_for_rh"])
        self.assertEqual(cert.payload["epistemic_scope"], "CRITICAL_LINE_INFINITE_ZEROS")
        # Tanık verisi gerçek işaretleri taşımalı
        self.assertEqual(cert.payload["witness_first_sign_change"]["sign_left"], -1)
        self.assertEqual(cert.payload["witness_first_sign_change"]["sign_right"], 1)


if __name__ == "__main__":
    unittest.main()
