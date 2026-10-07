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
        description="Mollifier mean value evaluation with length theta < 1/2 without Elliott-Halberstam.",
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
}

def resolve_convention(convention_id: str) -> Convention | None:
    return CANONICAL_CONVENTIONS.get(convention_id)
