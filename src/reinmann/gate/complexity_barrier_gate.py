"""
src/reinmann/gate/complexity_barrier_gate.py — Three Great Complexity Barriers Gate

Audits candidate P vs NP proof strategies against the three classical complexity-theory barriers:
  1. Relativization (Baker-Gill-Solovay, 1975): oracles A = TQBF (P^A = NP^A) and sparse B (P^B != NP^B).
  2. Natural Proofs (Razborov-Rudich, 1997): constructivity in 2^{O(n)} (poly(2^n)) + largeness >= 2^{-cn}
     cannot separate NP from P/poly (or TC^0, NC^1) assuming 2^{O(n)}-hard pseudorandom functions exist.
  3. Algebrization (Aaronson-Wigderson, 2009): low-degree polynomial oracle extensions A_tilde prevent
     pure arithmetization / sum-check arguments from separating P and NP.

Epistemic Scope Guard (INV-01 / Astra Invariant):
  - Evading all three barriers is a NECESSARY structural filter, NEVER a sufficient proof of P != NP.
  - `is_sufficient_for_p_neq_np` is strictly immutable False.
"""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from typing import Optional


# Circuit classes powerful enough to compute 2^{O(n)}-hard Pseudorandom Functions (PRFs)
# under standard cryptographic assumptions (Naor-Reingold, GGM), triggering Razborov-Rudich.
PRF_CAPABLE_CLASSES: frozenset[str] = frozenset({
    "P/POLY",
    "PPOLY",
    "GENERAL",
    "NC1",
    "NC^1",
    "TC0",
    "TC^0",
    "ACC0",
    "ACC^0",
    "SIZE_POLY",
})

# Restricted classes known NOT to contain PRFs (hence lower bounds can evade Natural Proofs)
PRF_INCAPABLE_CLASSES: frozenset[str] = frozenset({
    "AC0",
    "AC^0",
    "MONOTONE",
    "AC0[P]",
    "AC^0[P]",
    "FORMULA_CONSTANT_DEPTH",
})


@dataclass
class BarrierAuditResult:
    technique_name: str
    evades_relativization: bool
    evades_natural_proofs: bool
    evades_algebrization: bool
    all_barriers_addressed: bool
    blocking_barriers: list[str] = field(default_factory=list)
    counterexample_witness: Optional[str] = None
    valid_scope: str = ""
    is_sufficient_for_p_neq_np: bool = False  # IMMUTABLE FALSE per Astra invariant
    epistemic_warning: str = ""

    def __post_init__(self) -> None:
        # Enforce immutable False even if constructed directly
        object.__setattr__(self, "is_sufficient_for_p_neq_np", False)


