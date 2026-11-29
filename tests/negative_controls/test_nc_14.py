"""
tests/negative_controls/test_nc_14.py — NC-14: ZeroSimplicityAssumptionError
"""
from __future__ import annotations

import unittest

from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ZeroSimplicityAssumptionError
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph


class TestNC14(unittest.TestCase):
    def setUp(self) -> None:
        self.firewall = VerificationFirewall(SpeculationGraph(), ResearchGraph())

    def test_positive_unconditional_zero_simplicity_rejected(self) -> None:
        """Pozitif test: Sıfırların basitliği varsayımı koşulsuzken reddedilmelidir."""
        stmt = "Assume that all zeros are simple, which simplifies the pole cancellation."
        with self.assertRaises(ZeroSimplicityAssumptionError):
            self.firewall.verify_negative_controls(statement=stmt, claim_type="CONJECTURE")

    def test_negative_conditional_zero_simplicity_passed(self) -> None:
        """Negatif test: KNOWN_CONDITIONAL_ON_SIMPLE_ZEROS olarak işaretlendiğinde geçmelidir."""
        stmt = "Assume that all zeros are simple, which simplifies the pole cancellation."
        self.firewall.verify_negative_controls(
            statement=stmt,
            claim_type="KNOWN_CONDITIONAL_ON_SIMPLE_ZEROS",
        )


if __name__ == "__main__":
    unittest.main()
