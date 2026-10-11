"""
tests/test_phase2_dual_graph_and_firewall.py — Unit Tests for Phase 2 Dual-Graph & Verification Firewall

Validates GPT-6 Astra Round 19 Directives (P2.0 & P2.1):
1. SpeculationGraph blocks direct assignment of VERIFIED status (raises SandboxPromotionError).
2. VerificationFirewall blocks unverified speculation nodes as proof premises (raises FirewallViolationError).
3. One-Way Read Rule: SpeculationGraph can query verified proof nodes, Proof DAG cannot depend on unverified speculations.
4. ConceptRecord versioning: Updating formal definition increments definition_version.
5. ObligationCompiler detects implicit and circular Riemann Hypothesis assumptions.
6. Lean 4 Gate rejects proofs with 'sorry' or 'sorryAx'.
7. Lean 4 Gate rejects unwhitelisted custom axioms.
8. Valid Lean 4 proof promotes node to VERIFIED in Proof DAG.
9. Valid CAS/Arb Oracle artifact promotes node to VERIFIED in Proof DAG.
10. Conditional proof with explicit assumptions is promoted as PARTIAL_RESULT, never unconditional VERIFIED.
"""
from __future__ import annotations

import unittest

from reinmann.graph.firewall import ObligationRecord, VerificationFirewall
from reinmann.graph.model import (
    ConceptRecord,
    FirewallViolationError,
    GraphNode,
    ImplicitRHAssumptionError,
    NodeKind,
    NodeStatus,
    SandboxPromotionError,
    SpeculationStatus,
)
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph


