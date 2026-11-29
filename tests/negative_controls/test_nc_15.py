"""
tests/negative_controls/test_nc_15.py — NC-15: NumericalEvidenceAsProofError
"""
from __future__ import annotations

import unittest

from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import (
    NodeStatus,
    NumericalEvidenceAsProofError,
    SpeculationStatus,
)
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph


class TestNC15(unittest.TestCase):
    def setUp(self) -> None:
        self.firewall = VerificationFirewall(SpeculationGraph(), ResearchGraph())

    def test_positive_numerical_evidence_promoted_to_verified_rejected(self) -> None:
        """Pozitif test: Sonlu sıfır hesaplamalarının teorem kanıtı (VERIFIED) sayılması reddedilmelidir."""
        stmt = "Verified for the first 1000000000 zeros hence RH is confirmed."
        with self.assertRaises(NumericalEvidenceAsProofError):
            self.firewall.verify_negative_controls(
                statement=stmt,
                target_status=NodeStatus.VERIFIED,
            )

        with self.assertRaises(NumericalEvidenceAsProofError):
            self.firewall.verify_negative_controls(
                statement=stmt,
                target_status=NodeStatus.KNOWN_THEOREM,
            )

    def test_negative_numerical_evidence_as_empirical_passed(self) -> None:
        """Negatif test: Aynı ifade EMPIRICALLY_SUPPORTED olarak kabul edilmelidir."""
        stmt = "Verified for the first 1000000000 zeros on the critical line."
        self.firewall.verify_negative_controls(
            statement=stmt,
            target_status=SpeculationStatus.EMPIRICALLY_SUPPORTED,
        )


if __name__ == "__main__":
    unittest.main()
