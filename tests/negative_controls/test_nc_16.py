"""
tests/negative_controls/test_nc_16.py — NC-16: DefinitionDriftError
"""
from __future__ import annotations

import time
import unittest

from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ConceptRecord, DefinitionDriftError
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.verify.certificate import create_certificate


class TestNC16(unittest.TestCase):
    def setUp(self) -> None:
        self.firewall = VerificationFirewall(SpeculationGraph(), ResearchGraph())

    def test_positive_definition_drift_detected(self) -> None:
        """Pozitif test: Sertifikanın tanım hash'i ile güncel kavram tanım hash'i uyuşmazsa DefinitionDriftError fırlatılmalıdır."""
        stmt = "H_t(x) = x^2 - 1 - 2*t"
        concept = ConceptRecord(
            concept_id="CONCEPT_NC_16",
            informal_motivation="Concept test",
            formal_definition="H_t(x) = x^4 - 1 - 2*t",  # Farklı tanım
        )

        cert = create_certificate(
            certificate_id="CERT_NC_16",
            statement=stmt,
            definition_closure_hash="ORIGINAL_OLD_HASH_123",
            assumption_context_hash=concept.assumption_context_hash,
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="Oracle",
            verifier_version="1.0",
            scoped_proposition=stmt,
            payload={"residual": 0},
            created_at=time.time(),
        )

        with self.assertRaises(DefinitionDriftError):
            self.firewall.verify_negative_controls(
                statement=stmt,
                concept=concept,
                certificate=cert,
            )

    def test_negative_matching_definition_hash_passed(self) -> None:
        """Negatif test: Sertifika ile kavram tanım hash'i eşleştiğinde geçmelidir."""
        stmt = "H_t(x) = x^2 - 1 - 2*t"
        concept = ConceptRecord(
            concept_id="CONCEPT_NC_16_MATCH",
            informal_motivation="Concept test",
            formal_definition=stmt,
        )

        cert = create_certificate(
            certificate_id="CERT_NC_16_MATCH",
            statement=stmt,
            definition_closure_hash=concept.definition_hash,
            assumption_context_hash=concept.assumption_context_hash,
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="Oracle",
            verifier_version="1.0",
            scoped_proposition=stmt,
            payload={"residual": 0},
            created_at=time.time(),
        )

        self.firewall.verify_negative_controls(
            statement=stmt,
            concept=concept,
            certificate=cert,
        )


if __name__ == "__main__":
    unittest.main()
