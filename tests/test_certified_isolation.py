"""
tests/test_certified_isolation.py — Phase 1 certified isolation kernel tests (Round 15).

Covers the Round 14 referee remedies:
  * R14-1: certified point-sign evaluations of Hardy Z at exact dyadic heights on the
    Lehmer stretch [7005.05, 7005.11];
  * Phase 1 authorization: argument-principle counts (winding numbers) on rectangles,
    narrow interval subdivision, certified zero loci and a certified gap bound.

The Lehmer half-box winds are the computationally heaviest certificates in the
project (narrow-scope Phase 1); they run once in setUpClass and are shared.
"""
from __future__ import annotations

import unittest
import pytest

from flint import fmpq

from reinmann.verify.certified_isolation import CertifiedIsolator, IsolationError

pytestmark = pytest.mark.slow

SIGMA_LO = fmpq(2, 5)   # 0.4
SIGMA_HI = fmpq(3, 5)   # 0.6

LEHMER_LEFT_LO = fmpq(1401007, 200)   # 7005.035
LEHMER_MID = fmpq(175127, 25)         # 7005.080
LEHMER_RIGHT_HI = fmpq(1401023, 200)  # 7005.115


class TestCertifiedPointSigns(unittest.TestCase):
    """R14-1 remedy: certified point-sign evaluations at exact rational heights."""

    def setUp(self):
        self.iso = CertifiedIsolator()

    def test_lehmer_stretch_sign_palette(self):
        expected = {
            fmpq(140101, 20): -1,      # 7005.050
            fmpq(1401013, 200): 1,     # 7005.065
            fmpq(175127, 25): 1,       # 7005.080
            fmpq(1401018, 200): 1,     # 7005.090
            fmpq(70051, 10): 1,        # 7005.100
            fmpq(1401022, 200): -1,    # 7005.110
        }
        for t_q, sign in expected.items():
            with self.subTest(t=f"{t_q.p}/{t_q.q}"):
                z = self.iso.z_point(t_q)
                self.assertEqual(z.certified_sign, sign)
                self.assertNotEqual(z.radius_display, "")

    def test_two_certified_sign_changes_in_lehmer_stretch(self):
        pairs = [
            (fmpq(140101, 20), fmpq(1401013, 200)),
            (fmpq(70051, 10), fmpq(1401022, 200)),
        ]
        for lo, hi in pairs:
            with self.subTest(interval=[f"{lo.p}/{lo.q}", f"{hi.p}/{hi.q}"]):
                self.assertNotEqual(self.iso.z_point(lo).certified_sign, self.iso.z_point(hi).certified_sign)


class TestWindingSmallHeights(unittest.TestCase):
    """Argument-principle counts at t ~ 14 (fast controls)."""

    def setUp(self):
        self.iso = CertifiedIsolator()

    def test_single_zero_box(self):
        r = self.iso.winding_number(SIGMA_LO, SIGMA_HI, fmpq(14134, 1000), fmpq(14135, 1000))
        self.assertEqual(r["winding_number"], 1)
        self.assertLess(r["enclosure_width_rad"], 3.14159265)

    def test_zero_free_control_box(self):
        r = self.iso.winding_number(SIGMA_LO, SIGMA_HI, fmpq(1412, 100), fmpq(1413, 100))
        self.assertEqual(r["winding_number"], 0)

    def test_bisection_localizes_first_zero(self):
        r = self.iso.bisect_line_zero(fmpq(14134, 1000), fmpq(14135, 1000), target_width=fmpq(1, 10**7))
        lo = float(fmpq(*map(int, r["zero_locus_exact"][0].split("/"))))
        self.assertLess(abs(lo - 14.134725), 1e-3)
        self.assertEqual(r["Z_sign_left"], -r["Z_sign_right"])


class TestLehmerWindingCounts(unittest.TestCase):
    """Phase 1 headline: exact certified counts on the Lehmer pair (heavy, shared)."""

    @classmethod
    def setUpClass(cls):
        cls.iso = CertifiedIsolator()
        cls.left = cls.iso.winding_number(SIGMA_LO, SIGMA_HI, LEHMER_LEFT_LO, LEHMER_MID)
        cls.right = cls.iso.winding_number(SIGMA_LO, SIGMA_HI, LEHMER_MID, LEHMER_RIGHT_HI)
        cls.control = cls.iso.winding_number(SIGMA_LO, SIGMA_HI, LEHMER_LEFT_LO, fmpq(140101, 20))

    def test_left_half_exactly_one_zero(self):
        self.assertEqual(self.left["winding_number"], 1)

    def test_right_half_exactly_one_zero(self):
        self.assertEqual(self.right["winding_number"], 1)

    def test_zero_free_control_before_lehmer_pair(self):
        self.assertEqual(self.control["winding_number"], 0)

    def test_certificates_are_hashed(self):
        for r in (self.left, self.right, self.control):
            self.assertEqual(len(r["artifact_hash"]), 64)


class TestCertifiedGapAndSimplicity(unittest.TestCase):
    """Certified zero loci, gap bound, and multiplicity-1 (simplicity) consequence."""

    @classmethod
    def setUpClass(cls):
        cls.iso = CertifiedIsolator()
        # sign brackets are forced-correct because each half-box count is exactly 1
        cls.z1 = cls.iso.bisect_line_zero(fmpq(140101, 20), fmpq(1401013, 200), target_width=fmpq(1, 10**9))
        cls.z2 = cls.iso.bisect_line_zero(fmpq(70051, 10), fmpq(1401022, 200), target_width=fmpq(1, 10**9))

    def test_zero_loci_widths(self):
        self.assertLess(self.z1["locus_width"], 1.1e-9)
        self.assertLess(self.z2["locus_width"], 1.1e-9)

    def test_zero_loci_match_known_lehmer_pair(self):
        t1_lo = float(fmpq(*map(int, self.z1["zero_locus_exact"][0].split("/"))))
        t2_lo = float(fmpq(*map(int, self.z2["zero_locus_exact"][0].split("/"))))
        self.assertLess(abs(t1_lo - 7005.062866), 1e-5)
        self.assertLess(abs(t2_lo - 7005.100564), 1e-5)

    def test_certified_gap_exceeds_0376(self):
        t1_hi = float(fmpq(*map(int, self.z1["zero_locus_exact"][1].split("/"))))
        t2_lo = float(fmpq(*map(int, self.z2["zero_locus_exact"][0].split("/"))))
        gap_lower = t2_lo - t1_hi
        self.assertGreater(gap_lower, 0.0376)
        self.assertLess(gap_lower, 0.0378)


class TestInflationCharacterization(unittest.TestCase):
    """R14-1: characterize the ball-evaluation amplification 0.494e3 at t~7005."""

    def test_inflation_growth_with_height(self):
        iso = CertifiedIsolator()
        rows = iso.measure_ball_inflation([fmpq(14135, 1000), fmpq(2001, 2), fmpq(1401013, 200)])
        ratios = [row["inflation_ratio"] for row in rows]
        self.assertLess(ratios[0], ratios[1])
        self.assertLess(ratios[1], ratios[2])
        self.assertGreater(ratios[2], 400.0)
        self.assertLess(ratios[2], 600.0)

    def test_environment_record(self):
        iso = CertifiedIsolator()
        env = iso.environment_record()
        self.assertIn("packages", env)
        self.assertIn("python-flint", env["packages"])


if __name__ == "__main__":
    unittest.main()
