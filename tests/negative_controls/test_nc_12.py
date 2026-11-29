"""
tests/negative_controls/test_nc_12.py — NC-12: ContourShiftWithoutTailBoundError
"""
from __future__ import annotations

import unittest

from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ContourShiftWithoutTailBoundError
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph


class TestNC12(unittest.TestCase):
    def setUp(self) -> None:
        self.firewall = VerificationFirewall(SpeculationGraph(), ResearchGraph())

    def test_positive_contour_shift_without_tail_bound_rejected(self) -> None:
        """Pozitif test: Kuyruk sınırı olmaksızın kontür kaydırma reddedilmelidir."""
        stmt = "We perform a contour shift of the integral to the line Re(s) = 1/2 directly."
        with self.assertRaises(ContourShiftWithoutTailBoundError):
            self.firewall.verify_negative_controls(statement=stmt)

    def test_negative_contour_shift_with_tail_bound_passed(self) -> None:
        """Negatif test: Phragmen-Lindelof veya hızlı azalma (decay) ile kontür kaydırma geçmelidir."""
        stmt = "We shift the contour to Re(s) = 1/2 using rapid decay tail bound O(t^-2) on horizontal segments."
        self.firewall.verify_negative_controls(statement=stmt)


if __name__ == "__main__":
    unittest.main()
