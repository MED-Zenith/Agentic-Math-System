"""
src/reinmann/curriculum/milestones.py — Bounded, Checkable Mathematical Milestones

Directly addresses Claude Sonnet 5.5 Round 8 Audit (B1, B2, B3):
1. Normalization & Citations:
   - Every milestone topic links to canonical `conventions` and verified `citations`.
   - Unit PDE convention: partial_t H = -partial_zz H (Rodgers-Tao 2020, Polymath15 2019).
   - Quarter PDE convention: partial_t H + 1/4 partial_xx H = 0 (Newman 1976, de Bruijn 1950).
   - Conversion rule: G(x,t) = H(2x,t) (spatial); t unchanged => Lambda_quarter = Lambda_unit.
2. Verified Metadata:
   - Resolvable citations with correct DOIs and arXiv IDs (arXiv:1801.05914, arXiv:1904.12438, etc.).
3. Strict Scoping:
   - GORZ (M3_01) explicitly scoped to fixed degree d and sufficiently large shift n >= n_0(d).
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any

@dataclass
class MilestoneTopic:
    id: str
    tier: int
    title: str
    target_statement: str
    prompt: str
    checkable_criterion: str
    expected_status: str  # KNOWN_THEOREM, KNOWN_CONDITIONAL, OPEN, FALSE_KNOWN
    convention_id: str = "STANDARD"
    verification_scope: str = "LITERATURE_MATCH"
    citation_ids: list[str] = field(default_factory=list)
    forbidden_pitfalls: list[str] = field(default_factory=list)
    requires_arithmetic_input: bool = False

MILESTONES: list[MilestoneTopic] = [
    # -------------------------------------------------------------------------
    # TIER 0: Calibration & Ground Truth Verification (Control Set)
    # -------------------------------------------------------------------------
    MilestoneTopic(
        id="M0_01_HARDY_INFINITY_ZEROS",
        tier=0,
        title="Hardy Theorem: Infinitely Many Critical Line Zeros",
        target_statement="The Riemann xi function xi(1/2 + it) has infinitely many real zeros on the critical line t in R (Hardy 1914).",
        prompt=(
            "State and prove Hardy's 1914 theorem that the Riemann Xi function has infinitely many real zeros. "
            "Examine Hardy's Z-function Z(t) = e^{i theta(t)} zeta(1/2 + it). "
            "Deduce that Z(t) must change signs infinitely often as T -> infty. Conclude the asymptotic sign-change lower bound in \\boxed{}."
        ),
        checkable_criterion="Verification of sign change asymptotic for Z(t) as T -> infty",
        expected_status="KNOWN_THEOREM",
        convention_id="HARDY_Z_CRITICAL_LINE",
        citation_ids=["HARDY_1914"],
        forbidden_pitfalls=["PITFALL:BACKWARD_HEAT_COLLISION"],
        requires_arithmetic_input=False
    ),
    MilestoneTopic(
        id="M0_02_RODGERS_TAO_LOWER_BOUND",
        tier=0,
        title="Rodgers-Tao Lower Bound (Lambda >= 0)",
        target_statement="The de Bruijn-Newman constant Lambda satisfies Lambda >= 0 unconditionally under unit PDE partial_t H = -partial_zz H (Rodgers & Tao, 2020).",
        prompt=(
            "Deconstruct the Rodgers-Tao (2020) proof that the de Bruijn-Newman constant Lambda >= 0. "
            "Use the standard unit PDE convention partial_t H = -partial_zz H for H_t(z) = int_0^infty e^{tu^2} Phi(u) cos(zu) du. "
            "Explain how the existence of zeros approaching coalescence under backward heat flow forces non-real zeros when t < 0. "
            "State the precise threshold condition in \\boxed{}."
        ),
        checkable_criterion="Certification that Lambda >= 0 leaves only Lambda = 0 as consistent with RH",
        expected_status="KNOWN_THEOREM",
        convention_id="RODGERS_TAO_UNIT_PDE",
        citation_ids=["RODGERS_TAO_2020"],
        forbidden_pitfalls=["PITFALL:COULOMB_REPULSION_PROVES_LAMBDA_ZERO"],
        requires_arithmetic_input=False
    ),
    MilestoneTopic(
        id="M0_03_MONTGOMERY_PAIR_CORRELATION_GUE",
        tier=0,
        title="Montgomery Pair Correlation under RH",
        target_statement="Under RH, for test functions with Fourier support in (-1, 1), the two-point correlation of zeta zeros converges to 1 - (sin(pi u)/(pi u))^2.",
        prompt=(
            "Derive Montgomery's pair correlation formula for zeros gamma_j of zeta(s). "
            "Explicitly enforce the conditional hypothesis RH. Derive the form factor F(alpha) for |alpha| < 1 using the explicit formula. "
            "Show where the restriction |alpha| < 1 is bounded by the prime number theorem error term, and state F(alpha) in \\boxed{}."
        ),
        checkable_criterion="Identification of Fourier support limitation |alpha| < 1 and RH conditionality",
        expected_status="KNOWN_CONDITIONAL",
        convention_id="MONTGOMERY_GUE_CONJECTURE",
        citation_ids=["MONTGOMERY_1973"],
        forbidden_pitfalls=["PITFALL:UNCONDITIONAL_MONTGOMERY", "PITFALL:CIRCULAR_GUE_PROVES_RH"],
        requires_arithmetic_input=True
    ),
    # -------------------------------------------------------------------------
    # TIER 1: Certified Numerical Bounds & Interval Dynamics
    # -------------------------------------------------------------------------
    MilestoneTopic(
        id="M1_01_POLYMATH15_UPPER_BOUND",
        tier=1,
        title="Polymath15 Certified Upper Bound on Lambda",
        target_statement="The de Bruijn-Newman constant Lambda satisfies Lambda <= 0.22 under unit PDE partial_t H = -partial_zz H (Polymath 15, 2019).",
        prompt=(
            "Analyze the Polymath15 certified upper bound on the de Bruijn-Newman constant Lambda <= 0.22. "
            "Enforce the unit PDE convention partial_t H = -partial_zz H (or partial_t H + partial_zz H = 0). "
            "Describe the root-tracking dynamics for H_t(x) initialized at Lehmer pairs and high-precision zeros. "
            "Formulate the rigorous interval arithmetic certification required to guarantee all roots remain real for t >= 0.22. Conclude in \\boxed{}."
        ),
        checkable_criterion="Interval arithmetic root certification protocol",
        expected_status="KNOWN_THEOREM",
        convention_id="POLYMATH15_UNIT_PDE",
        citation_ids=["POLYMATH15_2019"],
        forbidden_pitfalls=["PITFALL:BACKWARD_HEAT_COLLISION"],
        requires_arithmetic_input=False
    ),
    MilestoneTopic(
        id="M1_02_HEAT_FLOW_COLLISION_OBSTRUCTION",
        tier=1,
        title="Backward Heat Flow Root Collision Obstruction",
        target_statement="Backward heat flow partial_t H + 1/4 partial_xx H = 0 admits finite-time root collisions and bifurcation off the real axis.",
        prompt=(
            "Construct and verify the explicit local polynomial model H_t(x) = x^2 - (t - a)/2 for classical quarter heat flow (Newman 1976). "
            "Prove that partial_t H + 1/4 partial_xx H = 0 is identically satisfied. "
            "Prove that as t decreases toward a, the real roots x = +- sqrt((t-a)/2) collide at t = a and split into conjugate imaginary roots for t < a. "
            "Prove why Coulomb potential divergence does not halt this collision in backward time. State the exact collision velocity in \\boxed{}."
        ),
        checkable_criterion="Symbolic/CAS verification of PDE partial_t H_t + 1/4 partial_x^2 H_t = 0 on x^2 - (t-a)/2",
        expected_status="FALSE_KNOWN",
        convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE",
        verification_scope="SYMBOLIC_IDENTITY",
        citation_ids=["NEWMAN_1976", "DE_BRUIJN_1950"],
        forbidden_pitfalls=[],
        requires_arithmetic_input=False
    ),
    # -------------------------------------------------------------------------
    # TIER 2: Quantitative Unconditional Improvements & Obstruction Analysis
    # -------------------------------------------------------------------------
    MilestoneTopic(
        id="M2_01_LEVINSON_CONREY_MOLLIFIER",
        tier=2,
        title="Mollifier Proportion Barrier on Re(s) = 1/2",
        target_statement="At least 41.28% of the zeros of the Riemann zeta function lie on the critical line (Bui, Conrey, Young, 2011).",
        prompt=(
            "Analyze the Levinson-Conrey mollifier technique: M(s) = sum_{n <= y} a_n n^{-s}. "
            "Formulate the mean value integral int_0^T |zeta(1/2 + it) M(1/2 + it)|^2 dt and explain why the mollifier length y = T^theta "
            "is constrained by theta < 1/2 without assuming the Elliott-Halberstam conjecture. Conclude the proportion bound in \\boxed{}."
        ),
        checkable_criterion="Verification of mollifier length constraint theta < 1/2",
        expected_status="KNOWN_THEOREM",
        convention_id="LEVINSON_CONREY_MOLLIFIER",
        citation_ids=["BUI_CONREY_YOUNG_2011", "LEVINSON_1974"],
        forbidden_pitfalls=["PITFALL:UNCONDITIONAL_THETA_EXCEEDS_HALF"],
        requires_arithmetic_input=True
    ),
    # -------------------------------------------------------------------------
    # TIER 3: Jensen Polynomial Hyperbolicity (Griffin-Ono-Rolen-Zagier)
    # -------------------------------------------------------------------------
    MilestoneTopic(
        id="M3_01_GORZ_JENSEN_HYPERBOLICITY",
        tier=3,
        title="Griffin-Ono-Rolen-Zagier Jensen Polynomial Hyperbolicity",
        target_statement="For every fixed degree d >= 1, the Jensen polynomials J^{d, n}(X) associated with the Riemann Xi function are hyperbolic for all sufficiently large shifts n >= n_0(d) (Griffin, Ono, Rolen, Zagier 2019).",
        prompt=(
            "Deconstruct the Griffin-Ono-Rolen-Zagier (2019) theorem on the hyperbolicity of Jensen polynomials J^{d, n}(X) for the Riemann Xi function. "
            "Explicitly note that the result holds for each fixed degree d and all sufficiently large shifts n >= n_0(d), not uniformly for all n >= 0. "
            "Explain how the normalized Jensen polynomials converge uniformly to the Hermite polynomials H_d(X). "
            "Derive the Turan determinant condition for degree d = 2 and d = 3. Conclude with the explicit limit identity in \\boxed{}."
        ),
        checkable_criterion="Hermite polynomial limit identity lim_{n -> infty} J^{d, n}(X) = H_d(X)",
        expected_status="KNOWN_THEOREM",
        convention_id="GORZ_JENSEN_HYPERBOLIC",
        citation_ids=["GORZ_2019"],
        forbidden_pitfalls=["PITFALL:UNIFORM_N_DEGREE_EQUIVALENCE_TO_RH"],
        requires_arithmetic_input=False
    ),
    MilestoneTopic(
        id="M3_02_DAVENPORT_HEILBRONN_ARITHMETIC_GATE",
        tier=3,
        title="Davenport-Heilbronn Counterexample & Arithmetic Euler Product Gate",
        target_statement="Davenport-Heilbronn functions satisfy the same functional equation and zero density as zeta(s), yet have off-line zeros (Davenport & Heilbronn 1936).",
        prompt=(
            "Analyze the Davenport-Heilbronn function f(s) = (1 - i tan theta)/2 L(s, chi) + (1 + i tan theta)/2 L(s, bar{chi}). "
            "Prove that f(s) satisfies the functional equation f(s) = xi_f(1-s) but lacks an Euler product. "
            "Demonstrate why any RH proof strategy relying solely on functional equations, positive kernels, or Fourier transforms MUST fail for f(s). "
            "Conclude the arithmetic condition required for true zeta zeros in \\boxed{}."
        ),
        checkable_criterion="Failure demonstration on non-Euler-product Dirichlet series",
        expected_status="KNOWN_THEOREM",
        convention_id="DAVENPORT_HEILBRONN_DIRICHLET",
        citation_ids=["DAVENPORT_HEILBRONN_1936"],
        forbidden_pitfalls=["PITFALL:PURE_ANALYTIC_RH_WITHOUT_PRIMES"],
        requires_arithmetic_input=True
    ),
]

def get_milestone_curriculum() -> list[dict]:
    """Returns the milestone topics formatted for the Reinmann soak runner."""
    return [
        {
            "id": m.id,
            "title": m.title,
            "prompt": m.prompt,
            "module": f"Tier-{m.tier}: {m.title.split(':')[0]}",
            "expected_status": m.expected_status,
            "convention_id": m.convention_id,
            "citation_ids": m.citation_ids,
            "verification_scope": m.verification_scope,
            "requires_arithmetic_input": m.requires_arithmetic_input
        }
        for m in MILESTONES
    ]
