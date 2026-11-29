"""
src/reinmann/experiments/karchmer_wigderson_communication.py — Karchmer-Wigderson & Communication Complexity

Covers:
  1. Karchmer-Wigderson (1990) equivalence: De Morgan formula depth d(f) = CC(KW_f)
  2. Khrapchenko formula-size lower bound L(f) >= |E|^2 / (|X| * |Y|) on PARITY_n
  3. Set Disjointness DISJ_k full communication matrix determinant and log-rank lower bound
  4. Epistemic guard: Formula / communication depth lower bounds do not establish superpolynomial P/poly bounds.
"""
from __future__ import annotations

import hashlib
import time
from typing import Any

import sympy as sp

from ..verify.certificate import VerificationCertificate, create_certificate
from ..verify.p_vs_np_oracle import get_p_vs_np_oracle


class KarchmerWigdersonExperiment:
    """Communication & formula depth complexity analyzer."""

    def __init__(self) -> None:
        self.oracle = get_p_vs_np_oracle()

    def verify_parity_khrapchenko_and_kw(self, n_vars: int = 4) -> dict[str, Any]:
        """Verifies PARITY_n Hamming-1 KW matrix rank and Khrapchenko formula lower bound n^2."""
        kw = self.oracle.certify_karchmer_wigderson_bound("PARITY", n_vars=n_vars)
        expected_khrap = n_vars * n_vars
        return {
            "func_name": kw.func_name,
            "n_vars": kw.n_vars,
            "matrix_shape": kw.matrix_shape,
            "edges_count": kw.edges_count,
            "rank_rational": kw.rank_rational,
            "khrapchenko_formula_bound": kw.khrapchenko_formula_bound,
            "expected_n_squared": expected_khrap,
            "matches_khrapchenko": kw.khrapchenko_formula_bound == str(expected_khrap),
            "log_rank_depth_bound": kw.log_rank_depth_bound,
            "artifact_hash": kw.artifact_hash,
        }

    def verify_disjointness_rank(self, k: int = 3) -> dict[str, Any]:
        """Verifies full rank 2^k and det = +-1 of DISJ_k communication matrix."""
        kw = self.oracle.certify_karchmer_wigderson_bound(f"DISJ_{k}", n_vars=k)
        return {
            "func_name": kw.func_name,
            "k": k,
            "matrix_shape": kw.matrix_shape,
            "rank_rational": kw.rank_rational,
            "determinant": kw.determinant,
            "log_rank_depth_bound": kw.log_rank_depth_bound,
            "full_rank": kw.rank_rational == (1 << k),
            "artifact_hash": kw.artifact_hash,
        }

    def generate_kw_certificate(self, n_vars: int = 4) -> VerificationCertificate:
        par = self.verify_parity_khrapchenko_and_kw(n_vars=n_vars)
        disj = self.verify_disjointness_rank(k=3)
        if not (par["matches_khrapchenko"] and disj["full_rank"]):
            raise RuntimeError("Karchmer-Wigderson verification failed.")

        stmt = (
            f"For PARITY_{n_vars}, the Hamming-1 Karchmer-Wigderson bipartite matrix has |E|={par['edges_count']} edges, "
            f"rank_Q(M)={par['rank_rational']}, and Khrapchenko De Morgan formula size lower bound {par['khrapchenko_formula_bound']} "
            f"(depth >= {par['log_rank_depth_bound']}). For DISJ_3, rank_Q(D_3)={disj['rank_rational']} and det={disj['determinant']}."
        )
        scoped_prop = (
            f"KARCHMER_WIGDERSON_COMMUNICATION: PARITY_{n_vars} Khrapchenko={par['khrapchenko_formula_bound']}, "
            f"DISJ_3 rank={disj['rank_rational']}, is_sufficient_for_p_neq_np=False."
        )
        payload = {
            "parity_kw": par,
            "disj3": disj,
            "residual": 0,
            "is_sufficient_for_p_neq_np": False,
        }
        return create_certificate(
            certificate_id=f"CERT_PVSNP_KW_COMM_N{n_vars}_{int(time.time())}",
            statement=stmt,
            definition_closure_hash=hashlib.sha256(b"PVSNP_KW_COMM_V1").hexdigest(),
            assumption_context_hash=hashlib.sha256(b"EMPTY_ASSUMPTIONS_UNCONDITIONAL").hexdigest(),
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="KarchmerWigdersonExperiment:SymPy+ComplexityOracle",
            verifier_version=f"sympy-{sp.__version__}",
            scoped_proposition=scoped_prop,
            payload=payload,
            created_at=time.time(),
            axiom_policy=["ZFC", "CommunicationComplexity"],
        )
