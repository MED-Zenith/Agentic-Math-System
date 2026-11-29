"""
tests/negative_controls/test_nc_13.py — NC-13: ExplicitFormulaTruncationError
"""
from __future__ import annotations

import unittest

from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ExplicitFormulaTruncationError
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph


class TestNC13(unittest.TestCase):
    def setUp(self) -> None:
        self.firewall = VerificationFirewall(SpeculationGraph(), ResearchGraph())

    def test_positive_explicit_formula_without_remainder_rejected(self) -> None:
        """Pozitif test: Kalan terimi belirtilmeyen açık formül kullanımı reddedilmelidir."""
        stmt = "Applying Riemann-von Mangoldt explicit formula psi(x) = x - sum x^rho / rho exactly."
        with self.assertRaises(ExplicitFormulaTruncationError):
            self.firewall.verify_negative_controls(statement=stmt)

    def test_negative_explicit_formula_with_remainder_passed(self) -> None:
        """Negatif test: Kalan terimi / hata terimi içeren açık formül geçmelidir."""
        stmt = "By the explicit formula, psi(x) = x - sum x^rho / rho + O(log^2 x) with error term bounded."
        self.firewall.verify_negative_controls(statement=stmt)


if __name__ == "__main__":
    unittest.main()
