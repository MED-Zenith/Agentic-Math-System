"""
tests/negative_controls/test_nc_09.py — NC-9: ImplicitRHViaZeroDistributionError
"""
from __future__ import annotations

import unittest

from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ImplicitRHViaZeroDistributionError
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph


class TestNC09(unittest.TestCase):
    def setUp(self) -> None:
        self.firewall = VerificationFirewall(SpeculationGraph(), ResearchGraph())

    def test_positive_unconditional_zero_distribution_rejected(self) -> None:
        """Pozitif test: 'all zeros lie on critical line' ifadesi reddedilmelidir."""
        stmt = "Assuming that all zeros lie on critical line, we deduce the bound."
        with self.assertRaises(ImplicitRHViaZeroDistributionError):
            self.firewall.verify_negative_controls(statement=stmt, claim_type="CONJECTURE")

    def test_negative_conditional_zero_distribution_passed(self) -> None:
        """Negatif test: Koşullu olarak işaretlenmiş aynı ifade firewall'dan geçmelidir."""
        stmt = "Assuming that all zeros lie on critical line, we deduce the bound."
        # KNOWN_CONDITIONAL tipi ile hata fırlatmamalıdır
        self.firewall.verify_negative_controls(
            statement=stmt,
            claim_type="KNOWN_CONDITIONAL_ON_RH",
            target_status="PARTIAL_RESULT",
        )


if __name__ == "__main__":
    unittest.main()
