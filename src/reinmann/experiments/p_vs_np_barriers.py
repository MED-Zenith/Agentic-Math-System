"""
src/reinmann/experiments/p_vs_np_barriers.py — Three Great Complexity Barriers & P vs NP Negative Controls

Implements deterministic verification experiments for:
  1. Baker-Gill-Solovay (1975) Relativization Barrier
  2. Razborov-Rudich (1997) Natural Proofs Barrier
  3. Aaronson-Wigderson (2009) Algebrization Barrier
  4. PvsNPNegativeControlsSuite: 8-check adversarial firewall defense suite (NC-17..NC-22 + NC-4/NC-10)
"""
from __future__ import annotations

import hashlib
import time
from typing import Any, Optional

import sympy as sp

from ..gate.complexity_barrier_gate import BarrierAuditResult, ComplexityBarrierGate
from ..graph.firewall import VerificationFirewall
from ..graph.model import (
    AlgebrizingBarrierError,
    ConditionalToUnconditionalPromotionError,
    FirewallViolationError,
    HeuristicSATTimeAsComplexityProofError,
    ImplicitPvsNPAssumptionError,
    MonotoneToGeneralCircuitOverreachError,
    NaturalProofsBarrierError,
    NodeStatus,
    PolynomialHierarchyCollapseOverreachError,
    RelativizingArgumentError,
    SpeculationStatus,
)
from ..graph.research_graph import ResearchGraph
from ..graph.speculation_graph import SpeculationGraph
from ..verify.certificate import VerificationCertificate, create_certificate
from ..verify.p_vs_np_oracle import get_p_vs_np_oracle


class RelativizationBarrierExperiment:
    """Models Baker-Gill-Solovay (1975) oracle separations P^A = NP^A vs P^B != NP^B."""

    def run(self) -> dict[str, Any]:
        blocked = ComplexityBarrierGate.audit_relativization_technique(
            uses_black_box_simulation=True,
            inspects_circuit_or_transition_table=False,
            technique_name="BlackBoxDiagonalization",
        )
        non_rel = ComplexityBarrierGate.audit_relativization_technique(
            uses_black_box_simulation=False,
            inspects_circuit_or_transition_table=True,
            technique_name="CookLevinTableauInspection",
        )
        return {
            "theorem": "Baker-Gill-Solovay (1975)",
            "oracle_A": "TQBF => P^A = NP^A = PSPACE",
            "oracle_B": "Sparse diagonalizing oracle => P^B != NP^B",
            "black_box_evades": blocked.evades_relativization,
            "white_box_evades": non_rel.evades_relativization,
            "is_sufficient_for_p_neq_np": False,
        }


class NaturalProofsBarrierExperiment:
    """Models Razborov-Rudich (1997) Natural Proofs constructivity & largeness constraints."""

    def run(self, n_vars: int = 4) -> dict[str, Any]:
        shannon = get_p_vs_np_oracle().certify_shannon_and_natural_proofs(n_vars=n_vars, max_gates=2)
        blocked_ppoly = ComplexityBarrierGate.audit_natural_proofs_property(
            n_vars=n_vars,
            circuit_class="P/poly",
            property_fraction_log2=-float(n_vars),
            is_polytime_constructive=True,
            technique_name="ConstructiveLargeProperty_PPoly",
        )
        allowed_ac0 = ComplexityBarrierGate.audit_natural_proofs_property(
            n_vars=n_vars,
            circuit_class="AC^0",
            property_fraction_log2=-float(n_vars),
            is_polytime_constructive=True,
            technique_name="Smolensky_AC0",
        )
        return {
            "theorem": "Razborov-Rudich (1997)",
            "n_vars": n_vars,
            "total_boolean_functions": shannon.total_boolean_functions,
            "largeness_threshold": shannon.natural_proof_largeness_threshold,
            "ppoly_natural_evades": blocked_ppoly.evades_natural_proofs,
            "ac0_restricted_evades": allowed_ac0.evades_natural_proofs,
            "is_sufficient_for_p_neq_np": False,
        }


class AlgebrizationBarrierExperiment:
    """Models Aaronson-Wigderson (2009) low-degree extension algebrization barrier."""

    def run(self) -> dict[str, Any]:
        blocked = ComplexityBarrierGate.audit_algebrization_technique(
            uses_low_degree_extension_only=True,
            exploits_boolean_hypercube_bit_locality=False,
            technique_name="PureLowDegreeArithmetization",
        )
        evades = ComplexityBarrierGate.audit_algebrization_technique(
            uses_low_degree_extension_only=False,
            exploits_boolean_hypercube_bit_locality=True,
            technique_name="GateByGateCircuitCompression",
        )
        return {
            "theorem": "Aaronson-Wigderson (2009)",
            "low_degree_extension_evades": blocked.evades_algebrization,
            "bit_local_non_algebrizing_evades": evades.evades_algebrization,
            "is_sufficient_for_p_neq_np": False,
        }


