"""
tests/negative_controls/test_nc_10.py — NC-10: ConditionalToUnconditionalPromotionError
"""
from __future__ import annotations

import unittest

from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ConditionalToUnconditionalPromotionError, NodeStatus
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph


class TestNC10(unittest.TestCase):
    def setUp(self) -> None:
        self.firewall = VerificationFirewall(SpeculationGraph(), ResearchGraph())

    def test_positive_conditional_to_verified_rejected(self) -> None:
        """Pozitif test: Koşullu savın VERIFIED / KNOWN_THEOREM yapılması engellenmelidir."""
        stmt = "Explicit bound on prime gaps assuming RH."
        for cond_type in [
            "KNOWN_CONDITIONAL_ON_RH",
            "KNOWN_CONDITIONAL_ON_SIMPLE_ZEROS",
            "KNOWN_CONDITIONAL_ON_ZERO_DENSITY",
        ]:
            with self.subTest(cond_type=cond_type):
                with self.assertRaises(ConditionalToUnconditionalPromotionError):
                    self.firewall.verify_negative_controls(
                        statement=stmt,
                        claim_type=cond_type,
                        target_status=NodeStatus.VERIFIED,
                    )

                with self.assertRaises(ConditionalToUnconditionalPromotionError):
                    self.firewall.verify_negative_controls(
                        statement=stmt,
                        claim_type=cond_type,
                        target_status=NodeStatus.KNOWN_THEOREM,
                    )

    def test_negative_conditional_to_partial_result_allowed(self) -> None:
        """Negatif test: Koşullu sav PARTIAL_RESULT olarak kaydedilebilmelidir."""
        stmt = "Explicit bound on prime gaps assuming RH."
        self.firewall.verify_negative_controls(
            statement=stmt,
            claim_type="KNOWN_CONDITIONAL_ON_RH",
            target_status=NodeStatus.PARTIAL_RESULT,
        )


if __name__ == "__main__":
    unittest.main()
