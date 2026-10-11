"""
tests/test_redundancy_rejection.py — Unit Tests for Redundant Verification Rejection (Task 13.1)

GLM audit F2.2: terfiler artık `lean_code` statik metin denetimiyle DEĞİL,
gerçek kernel-check'i temsil eden LEAN_KERNEL kapsamlı sertifikalarla yapılır
(firewall, kernelsiz VERIFIED yolunu kapatır).
"""
from __future__ import annotations

import hashlib
import time
import unittest

from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import RedundantVerificationError, SpeculationStatus
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.llm.schemas.math_probe_v1 import Claim
from reinmann.verify.certificate import create_certificate


def make_lean_kernel_cert(statement: str, idx: int):
    """Gerçek kernel-check çıktısını temsil eden LEAN_KERNEL sertifikası üretir."""
    return create_certificate(
        certificate_id=f"CERT_RED_{idx}_{time.time()}",
        statement=statement,
        definition_closure_hash=hashlib.sha256(b"DEF_RED").hexdigest(),
        assumption_context_hash=hashlib.sha256(b"ASSUMP_EMPTY").hexdigest(),
        verification_scope="LEAN_KERNEL",
        verifier_identity="Lean4Kernel",
        verifier_version="lean-4.8.0",
        scoped_proposition="kernel check executed and passed",
        payload={"kernel_log": "no errors", "contains_sorry": False, "unwhitelisted_axioms": []},
        created_at=time.time(),
    )


class TestRedundancyRejection(unittest.TestCase):
    def setUp(self) -> None:
        self.proof_graph = ResearchGraph()
        self.spec_graph = SpeculationGraph(proof_graph=self.proof_graph)
        self.firewall = VerificationFirewall(
            speculation_graph=self.spec_graph,
            proof_graph=self.proof_graph,
        )

    def test_01_direct_rejection_after_three_verifications(self) -> None:
        """Pozitif Test: Aynı imza 3 kez doğrulandıktan sonra 4. kez RED verilmeli."""
        claim = Claim(
            claim_id="TOY_HEAT_01",
            type="LEMMA",
            statement="H_t(x) = x^2 - 1 - 2*t satisfies backward heat equation dt_H + dxx_H = 0.",
            definition_hash="hash_heat_v1",
        )

        sig = self.firewall._compute_signature(claim)

        # 0 doğrulanmış: geçmeli
        self.firewall.reject_redundant_verification(claim, max_allowed=3)

        # 1. doğrulama
        self.spec_graph.add_speculation(
            node_id="TOY_01",
            statement=claim.statement,
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
            properties={"definition_hash": claim.definition_hash},
        )
        self.firewall.promote_to_proof(
            speculation_node_id="TOY_01",
            certificate=make_lean_kernel_cert(claim.statement, 1),
        )
        self.assertEqual(self.proof_graph.count_verified_with_signature(sig), 1)

        # 2. doğrulama
        self.spec_graph.add_speculation(
            node_id="TOY_02",
            statement=claim.statement,
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
            properties={"definition_hash": claim.definition_hash},
        )
        self.firewall.promote_to_proof(
            speculation_node_id="TOY_02",
            certificate=make_lean_kernel_cert(claim.statement, 2),
        )
        self.assertEqual(self.proof_graph.count_verified_with_signature(sig), 2)

        # 3. doğrulama (Edge case: sınırda, 3. kez terfi GEÇMELİ)
        self.spec_graph.add_speculation(
            node_id="TOY_03",
            statement=claim.statement,
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
            properties={"definition_hash": claim.definition_hash},
        )
        self.firewall.promote_to_proof(
            speculation_node_id="TOY_03",
            certificate=make_lean_kernel_cert(claim.statement, 3),
        )
        self.assertEqual(self.proof_graph.count_verified_with_signature(sig), 3)

        # 4. doğrulama (Pozitif Test: 4. kez terfi REDDEDİLMELİ)
        self.spec_graph.add_speculation(
            node_id="TOY_04",
            statement=claim.statement,
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
            properties={"definition_hash": claim.definition_hash},
        )
        with self.assertRaises(RedundantVerificationError) as ctx:
            self.firewall.promote_to_proof(
                speculation_node_id="TOY_04",
                certificate=make_lean_kernel_cert(claim.statement, 4),
            )
        self.assertIn("already verified 3 times", str(ctx.exception))
        self.assertIn("exploration of novel territory", str(ctx.exception))

    def test_02_different_problem_not_rejected(self) -> None:
        """Negatif Test: Farklı matematiksel imza içeren problem engellenmemeli."""
        # 3 kez toy model doğrula
        stmt_toy = "H_t(x) satisfies backward heat equation."
        for i in range(1, 4):
            self.spec_graph.add_speculation(
                node_id=f"TOY_REP_{i}",
                statement=stmt_toy,
                status=SpeculationStatus.FORMALIZATION_CANDIDATE,
            )
            self.firewall.promote_to_proof(
                speculation_node_id=f"TOY_REP_{i}",
                certificate=make_lean_kernel_cert(stmt_toy, 10 + i),
            )

        # Farklı problem
        diff_claim = Claim(
            claim_id="DIFF_PROBLEM",
            type="LEMMA",
            statement="Novel theorem regarding zero gap lower bound dz/dt.",
            definition_hash="hash_diff",
        )

        # Reddedilmemeli
        self.firewall.reject_redundant_verification(diff_claim, max_allowed=3)

        self.spec_graph.add_speculation(
            node_id="DIFF_PROBLEM",
            statement=diff_claim.statement,
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
            properties={"definition_hash": diff_claim.definition_hash},
        )
        node = self.firewall.promote_to_proof(
            speculation_node_id="DIFF_PROBLEM",
            certificate=make_lean_kernel_cert(diff_claim.statement, 20),
        )
        self.assertIsNotNone(node)
        self.assertEqual(node.status.value, "VERIFIED")

    def test_03_recent_verified_signatures(self) -> None:
        """ResearchGraph.get_recent_verified_signatures son n tekil imzayı döndürmeli."""
        for i in range(5):
            stmt_i = f"Proposition number {i}"
            self.spec_graph.add_speculation(
                node_id=f"NODE_SIG_{i}",
                statement=stmt_i,
                status=SpeculationStatus.FORMALIZATION_CANDIDATE,
            )
            self.firewall.promote_to_proof(
                speculation_node_id=f"NODE_SIG_{i}",
                certificate=make_lean_kernel_cert(stmt_i, 30 + i),
            )

        recent = self.proof_graph.get_recent_verified_signatures(n=3)
        self.assertEqual(len(recent), 3)
