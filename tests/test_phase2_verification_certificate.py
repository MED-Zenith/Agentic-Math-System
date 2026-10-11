"""
tests/test_phase2_verification_certificate.py — Tests for Verification Certificate & Firewall Binding
"""
from __future__ import annotations

import hashlib
import time
import unittest

from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ConceptRecord, NodeKind, SpeculationStatus
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.verify.certificate import (
    VerificationCertificate,
    compute_statement_hash,
    create_certificate,
    verify_certificate_integrity,
)


class TestVerificationCertificate(unittest.TestCase):
    def setUp(self) -> None:
        self.stmt = "partial_t H_t + partial_{xx} H_t = 0 for polynomial toy model H_t(x) = x^2 - 1 - 2*t"
        self.cert = create_certificate(
            certificate_id="CERT_TEST_01",
            statement=self.stmt,
            definition_closure_hash=hashlib.sha256(b"DEF_V1").hexdigest(),
            assumption_context_hash=hashlib.sha256(b"ASSUMP_EMPTY").hexdigest(),
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="TestVerifier:SymPy",
            verifier_version="sympy-1.13.3",
            scoped_proposition="partial_t (x^2 - 1 - 2*t) + partial_{xx} (x^2 - 1 - 2*t) = 0",
            payload={"residual": 0},
            created_at=time.time(),
        )

    def test_01_valid_certificate_passes_integrity(self) -> None:
        valid, reason = verify_certificate_integrity(self.cert)
        self.assertTrue(valid, f"Certificate integrity failed: {reason}")
        self.assertEqual(reason, "VALID")

    def test_02_tampered_statement_fails(self) -> None:
        tampered = VerificationCertificate(**self.cert.to_dict())
        tampered.statement = "tampered statement text"
        valid, reason = verify_certificate_integrity(tampered)
        self.assertFalse(valid)
        self.assertIn("MISMATCH", reason)

    def test_03_tampered_payload_hash_mismatch(self) -> None:
        tampered = VerificationCertificate(**self.cert.to_dict())
        tampered.payload = {"residual": 999}
        valid, reason = verify_certificate_integrity(tampered)
        self.assertFalse(valid)
        self.assertIn("HASH_MISMATCH", reason)

    def test_04_symbolic_identity_requires_zero_residual(self) -> None:
        bad_cert = create_certificate(
            certificate_id="CERT_BAD_RESIDUAL",
            statement=self.stmt,
            definition_closure_hash=hashlib.sha256(b"DEF_V1").hexdigest(),
            assumption_context_hash=hashlib.sha256(b"ASSUMP_EMPTY").hexdigest(),
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="TestVerifier",
            verifier_version="1.0",
            scoped_proposition="residual test",
            payload={"residual": 0.5},
            created_at=time.time(),
        )
        valid, reason = verify_certificate_integrity(bad_cert)
        self.assertFalse(valid)
        self.assertIn("SCOPE_VIOLATION", reason)

    def test_05_firewall_accepts_valid_certificate(self) -> None:
        spec_graph = SpeculationGraph()
        proof_graph = ResearchGraph()
        firewall = VerificationFirewall(spec_graph, proof_graph)

        concept = ConceptRecord(
            concept_id="CONCEPT_01",
            informal_motivation="Test motivation",
            formal_definition=self.stmt,
            definition_hash=self.cert.definition_closure_hash,
            assumption_context_hash=self.cert.assumption_context_hash,
        )
        spec_graph.register_concept(concept)

        node = spec_graph.add_speculation(
            node_id="SPEC_TEST_01",
            statement=self.stmt,
            concept_id="CONCEPT_01",
        )

        promoted = firewall.promote_to_proof(
            speculation_node_id="SPEC_TEST_01",
            certificate=self.cert,
        )
        self.assertIsNotNone(promoted)
        self.assertEqual(promoted.properties.get("certificate_hash"), self.cert.certificate_hash)
        self.assertEqual(promoted.properties.get("scoped_proposition"), self.cert.scoped_proposition)

    def test_06_firewall_rejects_mismatched_statement_certificate(self) -> None:
        spec_graph = SpeculationGraph()
        proof_graph = ResearchGraph()
        firewall = VerificationFirewall(spec_graph, proof_graph)

        node = spec_graph.add_speculation(
            node_id="SPEC_DIFF_01",
            statement="Different proposition statement here",
        )

        with self.assertRaises(PermissionError) as ctx:
            firewall.promote_to_proof(
                speculation_node_id="SPEC_DIFF_01",
                certificate=self.cert,
            )
        self.assertIn("Sertifika önerme uyuşmazlığı", str(ctx.exception))

    def test_07_firewall_rejects_mismatched_definition_closure(self) -> None:
        spec_graph = SpeculationGraph()
        proof_graph = ResearchGraph()
        firewall = VerificationFirewall(spec_graph, proof_graph)

        concept = ConceptRecord(
            concept_id="CONCEPT_DIFF",
            informal_motivation="Test motivation",
            formal_definition=self.stmt,
            definition_hash="mismatched_definition_hash_123456",
            assumption_context_hash=self.cert.assumption_context_hash,
        )
        spec_graph.register_concept(concept)

        node = spec_graph.add_speculation(
            node_id="SPEC_DEF_DIFF",
            statement=self.stmt,
            concept_id="CONCEPT_DIFF",
        )

        with self.assertRaises(PermissionError) as ctx:
            firewall.promote_to_proof(
                speculation_node_id="SPEC_DEF_DIFF",
                certificate=self.cert,
            )
        self.assertIn("tanım kapanışı uyuşmazlığı", str(ctx.exception))


    def test_08_lean_kernel_certificate_promotes(self) -> None:
        """GLM audit F2.1/F2.2: LEAN_KERNEL kapsamlı sertifika terfi EDEBİLMELİ.

        Üç yönlü scope sözlüğü tutarsızlığı düzeltmesinin doğrulaması:
        certificate.py tanımlar -> firewall.py kabul eder -> schema_v12.py tanır.
        """
        lean_cert = create_certificate(
            certificate_id="CERT_LEAN_01",
            statement=self.stmt,
            definition_closure_hash=hashlib.sha256(b"DEF_V1").hexdigest(),
            assumption_context_hash=hashlib.sha256(b"ASSUMP_EMPTY").hexdigest(),
            verification_scope="LEAN_KERNEL",
            verifier_identity="Lean4Kernel",
            verifier_version="lean-4.8.0",
            scoped_proposition="kernel check executed and passed",
            payload={"kernel_log": "no errors", "contains_sorry": False, "unwhitelisted_axioms": []},
            created_at=time.time(),
        )
        valid, reason = verify_certificate_integrity(lean_cert)
        self.assertTrue(valid, f"LEAN_KERNEL certificate should be valid: {reason}")

        spec_graph = SpeculationGraph()
        proof_graph = ResearchGraph()
        firewall = VerificationFirewall(spec_graph, proof_graph)
        spec_graph.add_speculation(node_id="SPEC_LEAN_01", statement=self.stmt)

        promoted = firewall.promote_to_proof(
            speculation_node_id="SPEC_LEAN_01",
            certificate=lean_cert,
        )
        self.assertIsNotNone(promoted)
        self.assertEqual(promoted.properties.get("verification_scope"), "LEAN_KERNEL")

    def test_09_kernelless_lean_code_rejected(self) -> None:
        """GLM audit F2.2: statik metin denetimi (lean_code) tek başına VERIFIED yazamaz.

        Lean çekirdeği ÇALIŞTIRILMADAN terfi denemesi fail-closed reddedilmelidir.
        """
        spec_graph = SpeculationGraph()
        proof_graph = ResearchGraph()
        firewall = VerificationFirewall(spec_graph, proof_graph)
        spec_graph.add_speculation(node_id="SPEC_NO_KERNEL", statement=self.stmt)

        with self.assertRaises(PermissionError) as ctx:
            firewall.promote_to_proof(
                speculation_node_id="SPEC_NO_KERNEL",
                lean_code="theorem candidate_valid : True := by trivial",
            )
        self.assertIn("Kernelsiz VERIFIED yolu kapalı", str(ctx.exception))
        # Proof grafına hiçbir düğüm yazılmamış olmalı
        self.assertEqual(len(proof_graph.list_nodes()), 0)

    def test_10_unknown_scope_rejected(self) -> None:
        """GLM audit F2.1: bilinmeyen/uydurma kapsam sertifika üretiminde reddedilmeli."""
        with self.assertRaises(ValueError) as ctx:
            create_certificate(
                certificate_id="CERT_BAD_SCOPE",
                statement=self.stmt,
                definition_closure_hash=hashlib.sha256(b"DEF_V1").hexdigest(),
                assumption_context_hash=hashlib.sha256(b"ASSUMP_EMPTY").hexdigest(),
                verification_scope="SUPER_VERIFIED_9000",
                verifier_identity="Nobody",
                verifier_version="0",
                scoped_proposition="x",
                payload={},
                created_at=time.time(),
            )
        self.assertIn("Bilinmeyen verification_scope", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