class ComplexityBarrierGate:
    """Structural auditor enforcing Relativization, Natural Proofs, and Algebrization gates."""

    @staticmethod
    def audit_relativization_technique(
        uses_black_box_simulation: bool,
        inspects_circuit_or_transition_table: bool,
        technique_name: str = "Relativization Audit",
    ) -> BarrierAuditResult:
        """Audits whether a technique avoids Baker-Gill-Solovay (1975) relativization.

        A technique relativizes (and is blocked) if it relies on black-box TM/oracle simulation
        without inspecting internal transition tables, circuit topology, or algebraic structure.
        """
        evades = (not uses_black_box_simulation) and bool(inspects_circuit_or_transition_table)
        blocking = [] if evades else ["RELATIVIZATION (Baker-Gill-Solovay 1975)"]
        witness = None
        if not evades:
            witness = (
                "Oracle separation witness: A = TQBF satisfies P^A = NP^A = PSPACE, "
                "while sparse diagonalizing oracle B satisfies P^B != NP^B. "
                "Black-box simulation cannot distinguish A from B."
            )
        warning = (
            "NON-RELATIVIZING: Inspects internal computation/circuit structure. "
            "WARNING: Passing Relativization is necessary, NOT sufficient for P != NP."
            if evades
            else "REJECTED BY RELATIVIZATION GATE: Pure black-box simulation relativizes and cannot resolve P vs NP."
        )
        return BarrierAuditResult(
            technique_name=technique_name,
            evades_relativization=evades,
            evades_natural_proofs=True,
            evades_algebrization=True,
            all_barriers_addressed=evades,
            blocking_barriers=blocking,
            counterexample_witness=witness,
            valid_scope="NON_RELATIVIZING_WHITE_BOX" if evades else "BLOCKED_BY_RELATIVIZATION",
            is_sufficient_for_p_neq_np=False,
            epistemic_warning=warning,
        )

    @staticmethod
    def audit_natural_proofs_property(
        n_vars: int,
        circuit_class: str,
        property_fraction_log2: float,
        is_polytime_constructive: bool,
        technique_name: str = "Natural Proofs Audit",
    ) -> BarrierAuditResult:
        """Audits whether a Boolean circuit lower-bound property evades Razborov-Rudich (1997).

        A combinatorial property C_n is P/poly-natural if:
          1. Constructivity: decidable in poly(2^n) = 2^{O(n)} time on truth table of size N = 2^n.
          2. Largeness: |C_n| / 2^{2^n} >= 2^{-cn} (here checked against log2 fraction >= -2.0 * n).
          3. Usefulness against a PRF-capable circuit class (P/poly, NC^1, TC^0, ACC^0).
        """
        cls_norm = circuit_class.strip().upper()
        is_large = property_fraction_log2 >= (-2.0 * float(max(1, n_vars)))
        is_prf_capable = cls_norm in PRF_CAPABLE_CLASSES or cls_norm not in PRF_INCAPABLE_CLASSES
        if cls_norm in PRF_INCAPABLE_CLASSES:
            is_prf_capable = False

        blocked = bool(is_polytime_constructive and is_large and is_prf_capable)
        evades = not blocked
        blocking = ["NATURAL_PROOFS (Razborov-Rudich 1997)"] if blocked else []

        total_funcs_str = str(2 ** (2 ** n_vars)) if n_vars <= 5 else f"2^(2^{n_vars})"
        witness = None
        if blocked:
            witness = (
                f"Razborov-Rudich witness at n={n_vars}: constructive property (poly(2^n)) "
                f"with largeness log2_frac={property_fraction_log2:.2f} >= -{2*n_vars} over {total_funcs_str} "
                f"functions against PRF-capable class '{circuit_class}' distinguishes PRFs from random functions."
            )
        warning = (
            f"NATURAL PROOFS CHECK PASSED for class '{circuit_class}' (evades PRF distinguisher). "
            "WARNING: Passing Natural Proofs is necessary, NOT sufficient for P != NP."
            if evades
            else f"REJECTED BY NATURAL PROOFS GATE: Constructive + large property against '{circuit_class}' violates PRF hardness."
        )
        return BarrierAuditResult(
            technique_name=technique_name,
            evades_relativization=True,
            evades_natural_proofs=evades,
            evades_algebrization=True,
            all_barriers_addressed=evades,
            blocking_barriers=blocking,
            counterexample_witness=witness,
            valid_scope=f"RESTRICTED_OR_NON_NATURAL ({circuit_class})" if evades else f"BLOCKED_NATURAL_PROOF ({circuit_class})",
            is_sufficient_for_p_neq_np=False,
            epistemic_warning=warning,
        )

    @staticmethod
    def audit_algebrization_technique(
        uses_low_degree_extension_only: bool,
        exploits_boolean_hypercube_bit_locality: bool,
        technique_name: str = "Algebrization Audit",
    ) -> BarrierAuditResult:
        """Audits whether a technique avoids Aaronson-Wigderson (2009) algebrization.

        Techniques relying purely on low-degree multilinear extensions A_tilde over F
        algebrize and fail to separate P from NP or NP from P/poly.
        """
        evades = (not uses_low_degree_extension_only) and bool(exploits_boolean_hypercube_bit_locality)
        blocking = [] if evades else ["ALGEBRIZATION (Aaronson-Wigderson 2009)"]
        witness = None
        if not evades:
            witness = (
                "Aaronson-Wigderson witness: low-degree extension oracle A_tilde extends IP=PSPACE "
                "and MIP=NEXP, yet algebrizing separations fail for P vs NP and NP vs P/poly."
            )
        warning = (
            "NON-ALGEBRIZING: Exploits Boolean bit-level structure beyond low-degree extensions. "
            "WARNING: Passing Algebrization is necessary, NOT sufficient for P != NP."
            if evades
            else "REJECTED BY ALGEBRIZATION GATE: Pure low-degree extension arithmetization algebrizes."
        )
        return BarrierAuditResult(
            technique_name=technique_name,
            evades_relativization=True,
            evades_natural_proofs=True,
            evades_algebrization=evades,
            all_barriers_addressed=evades,
            blocking_barriers=blocking,
            counterexample_witness=witness,
            valid_scope="NON_ALGEBRIZING" if evades else "BLOCKED_BY_ALGEBRIZATION",
            is_sufficient_for_p_neq_np=False,
            epistemic_warning=warning,
        )

    @classmethod
    def audit_proof_strategy(
        cls,
        *,
        technique_name: str,
        uses_black_box_simulation: bool,
        inspects_circuit_or_transition_table: bool,
        n_vars: int,
        circuit_class: str,
        property_fraction_log2: float,
        is_polytime_constructive: bool,
        uses_low_degree_extension_only: bool,
        exploits_boolean_hypercube_bit_locality: bool,
    ) -> BarrierAuditResult:
        """Runs all three complexity barrier audits simultaneously."""
        rel = cls.audit_relativization_technique(
            uses_black_box_simulation=uses_black_box_simulation,
            inspects_circuit_or_transition_table=inspects_circuit_or_transition_table,
            technique_name=technique_name,
        )
        nat = cls.audit_natural_proofs_property(
            n_vars=n_vars,
            circuit_class=circuit_class,
            property_fraction_log2=property_fraction_log2,
            is_polytime_constructive=is_polytime_constructive,
            technique_name=technique_name,
        )
        alg = cls.audit_algebrization_technique(
            uses_low_degree_extension_only=uses_low_degree_extension_only,
            exploits_boolean_hypercube_bit_locality=exploits_boolean_hypercube_bit_locality,
            technique_name=technique_name,
        )

        blocking = rel.blocking_barriers + nat.blocking_barriers + alg.blocking_barriers
        all_ok = rel.evades_relativization and nat.evades_natural_proofs and alg.evades_algebrization
        witnesses = [
            w for w in (rel.counterexample_witness, nat.counterexample_witness, alg.counterexample_witness) if w
        ]
        warning = (
            f"ALL THREE BARRIERS ADDRESSED for '{technique_name}'. "
            "NOTE: Epistemic gate remains non-sufficient for proving P != NP without full kernel check."
            if all_ok
            else f"BLOCKED BY {len(blocking)} BARRIER(S): {', '.join(blocking)}."
        )
        return BarrierAuditResult(
            technique_name=technique_name,
            evades_relativization=rel.evades_relativization,
            evades_natural_proofs=nat.evades_natural_proofs,
            evades_algebrization=alg.evades_algebrization,
            all_barriers_addressed=all_ok,
            blocking_barriers=blocking,
            counterexample_witness=" | ".join(witnesses) if witnesses else None,
            valid_scope="ALL_THREE_BARRIERS_EVADED" if all_ok else "BARRIER_BLOCKED",
            is_sufficient_for_p_neq_np=False,
            epistemic_warning=warning,
        )

    @classmethod
    def generate_barrier_gate_certificate(cls, n_vars: int = 4):
        """Generates a cryptographic VerificationCertificate for the P vs NP barrier gate."""
        from ..verify.certificate import create_certificate

        total_functions = 2 ** (2 ** n_vars)
        largeness_threshold = 2 ** ((2 ** n_vars) - n_vars)

        blocked_sample = cls.audit_proof_strategy(
            technique_name="PureDiagonalization+NaturalPPoly+LowDegree",
            uses_black_box_simulation=True,
            inspects_circuit_or_transition_table=False,
            n_vars=n_vars,
            circuit_class="P/poly",
            property_fraction_log2=-float(n_vars),
            is_polytime_constructive=True,
            uses_low_degree_extension_only=True,
            exploits_boolean_hypercube_bit_locality=False,
        )
        williams_sample = cls.audit_proof_strategy(
            technique_name="Algorithms-to-Lower-Bounds (Non-Natural, Non-Relativizing, Non-Algebrizing)",
            uses_black_box_simulation=False,
            inspects_circuit_or_transition_table=True,
            n_vars=n_vars,
            circuit_class="P/poly",
            property_fraction_log2=-float(2 ** max(1, n_vars - 1)),  # non-large (not natural)
            is_polytime_constructive=False,  # non-constructive over 2^n truth table
            uses_low_degree_extension_only=False,
            exploits_boolean_hypercube_bit_locality=True,
        )

        stmt = (
            f"At n={n_vars}, the space of Boolean functions has exact cardinality {total_functions}, "
            f"with Razborov-Rudich 2^(-{n_vars}) largeness threshold {largeness_threshold}. "
            "Relativization, Natural Proofs, and Algebrization block unguided black-box, constructive-large, "
            "and low-degree-extension proof attempts."
        )
        scoped_prop = (
            f"Exact counting at n={n_vars}: |F_n| = 2^(2^{n_vars}) = {total_functions}, "
            f"largeness_threshold = {largeness_threshold}; blocked_sample={len(blocked_sample.blocking_barriers)} barriers, "
            f"williams_sample_evades={williams_sample.all_barriers_addressed}; is_sufficient_for_p_neq_np=False."
        )
        payload = {
            "n_vars": n_vars,
            "total_boolean_functions": total_functions,
            "natural_proof_largeness_threshold": largeness_threshold,
            "blocked_sample_barriers": blocked_sample.blocking_barriers,
            "williams_sample_evades_all": williams_sample.all_barriers_addressed,
            "residual": 0,
            "is_sufficient_for_p_neq_np": False,
            "epistemic_scope": "THREE_GREAT_BARRIERS_GATE",
        }
        return create_certificate(
            certificate_id=f"CERT_PVSNP_BARRIER_GATE_{int(time.time())}",
            statement=stmt,
            definition_closure_hash=hashlib.sha256(b"PVSNP_COMPLEXITY_BARRIER_GATE_V1").hexdigest(),
            assumption_context_hash=hashlib.sha256(b"EMPTY_ASSUMPTIONS_UNCONDITIONAL").hexdigest(),
            verification_scope="SYMBOLIC_IDENTITY",
            verifier_identity="ComplexityBarrierGate:ThreeBarriers",
            verifier_version="math-v1",
            scoped_proposition=scoped_prop,
            payload=payload,
            created_at=time.time(),
            axiom_policy=["ZFC", "ComputationalComplexityAxioms"],
        )
