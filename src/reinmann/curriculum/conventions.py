"""
src/reinmann/curriculum/conventions.py — Canonical Mathematical Conventions Registry

Implements Sonnet 5.5 Round 8 Audit Directives (B1, B2):
- Explicitly documented PDE conventions and mathematical normalization standards.
- Exact sign and rescaling factor definitions:
  * Unit PDE: partial_t H_t = -partial_zz H_t (Rodgers-Tao 2020, Polymath15 2019)
  * Quarter PDE: partial_t H_t + 1/4 partial_xx H_t = 0 (Newman 1976, de Bruijn 1950)
  * Rescaling relation: if H satisfies the Unit PDE, G(x, t) = H(2x, t) satisfies the Quarter PDE (spatial rescaling, t unchanged).
    Therefore t is unchanged and Lambda_quarter = Lambda_unit (the earlier 4x time-rescaling claim is retracted).
"""
from __future__ import annotations
from dataclasses import dataclass

@dataclass(frozen=True)
class Convention:
    convention_id: str
    canonical_pde: str
    description: str
    source_citation_id: str

CANONICAL_CONVENTIONS: dict[str, Convention] = {
    "HARDY_Z_CRITICAL_LINE": Convention(
        convention_id="HARDY_Z_CRITICAL_LINE",
        canonical_pde="N/A",
        description="Hardy's Z-function Z(t) = exp(i theta(t)) zeta(1/2 + it) on the critical line.",
        source_citation_id="HARDY_1914"
    ),
    "RODGERS_TAO_UNIT_PDE": Convention(
        convention_id="RODGERS_TAO_UNIT_PDE",
        canonical_pde="partial_t H_t = -partial_zz H_t",
        description="Unit PDE convention for de Bruijn-Newman flow: partial_t H_t = -partial_zz H_t (Newman 1976 eq (1) p. 245; Rodgers-Tao 2020).",
        source_citation_id="NEWMAN_1976"
    ),
    "POLYMATH15_UNIT_PDE": Convention(
        convention_id="POLYMATH15_UNIT_PDE",
        canonical_pde="partial_t H_t = -partial_zz H_t",
        description="Unit PDE convention for Polymath15 upper bound: Lambda <= 0.22 (Polymath15 2019).",
        source_citation_id="POLYMATH15_2019"
    ),
    "DE_BRUIJN_NEWMAN_QUARTER_PDE": Convention(
        convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE",
        canonical_pde="partial_t H_t + 1/4 partial_xx H_t = 0",
        description="Quarter-PDE form d_t G = -(1/4) d_xx G obtained from the unit PDE d_t H = -d_zz H by the SPATIAL rescaling G(x,t) = H(2x,t) (so zeros of H_0 at z = 2*gamma appear at x = gamma, matching Xi(1/2 + ix)); time t is unchanged, hence Lambda is invariant (Lambda in [0, 0.22] in both forms). The earlier Lambda_q <= 0.88 / t_q = 4 t_u claim is retracted. (de Bruijn 1950, Csordas-Norfolk-Varga 1986.) Also used for the backward heat root collision witness H_t(x) = x^2 - (t-a)/2.",
        source_citation_id="DE_BRUIJN_1950"
    ),
    "MONTGOMERY_GUE_CONJECTURE": Convention(
        convention_id="MONTGOMERY_GUE_CONJECTURE",
        canonical_pde="N/A",
        description="Montgomery GUE pair correlation under conditional RH for |alpha| < 1.",
        source_citation_id="MONTGOMERY_1973"
    ),
    "LEVINSON_CONREY_MOLLIFIER": Convention(
        convention_id="LEVINSON_CONREY_MOLLIFIER",
        canonical_pde="N/A",
        description="Mollifier mean value evaluation with length theta < 1/2 without Elliott-Halberstam, superseded by Alpöge-Furman-Claude (2026) Weil rank-trace bound 67.25%.",
        source_citation_id="LEVINSON_1974"
    ),
    "GORZ_JENSEN_HYPERBOLIC": Convention(
        convention_id="GORZ_JENSEN_HYPERBOLIC",
        canonical_pde="N/A",
        description="Griffin-Ono-Rolen-Zagier (2019) Jensen polynomial hyperbolicity for fixed degree d and all large shifts n >= n_0(d).",
        source_citation_id="GORZ_2019"
    ),
    "DAVENPORT_HEILBRONN_DIRICHLET": Convention(
        convention_id="DAVENPORT_HEILBRONN_DIRICHLET",
        canonical_pde="N/A",
        description="Davenport-Heilbronn non-Euler-product counterexample with off-line zeros.",
        source_citation_id="DAVENPORT_HEILBRONN_1936"
    ),
    "STANDARD_ROBIN_CRITERION": Convention(
        convention_id="STANDARD_ROBIN_CRITERION",
        canonical_pde="N/A",
        description="Robin's criterion: sigma(n) < exp(gamma) * n * ln(ln(n)) for all n > 5040 is equivalent to RH.",
        source_citation_id="ROBIN_1984"
    ),
    "WEIL_HERMITIAN_RANK_TRACE_2026": Convention(
        convention_id="WEIL_HERMITIAN_RANK_TRACE_2026",
        canonical_pde="N/A",
        description=(
            "Alpöge-Furman-Claude (2026, arXiv:2608.13637) unconditional rank-trace inequality on finite Gabor compressions G_tilde = P + Q "
            "of Weil's Hermitian form: rank(P_1) >= 2*tr(P_1) + 4*tr(Q') - 4*b - ||P_1 + Q'||_HS^2, yielding "
            "N_0^s(T, 2T) >= (2 - c_MT^{-1} - o(1)) N(T, 2T) with 2 - c_MT^{-1} = 0.67250... and N_d >= 0.83625... N."
        ),
        source_citation_id="ALPOGE_FURMAN_CLAUDE_2026"
    ),
    "QUASI_RH_CUBIC_THETA_2026": Convention(
        convention_id="QUASI_RH_CUBIC_THETA_2026",
        canonical_pde="N/A",
        description=(
            "OpenAI / Baiying Liu (2026, arXiv:2610.12234) cubic-theta quasi-Riemann hypothesis zero-free half-plane Re(s) > B_new = (18*xi + 7)/(18*xi + 9) "
            "= 0.8749570194... < 7/8 = 0.875, where 1188*xi^3 - 2160*xi^2 + 171*xi + 190 = 0."
        ),
        source_citation_id="OPENAI_QRH_LIU_2026"
    ),
    # -------------------------------------------------------------------------
    # P vs NP & Computational Complexity Canonical Conventions
    # -------------------------------------------------------------------------
    "COOK_LEVIN_NP_COMPLETENESS": Convention(
        convention_id="COOK_LEVIN_NP_COMPLETENESS",
        canonical_pde="N/A",
        description="Polynomial-time many-one reducibility (<=_p) and NP-completeness of 3-SAT / CNF-SAT (Cook 1971, Karp 1972).",
        source_citation_id="COOK_1971"
    ),
    "BAKER_GILL_SOLOVAY_RELATIVIZATION": Convention(
        convention_id="BAKER_GILL_SOLOVAY_RELATIVIZATION",
        canonical_pde="N/A",
        description="Relativization barrier: oracles A, B exist with P^A = NP^A and P^B != NP^B; valid P vs NP separations must be non-relativizing.",
        source_citation_id="BAKER_GILL_SOLOVAY_1975"
    ),
    "RAZBOROV_RUDICH_NATURAL_PROOFS": Convention(
        convention_id="RAZBOROV_RUDICH_NATURAL_PROOFS",
        canonical_pde="N/A",
        description="Natural proofs barrier: properties with constructivity (2^{O(N)} on N=2^n) and largeness (>= 2^{-cn}) cannot separate NP from P/poly if PRFs exist.",
        source_citation_id="RAZBOROV_RUDICH_1997"
    ),
    "AARONSON_WIGDERSON_ALGEBRIZATION": Convention(
        convention_id="AARONSON_WIGDERSON_ALGEBRIZATION",
        canonical_pde="N/A",
        description="Algebrization barrier: low-degree polynomial extensions A_tilde over finite fields generalize oracle separation barriers.",
        source_citation_id="AARONSON_WIGDERSON_2009"
    ),
    "RAZBOROV_MONOTONE_CIRCUIT_LOWER_BOUND": Convention(
        convention_id="RAZBOROV_MONOTONE_CIRCUIT_LOWER_BOUND",
        canonical_pde="N/A",
        description="Monotone {AND, OR} circuit lower bounds via Sunflower Lemma approximation; Tardos (1988) shows exponential gap to general {AND, OR, NOT} circuits.",
        source_citation_id="RAZBOROV_1985"
    ),
    "SMOLENSKY_AC0_POLYNOMIAL_METHOD": Convention(
        convention_id="SMOLENSKY_AC0_POLYNOMIAL_METHOD",
        canonical_pde="N/A",
        description="Polynomial method over F_p and F_q: constant-depth AC^0[p] circuits admit low-degree polynomial approximations, separating PARITY from AC^0.",
        source_citation_id="SMOLENSKY_1987"
    ),
    "KARCHMER_WIGDERSON_COMMUNICATION": Convention(
        convention_id="KARCHMER_WIGDERSON_COMMUNICATION",
        canonical_pde="N/A",
        description="Karchmer-Wigderson communication game KW_f: exact equivalence CC(KW_f) = De Morgan formula depth d(f) and rectangle rank lower bounds.",
        source_citation_id="KARCHMER_WIGDERSON_1990"
    ),
    "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT": Convention(
        convention_id="VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT",
        canonical_pde="N/A",
        description="Valiant algebraic complexity VP vs VNP: determinantal complexity dc(perm_n) >= n^2/2 via Mignon-Ressayre Hessian rank and GCT orbit closures.",
        source_citation_id="MIGNON_RESSAYRE_2004"
    ),
    "BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH": Convention(
        convention_id="BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH",
        canonical_pde="N/A",
        description="Resolution proof complexity width-size tradeoff: S(F |- bot) >= exp((W(F |- bot) - W(F))^2 / (8N)) on PHP_n^{n+1} and Tseitin tautologies.",
        source_citation_id="BEN_SASSON_WIGDERSON_2001"
    ),
    "WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS": Convention(
        convention_id="WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS",
        canonical_pde="N/A",
        description="Non-relativizing / non-natural algorithmic method: nontrivial #SAT/CAPP algorithms for circuit class C imply NEXP not in C (Williams 2014).",
        source_citation_id="WILLIAMS_2014"
    ),
    "BOOLEAN_FOURIER_SENSITIVITY_DEGREE": Convention(
        convention_id="BOOLEAN_FOURIER_SENSITIVITY_DEGREE",
        canonical_pde="N/A",
        description="Boolean Fourier-Walsh spectrum f_hat(S), total influence I(f), and Huang (2019) spectral hypercube theorem s(f) >= sqrt(deg(f)).",
        source_citation_id="HUANG_2019"
    ),
}

def resolve_convention(convention_id: str) -> Convention | None:
    return CANONICAL_CONVENTIONS.get(convention_id)
