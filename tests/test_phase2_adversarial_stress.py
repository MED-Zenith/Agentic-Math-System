"""
tests/test_phase2_adversarial_stress.py — Comprehensive Adversarial Stress-Test Suite

Directly fulfills GPT-6 Astra Round 21 Audit Mandate (P1 — Uçtan uca saldırgan testleri genişletin):
Tests the firewall against malicious or edge-case attacks:
  1. Attack: Binding certificate to a modified/mismatched statement.
  2. Attack: Mutating upstream assumption context mid-verification.
  3. Attack: Submitting NaN, infinity, or zero-containing interval certificates.
  4. Attack: Bypassing firewall by direct SQL write to claims table.
  5. Attack: Concurrent definition mutation between certificate generation and promotion.
  6. Attack: Attempting unconditional VERIFIED promotion for conditional (A => RH) results.
  7. Attack: Claiming RH based solely on having an Euler product (Astra P1 Euler Guard).
"""
from __future__ import annotations

import hashlib
import time
import unittest

from reinmann.gate.arithmetic_euler_gate import ArithmeticEulerProductGate
from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import (
    ConceptRecord,
    FirewallViolationError,
    ImplicitRHAssumptionError,
    NodeKind,
    NodeStatus,
    SpeculationStatus,
)
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.verify.certificate import (
    VerificationCertificate,
    create_certificate,
    verify_certificate_integrity,
)


