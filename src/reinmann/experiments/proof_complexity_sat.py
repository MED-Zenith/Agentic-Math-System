"""
src/reinmann/experiments/proof_complexity_sat.py — Propositional Proof Complexity & SAT/Resolution Engine

Covers:
  1. Cook-Reckhow (1979): NP = coNP iff a polynomially bounded propositional proof system exists.
  2. Haken (1985) & Ben-Sasson-Wigderson (2001): Resolution width-size tradeoff on PHP_n^{n+1}.
  3. Constructive UNSAT refutation DAGs for PHP_2^3 and PHP_3^4 + SAT witness verification.
  4. Epistemic guard: Exponential bounds on Resolution do NOT establish NP != coNP or P != NP.
"""
from __future__ import annotations

import hashlib
import time
from typing import Any

import sympy as sp

from ..verify.certificate import VerificationCertificate, create_certificate
from ..verify.p_vs_np_oracle import get_p_vs_np_oracle


class ProofComplexitySATExperiment:
    """SAT & constructive Resolution proof-complexity analyzer."""

    def __init__(self) -> None:
        self.oracle = get_p_vs_np_oracle()

    def verify_pigeonhole_unsat(self, holes: int = 2) -> dict[str, Any]:
        """Constructively refutes PHP_{holes}^{holes+1} via Resolution and verifies counts."""
        pigeons = holes + 1
        spec = f"PHP_{holes}_{pigeons}"
        cert = self.oracle.certify_sat_and_resolution(spec)
        expected_vars = pigeons * holes
        expected_clauses = pigeons + holes * (pigeons * (pigeons - 1) // 2)
        return {
            "instance_name": cert.instance_name,
            "n_vars": cert.n_vars,
            "num_clauses": cert.num_clauses,
            "expected_vars": expected_vars,
            "expected_clauses": expected_clauses,
            "counts_exact": cert.n_vars == expected_vars and cert.num_clauses == expected_clauses,
            "is_satisfiable": cert.is_satisfiable,
            "resolution_refuted": cert.resolution_refuted,
            "refutation_steps_count": cert.refutation_steps_count,
            "initial_max_width": cert.initial_max_width,
            "refutation_max_width": cert.refutation_max_width,
            "artifact_hash": cert.artifact_hash,
            "applies_to_all_proof_systems": False,  # Resolution != Extended Frege / NP != coNP
        }

    def verify_sat_witness(self) -> dict[str, Any]:
        cert = self.oracle.certify_sat_and_resolution("3SAT_SAT_WITNESS")
        return {
            "instance_name": cert.instance_name,
            "is_satisfiable": cert.is_satisfiable,
            "unsatisfied_clauses": cert.unsatisfied_clauses,
            "verified_assignment": cert.verified_assignment,
            "artifact_hash": cert.artifact_hash,
        }

    def generate_resolution_certificate(self, holes: int = 2) -> VerificationCertificate:
        php = self.verify_pigeonhole_unsat(holes=holes)
        sat_w = self.verify_sat_witness()
        if not (php["counts_exact"] and not php["is_satisfiable"] and php["resolution_refuted"] and sat_w["is_satisfiable"]):
            raise RuntimeError("Proof complexity PHP/SAT verification failed.")

        stmt = (
            f"Constructive Resolution refutes {php['instance_name']} ({php['n_vars']} variables, {php['num_clauses']} clauses, "
            f"initial width {php['initial_max_width']}) in {php['refutation_steps_count']} verified steps "
            f"(proof width {php['refutation_max_width']}). Epistemic guard: Resolution bounds do not separate NP from coNP."
        )
        scoped_prop = (
            f"BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH: {php['instance_name']} UNSAT refuted ({php['refutation_steps_count']} steps), "
            f"applies_to_all_proof_systems=False, is_sufficient_for_p_neq_np=False."
        )
        payload = {
            "php": php,
            "sat_witness": sat_w,
            "residual": 0,
            "is_sufficient_for_p_neq_np": False,
        }
        return create_certificate(
            certificate_id=f"CERT_PVSNP_RESOLUTION_{php['instance_name']}_{int(time.time())}",
            statement=stmt,
            definition_closure_hash=hashlib.sha256(b"PVSNP_RESOLUTION_PHP_V1").hexdigest(),
            assumption_context_hash=hashlib.sha256(b"EMPTY_ASSUMPTIONS_UNCONDITIONAL").hexdigest(),
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="ProofComplexitySATExperiment:DPLL+ResolutionDAG",
            verifier_version=f"sympy-{sp.__version__}",
            scoped_proposition=scoped_prop,
            payload=payload,
            created_at=time.time(),
            axiom_policy=["ZFC", "PropositionalProofComplexity"],
        )
