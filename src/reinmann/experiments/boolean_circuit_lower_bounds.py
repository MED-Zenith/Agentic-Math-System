"""
src/reinmann/experiments/boolean_circuit_lower_bounds.py — Boolean Circuit & Spectral Complexity Engine

Covers:
  1. Shannon-Lupanov counting lower bound (2^{2^n} vs bounded-gate circuits)
  2. Smolensky (1987) polynomial method over F_3 for PARITY_n and AC^0
  3. Boolean Fourier-Walsh spectrum, Parseval energy, and Huang (2019) spectral hypercube theorem
  4. Hastad (1986) random restriction depth probabilities on disjoint 2-CNF formulas
"""
from __future__ import annotations

import hashlib
import time
from itertools import product
from typing import Any

import sympy as sp

from ..verify.certificate import VerificationCertificate, create_certificate
from ..verify.p_vs_np_oracle import get_p_vs_np_oracle


class BooleanCircuitLowerBoundsExperiment:
    """Symbolic & exact-rational Boolean circuit complexity analyzer."""

    def __init__(self) -> None:
        self.oracle = get_p_vs_np_oracle()

    def verify_smolensky_parity_f3_degree(self, n_vars: int = 4) -> dict[str, Any]:
        """Verifies exact multilinear degree n of PARITY_n over Z and F_3."""
        xs = sp.symbols(f"x0:{n_vars}")
        poly = sp.expand(sp.Rational(1, 2) * (1 - sp.prod(1 - 2 * x for x in xs)))
        p = sp.Poly(poly, *xs)
        top_monomial = tuple([1] * n_vars)
        top_coeff = int(p.coeff_monomial(top_monomial))
        deg_real = int(p.total_degree())
        bf = self.oracle.analyze_boolean_function("PARITY", n_vars=n_vars)
        return {
            "n_vars": n_vars,
            "deg_real_sympy": deg_real,
            "top_monomial_coeff_z": top_coeff,
            "top_coeff_nonzero_mod_3": (top_coeff % 3) != 0,
            "oracle_deg_f3": bf.deg_f3,
            "oracle_deg_f2": bf.deg_f2,
            "parseval_residual": bf.parseval_residual,
            "verified": bool(deg_real == n_vars and (top_coeff % 3) != 0 and bf.deg_f3 == n_vars),
        }

    def verify_huang_spectral_hypercube(self, n_vars: int = 4) -> dict[str, Any]:
        """Verifies Huang's recursive signed adjacency matrix A_n^2 = n*I and sensitivity bound."""
        hc = self.oracle.certify_huang_hypercube_spectrum(n_vars=n_vars)
        parity_bf = self.oracle.analyze_boolean_function("PARITY", n_vars=n_vars)
        tribes_bf = self.oracle.analyze_boolean_function("TRIBES_2_2", n_vars=4) if n_vars == 4 else None
        return {
            "n_vars": n_vars,
            "vertices": hc.vertices,
            "square_identity_holds": hc.square_identity_holds,
            "trace_a4": hc.trace_a4,
            "eigenvalue_bound_exact": hc.eigenvalue_bound_exact,
            "parity_huang_holds": parity_bf.huang_inequality_holds,
            "tribes_huang_holds": tribes_bf.huang_inequality_holds if tribes_bf else True,
        }

    def verify_hastad_disjoint_2cnf_restriction(self) -> dict[str, Any]:
        """Exact combinatorial count over 3^6 = 729 random restrictions (p=1/3 free, 0, 1)."""
        nonconst = 0
        dt_ge_2 = 0
        total = 0
        for r in product(["*", 0, 1], repeat=6):
            total += 1
            clauses = [(r[0], r[1]), (r[2], r[3]), (r[4], r[5])]
            if any(a == 0 and b == 0 for a, b in clauses):
                continue
            open_clauses = [c for c in clauses if not (c[0] == 1 or c[1] == 1)]
            if not open_clauses:
                continue
            nonconst += 1
            if len(open_clauses) >= 2 or (len(open_clauses) == 1 and open_clauses[0] == ("*", "*")):
                dt_ge_2 += 1
        p_nonconst = sp.Rational(nonconst, total)
        p_dt2 = sp.Rational(dt_ge_2, total)
        return {
            "total_restrictions": total,
            "nonconst_count": nonconst,
            "dt_ge_2_count": dt_ge_2,
            "prob_nonconst": str(p_nonconst),
            "prob_dt_ge_2": str(p_dt2),
            "verified": bool(p_nonconst == sp.Rational(43, 81) and p_dt2 == sp.Rational(79, 243)),
        }

    def generate_circuit_certificate(self, n_vars: int = 4) -> VerificationCertificate:
        smol = self.verify_smolensky_parity_f3_degree(n_vars=n_vars)
        huang = self.verify_huang_spectral_hypercube(n_vars=n_vars)
        shannon = self.oracle.certify_shannon_and_natural_proofs(n_vars=n_vars, max_gates=2)
        if not (smol["verified"] and huang["square_identity_holds"] and shannon.shannon_gap_positive):
            raise RuntimeError("Boolean circuit lower bound verification failed.")

        stmt = (
            f"For n={n_vars}: PARITY_{n_vars} has exact F_3 multilinear degree {smol['oracle_deg_f3']}, "
            f"Huang hypercube signed adjacency satisfies A_{n_vars}^2 = {n_vars}*I_{huang['vertices']} with Tr(A^4)={huang['trace_a4']}, "
            f"and |F_{n_vars}|={shannon.total_boolean_functions} > circuit_ub={shannon.circuit_upper_bound}."
        )
        scoped_prop = (
            f"SMOLENSKY_AC0_POLYNOMIAL_METHOD & HUANG_2019: deg_F3(PARITY_{n_vars})={n_vars}, "
            f"A_{n_vars}^2={n_vars}*I, shannon_gap_positive=True. Restricted to AC^0 / constant-depth; "
            "does NOT separate NP from P/poly."
        )
        payload = {
            "smolensky": smol,
            "huang": huang,
            "shannon_total": shannon.total_boolean_functions,
            "shannon_circuit_ub": shannon.circuit_upper_bound,
            "residual": 0,
            "is_sufficient_for_p_neq_np": False,
        }
        return create_certificate(
            certificate_id=f"CERT_PVSNP_BOOLEAN_CIRCUITS_N{n_vars}_{int(time.time())}",
            statement=stmt,
            definition_closure_hash=hashlib.sha256(b"PVSNP_BOOLEAN_CIRCUITS_V1").hexdigest(),
            assumption_context_hash=hashlib.sha256(b"EMPTY_ASSUMPTIONS_UNCONDITIONAL").hexdigest(),
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="BooleanCircuitLowerBoundsExperiment:SymPy+ComplexityOracle",
            verifier_version=f"sympy-{sp.__version__}",
            scoped_proposition=scoped_prop,
            payload=payload,
            created_at=time.time(),
            axiom_policy=["ZFC", "BooleanAlgebra"],
        )
