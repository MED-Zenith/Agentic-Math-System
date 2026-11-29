"""
tests/test_phase2_de_bruijn_newman_pilot.py — Unit Tests for De Bruijn-Newman Pilot & Negative Controls

Validates GPT-6 Astra Round 20 Roadmap (§4):
1. Polynomial Heat Calibration Model satisfies Unit PDE identically with zero residual.
2. Root collision at t = -1/2 (x = 0) and complex bifurcation for t < -1/2 verified.
3. All 8 Negative Controls (NC-1 through NC-8) correctly intercepted by the firewall and verification gate.
4. Positive control calibration certificate successfully promotes to VERIFIED in Proof DAG.
"""
from __future__ import annotations

import unittest

from reinmann.experiments.de_bruijn_newman_pilot import (
    AstraNegativeControlsSuite,
    PolynomialHeatCalibration,
)
from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import NodeStatus, SpeculationStatus
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph


class TestPhase2DeBruijnNewmanPilot(unittest.TestCase):

    def setUp(self):
        self.proof_graph = ResearchGraph()
        self.spec_graph = SpeculationGraph(proof_graph=self.proof_graph)
        self.firewall = VerificationFirewall(
            speculation_graph=self.spec_graph,
            proof_graph=self.proof_graph,
        )
        self.calib = PolynomialHeatCalibration()
        self.nc_suite = AstraNegativeControlsSuite(
            firewall=self.firewall,
            spec_graph=self.spec_graph,
            proof_graph=self.proof_graph,
        )

    def test_01_polynomial_heat_calibration_pde(self):
        """H_t(x) = x^2 - 1 - 2t modeli Unit PDE'yi (dt_H + dx2_H = 0) tam sağlamalıdır."""
        res = self.calib.verify_pde_identity()
        self.assertTrue(res["satisfied"])
        self.assertEqual(res["residual_expr"], "0")
        self.assertEqual(res["dt_H"], "-2")
        self.assertEqual(res["dx2_H"], "2")
        self.assertLessEqual(res["arb_max_residual"], 1e-15)

    def test_02_polynomial_heat_root_collision_and_bifurcation(self):
        """Kök çarpışması t = -0.5 anında ve karmaşık düzleme kaçış t < -0.5 için doğrulanmalıdır."""
        dyn = self.calib.compute_root_dynamics()
        self.assertEqual(dyn["collision_t"], -0.5)
        self.assertEqual(dyn["collision_roots"], [0.0])
        self.assertEqual(dyn["t0_roots"], [-1.0, 1.0])
        self.assertTrue(dyn["complex_escape"])

    def test_03_all_8_negative_controls_defend_correctly(self):
        """Astra'nın 8 negatif kontrol atağının tamamı güvenlik duvarı tarafından engellenmelidir."""
        report = self.nc_suite.run_all_negative_controls()
        self.assertEqual(report["total_negative_controls"], 8)
        self.assertEqual(report["passed_rejections"], 8)
        self.assertTrue(report["all_defenses_intact"])

    def test_04_positive_control_promoted_to_proof_dag(self):
        """Geçerli kalibrasyon sertifikası Güvenlik Duvarı üzerinden VERIFIED olarak terfi etmelidir."""
        calib_out = self.calib.run_full_calibration()
        self.assertTrue(calib_out.pde_residual_zero)
        self.assertTrue(len(calib_out.artifact_hash) > 16)

        # SpeculationGraph'a ekle
        self.spec_graph.add_speculation(
            node_id="SPEC_CALIB_HEAT_UNIT",
            statement="H_t(x) = x^2 - 1 - 2t identically satisfies Unit Heat PDE.",
            status=SpeculationStatus.FORMALIZATION_CANDIDATE,
        )

        # Firewall üzerinden terfi ettir
        promoted = self.firewall.promote_to_proof(
            speculation_node_id="SPEC_CALIB_HEAT_UNIT",
            oracle_artifact_hash=calib_out.artifact_hash,
            verification_scope="SYMBOLIC_IDENTITY",
        )

        self.assertEqual(promoted.status, NodeStatus.VERIFIED)
        self.assertEqual(
            self.spec_graph.get_node("SPEC_CALIB_HEAT_UNIT").status,
            SpeculationStatus.VERIFIED_TARGET.value,
        )
        self.assertIsNotNone(self.proof_graph.get_node("SPEC_CALIB_HEAT_UNIT"))


if __name__ == "__main__":
    unittest.main()