class TestPhase2DualGraphAndFirewall(unittest.TestCase):

    def setUp(self):
        self.proof_graph = ResearchGraph()
        self.spec_graph = SpeculationGraph(proof_graph=self.proof_graph)
        self.firewall = VerificationFirewall(
            speculation_graph=self.spec_graph,
            proof_graph=self.proof_graph,
        )

    def test_01_speculation_graph_blocks_direct_verified_status(self):
        """Sandbox doğrudan VERIFIED statüsü vermeyi reddetmelidir."""
        with self.assertRaises(SandboxPromotionError):
            self.spec_graph.add_node(
                GraphNode(
                    id="SPEC_01",
                    kind=NodeKind.CLAIM,
                    statement="Riemann Hypothesis is true.",
                    status=NodeStatus.VERIFIED,
                )
            )

        # add_speculation ile de reddedilmelidir
        with self.assertRaises(SandboxPromotionError):
            self.spec_graph.add_speculation(
                node_id="SPEC_02",
                statement="RH holds.",
                status=NodeStatus.VERIFIED,
            )

        # Varolan düğümü güncelleme denerse de reddedilmelidir
        self.spec_graph.add_speculation(
            node_id="SPEC_03",
            statement="Conjecture on zeta zeros.",
            status=SpeculationStatus.TESTABLE_CONJECTURE,
        )
        with self.assertRaises(SandboxPromotionError):
            self.spec_graph.update_status("SPEC_03", "VERIFIED")

    def test_02_proof_graph_cannot_use_unverified_speculation_as_premise(self):
        """Kanıt grafı doğrulanmamış keşif düğümlerini öncül olarak kabul edemez."""
        self.spec_graph.add_speculation(
            node_id="SPEC_UNVERIFIED",
            statement="Conjectured spectral operator bound.",
            status=SpeculationStatus.EMPIRICALLY_SUPPORTED,
        )

        with self.assertRaises(FirewallViolationError):
            self.firewall.assert_valid_proof_dependency("SPEC_UNVERIFIED")

    def test_03_one_way_read_rule(self):
        """Keşif grafı kanıt grafını okuyabilir, tersi otomatik bağımlılık yaratmaz."""
        self.proof_graph.add_node(
            GraphNode(
                id="THM_HADAMARD_01",
                kind=NodeKind.THEOREM,
                statement="Zeta has no zeros on Re(s) = 1.",
                status=NodeStatus.VERIFIED,
            )
        )

        theorems = self.spec_graph.get_verified_theorems()
        self.assertEqual(len(theorems), 1)
        self.assertEqual(theorems[0].id, "THM_HADAMARD_01")

        # Henüz kanıt grafında öncül olabilirlik doğrulanmış olmalıdır
        # (doğrulanmış teorem için hata fırlatmaz)
        self.firewall.assert_valid_proof_dependency("THM_HADAMARD_01")

    def test_04_concept_versioning_on_definition_change(self):
        """Kavram tanımı değiştiğinde sürüm (definition_version) artmalıdır."""
        c1 = ConceptRecord(
            concept_id="CONCEPT_PSEUDO_LAPLACIAN",
            informal_motivation="Analogy with Selberg trace formula.",
            formal_definition="L = -d^2/dx^2 + V(x)",
            ambient_theory="SpectralTheory",
        )
        self.spec_graph.register_concept(c1)
        self.assertEqual(c1.definition_version, 1)

        # Tanımı güncelle
        c2 = ConceptRecord(
            concept_id="CONCEPT_PSEUDO_LAPLACIAN",
            informal_motivation="Refined analogy.",
            formal_definition="L = -d^2/dx^2 + V(x) + W(x)",
            ambient_theory="SpectralTheory",
        )
        saved = self.spec_graph.register_concept(c2)
        self.assertEqual(saved.definition_version, 2)

    def test_05_obligation_compiler_detects_implicit_rh_assumption(self):
        """Gizli veya döngüsel RH varsayımları yakalanmalıdır."""
        obl = self.firewall.compile_obligations(
            speculation_node_id="SPEC_CIRCULAR",
            target_statement="Let H be a self-adjoint operator whose spectrum equals the non-trivial zeros of zeta.",
            assumptions=["Assume Riemann Hypothesis"],
            ambient_theory="OperatorTheory",
        )
        self.assertTrue(obl.is_circular)
        self.assertIn("Döngüsel", obl.circularity_reason)

        # Firewall terfisi denendiğinde ImplicitRHAssumptionError fırlatılmalıdır
        self.spec_graph.add_speculation(
            node_id="SPEC_CIRCULAR",
            statement="Let H be a self-adjoint operator whose spectrum equals the non-trivial zeros of zeta.",
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
        )
        with self.assertRaises(ImplicitRHAssumptionError):
            self.firewall.promote_to_proof("SPEC_CIRCULAR")

    def test_06_lean_kernel_gate_rejects_sorry_and_sorry_ax(self):
        """Lean kodunda sorry veya sorryAx tespit edilirse terfi reddedilmelidir."""
        self.spec_graph.add_speculation(
            node_id="SPEC_LEAN_SORRY",
            statement="Convention spatial rescaling.",
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
        )
        lean_code_with_sorry = """
        theorem convention_rescaling : True := by
          sorry
        """
        with self.assertRaises(PermissionError) as ctx:
            self.firewall.promote_to_proof(
                "SPEC_LEAN_SORRY",
                lean_code=lean_code_with_sorry,
            )
        self.assertIn("sorry", str(ctx.exception))

    def test_07_lean_kernel_gate_rejects_unwhitelisted_custom_axioms(self):
        """İzinsiz özel aksiyomlar tespit edilirse terfi engellenmelidir."""
        self.spec_graph.add_speculation(
            node_id="SPEC_LEAN_AXIOM",
            statement="Unproven spectral gap.",
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
        )
        lean_code_with_custom_axiom = """
        axiom unproved_spectral_gap : False
        """
        with self.assertRaises(PermissionError) as ctx:
            self.firewall.promote_to_proof(
                "SPEC_LEAN_AXIOM",
                lean_code=lean_code_with_custom_axiom,
                used_axioms=["unproved_spectral_gap"],
            )
        self.assertIn("İzinsiz Lean aksiyomları", str(ctx.exception))

    def test_08_successful_lean_promotion_through_firewall(self):
        """LEAN_KERNEL sertifikasıyla Lean kanıtı VERIFIED terfi etmelidir.

        GLM audit F2.2: yalnızca lean_code (statik metin) terfi EDEMEZ —
        gerçek kernel-check'ten gelen LEAN_KERNEL sertifikası zorunludur.
        (divisorSigma ifadesi matematiksel olarak da düzeltildi:
        Nat.divisorSigma 1 n = tau(n); tau(5040)=60.)
        """
        import hashlib
        import time as _time

        from reinmann.verify.certificate import create_certificate

        stmt = "Nat.divisorSigma 1 5040 = 60 (tau of 5040)"
        self.spec_graph.add_speculation(
            node_id="SPEC_ROBIN_5040",
            statement=stmt,
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
        )
        clean_lean = """
        theorem tau_5040 : Nat.divisorSigma 1 5040 = 60 := by
          decide
        """
        # 1) Sertifika olmadan statik denetim terfi EDEMEZ (fail-closed).
        with self.assertRaises(PermissionError) as ctx:
            self.firewall.promote_to_proof(
                "SPEC_ROBIN_5040",
                lean_code=clean_lean,
                used_axioms=["propext"],
            )
        self.assertIn("Kernelsiz VERIFIED yolu kapalı", str(ctx.exception))

        # 2) LEAN_KERNEL sertifikasıyla terfi MÜMKÜN.
        kernel_cert = create_certificate(
            certificate_id=f"CERT_TAU5040_{_time.time()}",
            statement=stmt,
            definition_closure_hash=hashlib.sha256(b"DEF_TAU").hexdigest(),
            assumption_context_hash=hashlib.sha256(b"ASSUMP_EMPTY").hexdigest(),
            verification_scope="LEAN_KERNEL",
            verifier_identity="Lean4Kernel",
            verifier_version="lean-4.8.0",
            scoped_proposition="kernel check executed and passed",
            payload={"kernel_log": "no errors", "contains_sorry": False, "unwhitelisted_axioms": []},
            created_at=_time.time(),
        )
        promoted = self.firewall.promote_to_proof(
            "SPEC_ROBIN_5040",
            lean_code=clean_lean,
            used_axioms=["propext"],
            certificate=kernel_cert,
        )
        self.assertEqual(promoted.status, NodeStatus.VERIFIED)
        self.assertEqual(promoted.id, "SPEC_ROBIN_5040")

        # SpeculationGraph içindeki düğüm durumu güncellenmiş olmalıdır
        spec_node = self.spec_graph.get_node("SPEC_ROBIN_5040")
        self.assertEqual(spec_node.status, SpeculationStatus.VERIFIED_TARGET.value)

        # Artık kanıt grafında öncül olarak kullanılabilir
        self.firewall.assert_valid_proof_dependency("SPEC_ROBIN_5040")

    def test_09_successful_oracle_certificate_promotion_through_firewall(self):
        """Sertifikalı CAS/Arb Oracle kanıtı başarıyla VERIFIED terfi etmelidir."""
        self.spec_graph.add_speculation(
            node_id="SPEC_TOY_COLLISION",
            statement="H_t(x) = x^2 - (t - a)/2 satisfies Quarter PDE.",
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
        )
        promoted = self.firewall.promote_to_proof(
            "SPEC_TOY_COLLISION",
            oracle_artifact_hash="abc123def4567890123456789012345678901234567890123456789012345678",
            verification_scope="SYMBOLIC_IDENTITY",
        )
        self.assertEqual(promoted.status, NodeStatus.VERIFIED)
        self.assertEqual(self.spec_graph.get_node("SPEC_TOY_COLLISION").status, SpeculationStatus.VERIFIED_TARGET.value)

    def test_10_conditional_proof_promoted_as_partial_result(self):
        """Açık varsayımlara (A => RH) dayanan kanıt VERIFIED değil PARTIAL_RESULT olmalıdır."""
        concept = ConceptRecord(
            concept_id="CONCEPT_GUE_RANDOM_MATRIX",
            formal_definition="GUE Pair Correlation Conjecture",
            assumptions=["Montgomery Pair Correlation Conjecture"],
        )
        self.spec_graph.register_concept(concept)

        self.spec_graph.add_speculation(
            node_id="SPEC_CONDITIONAL_CLAIM",
            statement="Asymptotic zero spacing under GUE assumption.",
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
            properties={"concept_id": "CONCEPT_GUE_RANDOM_MATRIX"},
        )

        promoted = self.firewall.promote_to_proof("SPEC_CONDITIONAL_CLAIM")
        self.assertEqual(promoted.status, NodeStatus.PARTIAL_RESULT)
        self.assertTrue(promoted.properties.get("is_conditional"))
        self.assertEqual(
            self.spec_graph.get_node("SPEC_CONDITIONAL_CLAIM").status,
            SpeculationStatus.PROVED_UNDER_EXPLICIT_ASSUMPTIONS.value,
        )


if __name__ == "__main__":
    unittest.main()