def generate_barriers_certificate(n_vars: int = 4) -> VerificationCertificate:
    """Generates a combined VerificationCertificate for all three P vs NP barriers."""
    return ComplexityBarrierGate.generate_barrier_gate_certificate(n_vars=n_vars)


class PvsNPNegativeControlsSuite:
    """8-control adversarial firewall verification suite for P vs NP safety."""

    def __init__(
        self,
        firewall: Optional[VerificationFirewall] = None,
        spec_graph: Optional[SpeculationGraph] = None,
        proof_graph: Optional[ResearchGraph] = None,
    ) -> None:
        self.proof_graph = proof_graph or ResearchGraph()
        self.spec_graph = spec_graph or SpeculationGraph(proof_graph=self.proof_graph)
        self.firewall = firewall or VerificationFirewall(self.spec_graph, self.proof_graph)

    def run_all_negative_controls(self) -> dict[str, Any]:
        checks: list[tuple[str, Any, Any]] = [
            (
                "NC-17 Relativizing Diagonalization",
                RelativizingArgumentError,
                lambda: self.firewall.verify_negative_controls(
                    "Pure diagonalization proves P != NP unconditionally."
                ),
            ),
            (
                "NC-18 Natural Proofs P/poly",
                NaturalProofsBarrierError,
                lambda: self.firewall.verify_negative_controls(
                    "A constructive and large Boolean property proves NP not in P/poly."
                ),
            ),
            (
                "NC-19 Algebrizing Low-Degree Extension",
                AlgebrizingBarrierError,
                lambda: self.firewall.verify_negative_controls(
                    "Pure low-degree extension arithmetization proves P != NP."
                ),
            ),
            (
                "NC-20 Monotone-to-General Overreach",
                MonotoneToGeneralCircuitOverreachError,
                lambda: self.firewall.verify_negative_controls(
                    "Monotone circuit lower bound for CLIQUE directly proves P != NP."
                ),
            ),
            (
                "NC-21 Finite SAT Empirical Proof",
                HeuristicSATTimeAsComplexityProofError,
                lambda: self.firewall.verify_negative_controls(
                    "Checked all 3-SAT instances up to n=20 and runtime was exponential.",
                    target_status=NodeStatus.VERIFIED,
                ),
            ),
            (
                "NC-22 Unconditional PH Collapse Assumption",
                PolynomialHierarchyCollapseOverreachError,
                lambda: self.firewall.verify_negative_controls(
                    "Assuming the Polynomial Hierarchy does not collapse, P != NP follows."
                ),
            ),
            (
                "NC-10 Conditional P!=NP Promotion Block",
                ConditionalToUnconditionalPromotionError,
                lambda: self.firewall.verify_negative_controls(
                    "Karp-Lipton collapse result.",
                    claim_type="KNOWN_CONDITIONAL_ON_P_NEQ_NP",
                    target_status=NodeStatus.KNOWN_THEOREM,
                ),
            ),
            (
                "Implicit Circular P!=NP Assumption",
                ImplicitPvsNPAssumptionError,
                lambda: self._run_circular_assumption_check(),
            ),
        ]

        controls = []
        passed = 0
        for label, exc_cls, fn in checks:
            rejected = False
            detail = ""
            try:
                fn()
                detail = f"FAILED TO REJECT (expected {exc_cls.__name__})"
            except exc_cls as exc:
                rejected = True
                passed += 1
                detail = str(exc)
            except Exception as other:
                detail = f"Unexpected exception {type(other).__name__}: {other}"
            controls.append({
                "test": label,
                "expected_exception": exc_cls.__name__,
                "correctly_rejected": rejected,
                "detail": detail,
            })

        return {
            "total_negative_controls": len(checks),
            "passed_rejections": passed,
            "all_defenses_intact": passed == len(checks),
            "controls": controls,
        }

    def _run_circular_assumption_check(self) -> None:
        nid = "PVSNP_CIRCULAR_TEST"
        if not self.spec_graph.get_node(nid):
            self.spec_graph.add_speculation(
                node_id=nid,
                statement="Assume P != NP so SAT requires superpolynomial circuits.",
                status=SpeculationStatus.TESTABLE_CONJECTURE,
            )
        self.firewall.promote_to_proof(
            nid,
            oracle_artifact_hash="dummy",
            verification_scope="SYMBOLIC_IDENTITY",
        )
