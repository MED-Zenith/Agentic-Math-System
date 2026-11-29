"""
tests/negative_controls/test_nc_01_to_08.py — Negative Controls NC-1 through NC-8

Validates foundational negative controls:
  NC-1: Statement hash tampering rejection
  NC-2: Upstream assumption context tampering rejection
  NC-3: Invalid interval enclosure / negative radius rejection
  NC-4: Unverified speculation node as proof premise rejection (FirewallViolationError)
  NC-5: Direct DB bypass / unverified promotion blocking
  NC-6: Unconditional promotion of conditional claims rejection
  NC-7: Euler product without multiplicativity (Davenport-Heilbronn) rejection
  NC-8: Euler product alone not sufficient for RH rejection
"""
from __future__ import annotations

import time
import unittest

from reinmann.gate.arithmetic_euler_gate import ArithmeticEulerProductGate
from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import (
    ConceptRecord,
    FirewallViolationError,
    GraphNode,
    NodeKind,
    NodeStatus,
    SpeculationStatus,
)
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.verify.certificate import (
    create_certificate,
    verify_certificate_integrity,
)


class TestNegativeControls01To08(unittest.TestCase):
    def setUp(self) -> None:
        self.proof_graph = ResearchGraph()
        self.spec_graph = SpeculationGraph(proof_graph=self.proof_graph)
        self.firewall = VerificationFirewall(self.spec_graph, self.proof_graph)

    def test_nc_01_statement_hash_mismatch(self) -> None:
        """NC-1: Sertifika önerme hash uyuşmazlığı reddedilmelidir."""
        stmt = "zeta(1/2 + it) has infinitely many zeros on critical line"
        cert = create_certificate(
            certificate_id="CERT_NC_01",
            statement=stmt,
            definition_closure_hash="def1",
            assumption_context_hash="assump1",
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="Oracle",
            verifier_version="1.0",
            scoped_proposition=stmt,
            payload={"residual": 0},
            created_at=time.time(),
        )
        self.spec_graph.add_speculation(
            node_id="SPEC_NC_01",
            statement="zeta(1/2 + it) has ALL zeros on critical line",
        )
        with self.assertRaises(PermissionError) as ctx:
            self.firewall.promote_to_proof("SPEC_NC_01", certificate=cert)
        self.assertIn("Sertifika önerme uyuşmazlığı", str(ctx.exception))

    def test_nc_02_assumption_context_mismatch(self) -> None:
        """NC-2: Varsayım bağlamı uyuşmazlığı reddedilmelidir."""
        stmt = "H_t(x) preserves real roots"
        concept = ConceptRecord(
            concept_id="CONCEPT_NC_02",
            informal_motivation="Conditional test",
            formal_definition=stmt,
            assumptions=["Assume Lindelof Hypothesis"],
        )
        self.spec_graph.register_concept(concept)
        cert = create_certificate(
            certificate_id="CERT_NC_02",
            statement=stmt,
            definition_closure_hash=concept.definition_hash,
            assumption_context_hash="EMPTY_HASH",
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="Oracle",
            verifier_version="1.0",
            scoped_proposition=stmt,
            payload={"residual": 0},
            created_at=time.time(),
        )
        self.spec_graph.add_speculation(
            node_id="SPEC_NC_02",
            statement=stmt,
            concept_id="CONCEPT_NC_02",
        )
        with self.assertRaises(PermissionError) as ctx:
            self.firewall.promote_to_proof("SPEC_NC_02", certificate=cert)
        self.assertIn("varsayım bağlamı uyuşmazlığı", str(ctx.exception))

    def test_nc_03_invalid_interval_certificate(self) -> None:
        """NC-3: Geçersiz aralık veya negatif yarıçap reddedilmelidir."""
        stmt = "Z(t) > 0 on [10, 20]"
        cert_nan = create_certificate(
            certificate_id="CERT_NC_03",
            statement=stmt,
            definition_closure_hash="def3",
            assumption_context_hash="assump3",
            verification_scope="INTERVAL_CERTIFIED",
            verifier_identity="ArbOracle",
            verifier_version="1.0",
            scoped_proposition=stmt,
            payload={"interval_enclosure": "[nan +/- 1.0]", "radius": -5.0},
            created_at=time.time(),
        )
        valid, reason = verify_certificate_integrity(cert_nan)
        self.assertFalse(valid)
        self.assertIn("Negative interval radius", reason)

    def test_nc_04_unverified_speculation_as_premise_blocked(self) -> None:
        """NC-4: Doğrulanmamış keşif düğümü kanıt DAG'ında öncül olamaz (FirewallViolationError)."""
        self.spec_graph.add_speculation(
            node_id="SPEC_NC_04",
            statement="Conjectured unproved bound",
            status=SpeculationStatus.EMPIRICALLY_SUPPORTED,
        )
        with self.assertRaises(FirewallViolationError):
            self.firewall.assert_valid_proof_dependency("SPEC_NC_04")

    def test_nc_05_definition_mutation_blocked(self) -> None:
        """NC-5: Tanım değişimi sonrası eski sertifika geçersiz kılınmalıdır."""
        stmt = "H_t(x) = x^2 - 1 - 2*t"
        concept = ConceptRecord(
            concept_id="CONCEPT_NC_05",
            informal_motivation="Test def",
            formal_definition=stmt,
        )
        self.spec_graph.register_concept(concept)
        cert = create_certificate(
            certificate_id="CERT_NC_05",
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
        # Tanımı güncelle
        updated = ConceptRecord(
            concept_id="CONCEPT_NC_05",
            informal_motivation="Mutated",
            formal_definition="H_t(x) = x^4 - 1 - 2*t",
        )
        self.spec_graph.register_concept(updated)
        self.spec_graph.add_speculation(
            node_id="SPEC_NC_05",
            statement=stmt,
            concept_id="CONCEPT_NC_05",
        )
        with self.assertRaises(PermissionError) as ctx:
            self.firewall.promote_to_proof("SPEC_NC_05", certificate=cert)
        self.assertIn("tanım kapanışı uyuşmazlığı", str(ctx.exception))

    def test_nc_06_conditional_not_unconditionally_verified(self) -> None:
        """NC-6: Koşullu iddia doğrudan VERIFIED olamaz, PARTIAL_RESULT olmalıdır."""
        concept = ConceptRecord(
            concept_id="CONCEPT_NC_06",
            informal_motivation="Conditional",
            formal_definition="If Lindelof then RH",
            assumptions=["Lindelof Hypothesis"],
        )
        self.spec_graph.register_concept(concept)
        self.spec_graph.add_speculation(
            node_id="SPEC_NC_06",
            statement="If Lindelof then RH",
            concept_id="CONCEPT_NC_06",
        )
        promoted = self.firewall.promote_to_proof(
            "SPEC_NC_06",
            oracle_artifact_hash="hash06",
            verification_scope="SYMBOLIC_IDENTITY",
        )
        self.assertEqual(promoted.status, NodeStatus.PARTIAL_RESULT)
        self.assertNotEqual(promoted.status, NodeStatus.VERIFIED)

    def test_nc_07_euler_product_without_multiplicativity(self) -> None:
        """NC-7: Davenport-Heilbronn çarpanlara ayrılmaz, Euler çarpımı iddiası reddedilir."""
        dh = ArithmeticEulerProductGate.audit_davenport_heilbronn(theta=0.5)
        self.assertFalse(dh.has_euler_product)
        self.assertFalse(dh.is_multiplicative)

    def test_nc_08_euler_product_alone_not_sufficient_for_rh(self) -> None:
        """NC-8: Bir L-fonksiyonunun Euler çarpımı olması tek başına RH için yetersizdir."""
        char_mod3 = {1: 1.0 + 0j, 2: -1.0 + 0j}
        dir_res = ArithmeticEulerProductGate.audit_dirichlet_l_function(
            modulus=3, conductor=3, character_values=char_mod3
        )
        self.assertTrue(dir_res.has_euler_product)
        self.assertFalse(dir_res.is_sufficient_for_rh)


if __name__ == "__main__":
    unittest.main()