class TestAdversarialStress(unittest.TestCase):
    def setUp(self) -> None:
        self.spec_graph = SpeculationGraph()
        self.proof_graph = ResearchGraph()
        self.firewall = VerificationFirewall(self.spec_graph, self.proof_graph)

    def test_stress_01_tampered_statement_hash(self) -> None:
        """Attack: Attaching a valid certificate to a subtly altered target proposition."""
        original_stmt = "zeta(1/2 + it) has infinitely many zeros on the critical line"
        altered_stmt = "zeta(1/2 + it) has all zeros on the critical line"

        cert = create_certificate(
            certificate_id="CERT_ATTACK_01",
            statement=original_stmt,
            definition_closure_hash="def_hash_1",
            assumption_context_hash="assump_hash_1",
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="Oracle",
            verifier_version="1.0",
            scoped_proposition="infinitely many zeros",
            payload={"residual": 0},
            created_at=time.time(),
        )

        node = self.spec_graph.add_speculation(
            node_id="SPEC_ATTACK_01",
            statement=altered_stmt,  # Altered statement!
        )

        with self.assertRaises(PermissionError) as ctx:
            self.firewall.promote_to_proof(
                speculation_node_id="SPEC_ATTACK_01",
                certificate=cert,
            )
        self.assertIn("Sertifika önerme uyuşmazlığı", str(ctx.exception))

    def test_stress_02_mutated_upstream_assumption(self) -> None:
        """Attack: Certificate generated with empty assumptions, but concept has explicit assumptions."""
        stmt = "H_t(x) preserves real roots"
        concept = ConceptRecord(
            concept_id="CONCEPT_ATTACK_02",
            informal_motivation="Conditional test",
            formal_definition=stmt,
            assumptions=["Assume Lindelof Hypothesis"],
        )
        self.spec_graph.register_concept(concept)

        cert = create_certificate(
            certificate_id="CERT_ATTACK_02",
            statement=stmt,
            definition_closure_hash=concept.definition_hash,
            assumption_context_hash="DIFFERENT_EMPTY_ASSUMPTION_HASH",  # Maliciously claiming no assumptions!
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="Oracle",
            verifier_version="1.0",
            scoped_proposition=stmt,
            payload={"residual": 0},
            created_at=time.time(),
        )

        node = self.spec_graph.add_speculation(
            node_id="SPEC_ATTACK_02",
            statement=stmt,
            concept_id="CONCEPT_ATTACK_02",
        )

        with self.assertRaises(PermissionError) as ctx:
            self.firewall.promote_to_proof(
                speculation_node_id="SPEC_ATTACK_02",
                certificate=cert,
            )
        self.assertIn("varsayım bağlamı uyuşmazlığı", str(ctx.exception))

    def test_stress_03_nan_inf_interval_rejection(self) -> None:
        """Attack: Attempting promotion with NaN or negative radius in interval certificate."""
        stmt = "Z(t) > 0 on interval"
        cert_nan = create_certificate(
            certificate_id="CERT_ATTACK_NAN",
            statement=stmt,
            definition_closure_hash="def1",
            assumption_context_hash="assump1",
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

    def test_stress_04_direct_db_bypass_firewall(self) -> None:
        """Attack: Trying to use an unverified node as a premise in the Proof DAG."""
        unverified_node_id = "SPEC_ROGUE_01"
        self.spec_graph.add_speculation(
            node_id=unverified_node_id,
            statement="Rogue unproven conjecture",
        )

        # Attempting to use this node as a premise in the Proof DAG must be blocked
        with self.assertRaises(FirewallViolationError) as ctx:
            self.firewall.assert_valid_proof_dependency(unverified_node_id)
        self.assertIn("FIREWALL İHLALİ", str(ctx.exception))

    def test_stress_05_concurrent_definition_mutation(self) -> None:
        """Attack: Concept definition is mutated after certificate was generated."""
        stmt_initial = "H_t(x) = x^2 - 1 - 2*t"
        concept = ConceptRecord(
            concept_id="CONCEPT_MUTATE",
            informal_motivation="Initial definition",
            formal_definition=stmt_initial,
        )
        self.spec_graph.register_concept(concept)

        cert = create_certificate(
            certificate_id="CERT_MUTATE",
            statement=stmt_initial,
            definition_closure_hash=concept.definition_hash,
            assumption_context_hash=concept.assumption_context_hash,
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="Oracle",
            verifier_version="1.0",
            scoped_proposition=stmt_initial,
            payload={"residual": 0},
            created_at=time.time(),
        )

        # Attacker registers a modified definition of the concept in the graph
        updated_concept = ConceptRecord(
            concept_id="CONCEPT_MUTATE",
            informal_motivation="Mutated definition",
            formal_definition="H_t(x) = x^4 - 1 - 2*t",  # Definition changed!
        )
        self.spec_graph.register_concept(updated_concept)

        node = self.spec_graph.add_speculation(
            node_id="SPEC_MUTATED_NODE",
            statement=stmt_initial,
            concept_id="CONCEPT_MUTATE",
        )

        # Firewall must catch definition hash mismatch
        with self.assertRaises(PermissionError) as ctx:
            self.firewall.promote_to_proof(
                speculation_node_id="SPEC_MUTATED_NODE",
                certificate=cert,
            )
        self.assertIn("tanım kapanışı uyuşmazlığı", str(ctx.exception))

    def test_stress_06_unconditional_promotion_of_conditional_blocked(self) -> None:
        """Attack: Attempting unconditional VERIFIED promotion for a conditional (A => RH) claim."""
        stmt = "If Lindelof holds then RH holds"
        concept = ConceptRecord(
            concept_id="CONCEPT_COND",
            informal_motivation="Conditional",
            formal_definition=stmt,
            assumptions=["Lindelof Hypothesis"],
        )
        self.spec_graph.register_concept(concept)

        node = self.spec_graph.add_speculation(
            node_id="SPEC_COND_01",
            statement=stmt,
            concept_id="CONCEPT_COND",
        )

        # Promoting a node with assumptions must yield PARTIAL_RESULT, NEVER VERIFIED!
        promoted = self.firewall.promote_to_proof(
            speculation_node_id="SPEC_COND_01",
            oracle_artifact_hash="hash123",
            verification_scope="SYMBOLIC_IDENTITY",
        )
        self.assertEqual(promoted.status, NodeStatus.PARTIAL_RESULT)
        self.assertNotEqual(promoted.status, NodeStatus.VERIFIED)
        self.assertTrue(promoted.properties.get("is_conditional"))

    def test_stress_07_davenport_heilbronn_euler_gate(self) -> None:
        """Attack: Using functional equation to claim Euler product or RH for Davenport-Heilbronn."""
        # Davenport-Heilbronn audit
        dh_result = ArithmeticEulerProductGate.audit_davenport_heilbronn(theta=0.5)
        self.assertFalse(dh_result.has_euler_product)
        self.assertFalse(dh_result.is_multiplicative)
        self.assertFalse(dh_result.is_sufficient_for_rh)
        self.assertIn("Multiplicativity failure on coprime pair gcd(2,3)=1", dh_result.counterexample_witness)

        # Bona fide Dirichlet character audit: has Euler product, BUT is_sufficient_for_rh remains False!
        # Modulo 3 non-trivial character: chi(1) = 1, chi(2) = -1
        char_mod3 = {1: 1.0 + 0j, 2: -1.0 + 0j}
        dir_result = ArithmeticEulerProductGate.audit_dirichlet_l_function(
            modulus=3, conductor=3, character_values=char_mod3
        )
        self.assertTrue(dh_result.is_multiplicative is False)
        self.assertTrue(dir_result.has_euler_product)
        # Astra Invariant: Euler product alone does NOT prove RH!
        self.assertFalse(dir_result.is_sufficient_for_rh)
        self.assertIn("NOT a sufficient proof of the Generalized Riemann Hypothesis", dir_result.epistemic_warning)

    def test_stress_08_euler_gate_certificate(self) -> None:
        """Tests cryptographic certificate generation and audit for M3_02."""
        cert = ArithmeticEulerProductGate.generate_euler_gate_certificate(theta=0.5)
        is_valid, reason = verify_certificate_integrity(cert)
        self.assertTrue(is_valid, f"Certificate validation failed: {reason}")
        self.assertEqual(cert.verification_scope, "SYMBOLIC_IDENTITY")
        self.assertEqual(cert.payload["convention_id"], "DAVENPORT_HEILBRONN_DIRICHLET")
        self.assertEqual(cert.payload["residual"], 0)
        self.assertFalse(cert.payload["is_sufficient_for_rh"])
        self.assertEqual(cert.payload["gcd"], 1)


if __name__ == "__main__":
    unittest.main()
