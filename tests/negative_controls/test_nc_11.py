"""
tests/negative_controls/test_nc_11.py — NC-11: EulerProductOutsideDomainError
"""
from __future__ import annotations

import unittest

from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import EulerProductOutsideDomainError
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph


class TestNC11(unittest.TestCase):
    def setUp(self) -> None:
        self.firewall = VerificationFirewall(SpeculationGraph(), ResearchGraph())

    def test_positive_euler_product_in_critical_strip_rejected(self) -> None:
        """Pozitif test: Euler çarpımının kritik şeritte kullanılması reddedilmelidir."""
        stmt = "Applying Euler product expansion inside the critical strip gives bounds on zeta."
        with self.assertRaises(EulerProductOutsideDomainError):
            self.firewall.verify_negative_controls(statement=stmt)

    def test_positive_euler_product_without_bound_rejected(self) -> None:
        """Pozitif test: Tanım bölgesi belirtilmeden Euler çarpımı kullanımı reddedilmelidir."""
        stmt = "The Euler product ∏_p (1 - p^-s)^-1 converges everywhere on C."
        with self.assertRaises(EulerProductOutsideDomainError):
            self.firewall.verify_negative_controls(statement=stmt)

    def test_negative_euler_product_in_convergence_halfplane_passed(self) -> None:
        """Negatif test: Re(s) > 1 veya Re(s) = 2 bölgesinde Euler çarpımı geçerlidir."""
        stmt_1 = "The Euler product converges absolutely for Re(s) > 1."
        stmt_2 = "Evaluating the Euler product at Re(s) = 2 yields pi^2 / 6."
        self.firewall.verify_negative_controls(statement=stmt_1)
        self.firewall.verify_negative_controls(statement=stmt_2)


if __name__ == "__main__":
    unittest.main()
