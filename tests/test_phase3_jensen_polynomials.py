"""
tests/test_phase3_jensen_polynomials.py â€” Unit Tests for GORZ Jensen Polynomial Hyperbolicity

Tests:
1. Degree d=2 Turan determinant condition: Delta = 4*(gamma_{n+1}^2 - gamma_n * gamma_{n+2}).
2. Degree d=3 cubic discriminant computation.
3. Hermite polynomial limit root hyperbolicity for degrees d=1, 2, 3, 4.
4. Cryptographic certificate generation and integrity audit for M3_01.
5. Epistemic safeguard: is_sufficient_for_rh is False, uniform-n fallacy blocked.
"""
import unittest

from src.reinmann.experiments.jensen_polynomials import JensenPolynomialEngine
from src.reinmann.verify.certificate import verify_certificate_integrity


class TestJensenPolynomialEngine(unittest.TestCase):
    def setUp(self):
        self.engine = JensenPolynomialEngine()

    def test_degree2_discriminant_turan_inequality(self):
        """Tests that the degree 2 discriminant simplifies to 4 * Turan determinant."""
        disc, turan = self.engine.compute_degree2_jensen_discriminant()
        # disc should be 4 * (gamma_n1**2 - gamma_n * gamma_n2)
        disc_str = str(disc)
        self.assertIn("gamma_n1**2", disc_str)
        self.assertIn("gamma_n*gamma_n2", disc_str)

    def test_degree3_discriminant(self):
        """Tests that the degree 3 cubic discriminant evaluates symbolically."""
        disc = self.engine.compute_degree3_jensen_discriminant()
        self.assertIsNotNone(disc)
        self.assertIn("gamma_n", str(disc))

    def test_hermite_limit_all_real_roots(self):
        """Tests that the limit Hermite polynomials H_d(X) have all distinct real roots for d=1..4."""
        for d in [1, 2, 3, 4]:
            res = self.engine.verify_hermite_limit_roots(d)
            self.assertEqual(res["degree"], d)
            self.assertEqual(res["real_root_count"], d)
            self.assertTrue(res["is_strictly_hyperbolic"])

    def test_certificate_generation_and_integrity(self):
        """Tests cryptographic certificate generation and epistemic guard for M3_01."""
        cert = self.engine.generate_jensen_hyperbolicity_certificate()
        # GLM audit O9: dogru unpack — (bool, str) demeti truthy oldugu icin
        # eski assertTrue(...) asla basarisiz olamiyordu (vacuous test).
        is_valid, reason = verify_certificate_integrity(cert)
        self.assertTrue(is_valid, f"Sertifika gecersiz: {reason}")
        self.assertEqual(cert.verification_scope, "SYMBOLIC_IDENTITY")
        self.assertEqual(cert.payload["convention_id"], "GORZ_JENSEN_HYPERBOLIC")
        self.assertFalse(cert.payload["is_sufficient_for_rh"])
        self.assertIn("Blocked UNIFORM_N_DEGREE_EQUIVALENCE_TO_RH", cert.payload["pitfall_defense"])


if __name__ == "__main__":
    unittest.main()
