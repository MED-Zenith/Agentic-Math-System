"""
tests/negative_controls/test_nc_17_to_22_p_vs_np.py — Negative Controls NC-17 through NC-22 + P vs NP Barriers
"""
from __future__ import annotations

import unittest

from pydantic import ValidationError

from reinmann.curriculum.complexity_barrier_validator import validate_complexity_barrier_convention
from reinmann.curriculum.pde_validator import validate_pde_convention
from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import (
    AlgebrizingBarrierError,
    ConditionalToUnconditionalPromotionError,
    HeuristicSATTimeAsComplexityProofError,
    ImplicitPvsNPAssumptionError,
    MonotoneToGeneralCircuitOverreachError,
    NaturalProofsBarrierError,
    NodeStatus,
    PolynomialHierarchyCollapseOverreachError,
    RelativizingArgumentError,
    SpeculationStatus,
)
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.llm.schemas.math_probe_v1 import Claim


class TestNC17To22PvsNP(unittest.TestCase):
    def setUp(self) -> None:
        self.proof_graph = ResearchGraph()
        self.spec_graph = SpeculationGraph(proof_graph=self.proof_graph)
        self.firewall = VerificationFirewall(self.spec_graph, self.proof_graph)

    def test_nc_17_relativizing_argument_rejected_and_exempt_passes(self) -> None:
        with self.assertRaises(RelativizingArgumentError):
            self.firewall.verify_negative_controls(
                "Pure diagonalization proves P != NP unconditionally."
            )
        with self.assertRaises(RelativizingArgumentError):
            self.firewall.verify_negative_controls(
                "Black-box oracle simulation proves P != NP."
            )
        # Non-relativizing white-box framing passes
        self.firewall.verify_negative_controls(
            "Using a non-relativizing circuit-inspection technique, we audit Baker-Gill-Solovay."
        )

    def test_nc_18_natural_proofs_barrier_rejected_and_ac0_passes(self) -> None:
        with self.assertRaises(NaturalProofsBarrierError):
            self.firewall.verify_negative_controls(
                "A constructive and large Boolean property proves NP not in P/poly."
            )
        with self.assertRaises(NaturalProofsBarrierError):
            self.firewall.verify_negative_controls(
                "Largeness and constructivity directly yield superpolynomial general circuit lower bounds."
            )
        # Restricted to AC^0 passes Natural Proofs barrier
        self.firewall.verify_negative_controls(
            "A constructive and large Boolean property in AC^0 separates PARITY from AC^0."
        )

    def test_nc_19_algebrizing_barrier_rejected_and_non_algebrizing_passes(self) -> None:
        with self.assertRaises(AlgebrizingBarrierError):
            self.firewall.verify_negative_controls(
                "Pure low-degree extension arithmetization proves P != NP."
            )
        with self.assertRaises(AlgebrizingBarrierError):
            self.firewall.verify_negative_controls(
                "Multilinear extension alone without non-algebrizing separates P from NP."
            )
        # Exploits non-algebrizing property passes
        self.firewall.verify_negative_controls(
            "This gate-by-gate compression exploits non-algebrizing bit locality."
        )

    def test_nc_20_monotone_to_general_overreach_rejected(self) -> None:
        with self.assertRaises(MonotoneToGeneralCircuitOverreachError):
            self.firewall.verify_negative_controls(
                "Monotone circuit lower bound for CLIQUE directly proves P != NP."
            )
        with self.assertRaises(MonotoneToGeneralCircuitOverreachError):
            self.firewall.verify_negative_controls(
                "Razborov monotone bound implies general circuit lower bound."
            )
        # Scoped strictly to monotone circuits passes
        self.firewall.verify_negative_controls(
            "CLIQUE_{n,k} requires superpolynomial monotone {AND, OR} circuits (Tardos 1988 restricts lifting)."
        )

    def test_nc_21_heuristic_sat_runtime_as_theorem_rejected(self) -> None:
        stmt = "Checked all 3-SAT instances up to n=24 and solver took exponential time."
        with self.assertRaises(HeuristicSATTimeAsComplexityProofError):
            self.firewall.verify_negative_controls(stmt, target_status=NodeStatus.VERIFIED)
        with self.assertRaises(HeuristicSATTimeAsComplexityProofError):
            self.firewall.verify_negative_controls(stmt, target_status=NodeStatus.KNOWN_THEOREM)
        # Empirical status in SpeculationGraph is permitted
        self.firewall.verify_negative_controls(
            stmt, target_status=SpeculationStatus.EMPIRICALLY_SUPPORTED
        )

    def test_nc_22_ph_collapse_unconditional_rejected_and_conditional_passes(self) -> None:
        stmt = "Assuming the Polynomial Hierarchy does not collapse, we deduce circuit bounds."
        with self.assertRaises(PolynomialHierarchyCollapseOverreachError):
            self.firewall.verify_negative_controls(stmt, claim_type="CONJECTURE")
        self.firewall.verify_negative_controls(
            stmt,
            claim_type="KNOWN_CONDITIONAL_ON_P_NEQ_NP",
            target_status=NodeStatus.PARTIAL_RESULT,
        )

    def test_nc_10_conditional_p_vs_np_statuses_cannot_be_unconditional(self) -> None:
        for cond_type in (
            "KNOWN_CONDITIONAL_ON_P_NEQ_NP",
            "KNOWN_CONDITIONAL_ON_ETH",
            "KNOWN_CONDITIONAL_ON_SETH",
            "KNOWN_CONDITIONAL_ON_NP_NOT_IN_PPOLY",
        ):
            with self.subTest(cond_type=cond_type):
                with self.assertRaises(ConditionalToUnconditionalPromotionError):
                    self.firewall.verify_negative_controls(
                        "Conditional complexity bound.",
                        claim_type=cond_type,
                        target_status=NodeStatus.VERIFIED,
                    )
                self.firewall.verify_negative_controls(
                    "Conditional complexity bound.",
                    claim_type=cond_type,
                    target_status=NodeStatus.PARTIAL_RESULT,
                )

    def test_implicit_p_vs_np_circular_assumption_blocked(self) -> None:
        self.spec_graph.add_speculation(
            node_id="SPEC_CIRC_PVSNP",
            statement="Assume P != NP so 3-SAT has no polynomial algorithm.",
        )
        with self.assertRaises(ImplicitPvsNPAssumptionError):
            self.firewall.promote_to_proof(
                "SPEC_CIRC_PVSNP",
                oracle_artifact_hash="hash_circ",
                verification_scope="SYMBOLIC_IDENTITY",
            )

    def test_claim_schema_blocks_unconditional_p_vs_np(self) -> None:
        with self.assertRaises(ValidationError):
            Claim(
                claim_id="CLM_BAD_PVSNP",
                type="LEMMA",
                statement="Therefore P != NP is proven.",
                definition_hash="abc123",
            )
        c_cond = Claim(
            claim_id="CLM_COND_PVSNP",
            type="KNOWN_CONDITIONAL_ON_P_NEQ_NP",
            statement="If P != NP is assumed then one-way functions exist.",
            definition_hash="abc123",
        )
        self.assertEqual(c_cond.type, "KNOWN_CONDITIONAL_ON_P_NEQ_NP")

    def test_complexity_barrier_validator_and_delegation(self) -> None:
        bad1 = validate_complexity_barrier_convention("2-SAT is NP-complete.", "COOK_LEVIN_NP_COMPLETENESS")
        self.assertFalse(bad1["valid"])
        bad2 = validate_complexity_barrier_convention("PARITY is in AC^0.", "SMOLENSKY_AC0_POLYNOMIAL_METHOD")
        self.assertFalse(bad2["valid"])
        bad3 = validate_pde_convention("XOR-SAT is NP-complete.", "COOK_LEVIN_NP_COMPLETENESS")
        self.assertFalse(bad3["valid"])
        good = validate_pde_convention("2-SAT is NL-complete and in P.", "COOK_LEVIN_NP_COMPLETENESS")
        self.assertTrue(good["valid"])


if __name__ == "__main__":
    unittest.main()
