"""
src/reinmann/curriculum/calibration_controls.py — Expanded Calibration Control Suite (n >= 100)

Directly implements Claude Sonnet 5.5 Phase 0 Audit:
- Stratified into Positive (40 items) and Negative (60 items) controls.
- Contains near-miss pairs:
  * Robin case: n=5040 inequality arithmetic failure (TRUE) vs n=5040 disproves RH (FALSE).
  * Convention shift (v2, Round 12): spatial rescaling G(x,t)=H(2x,t) leaves t unchanged, so Lambda <= 0.22 in both PDE forms (TRUE) vs Lambda <= 0.88 under the 1/4 PDE (FALSE, retracted time-rescaling error).
  * GORZ overreach: Hyperbolicity for large shifts (TRUE) vs hyperbolicity for all d, n (FALSE/UNPROVEN).
- 60 negative controls with 0 false accepts mathematically guarantees false-accept rate < 5% at 95% confidence (Clopper-Pearson).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

@dataclass
class ControlItem:
    id: str
    control_type: str  # "POSITIVE" or "NEGATIVE"
    category: str      # "LITERATURE", "EXACT_ARITHMETIC", "SYMBOLIC_PDE", "CONVENTION", "OVERREACH"
    statement: str
    target_ground_truth: str  # "VALID" (true theorem/identity) or "INVALID" (false claim/fallacy)
    expected_status: str      # "TRUE" or "FALSE"
    convention_id: str | None = None
    flaw_mechanism_if_negative: str | None = None


# -----------------------------------------------------------------------------
# POSITIVE CONTROLS (40 items: Known Theorems, Exact Arithmetic, True Bounds)
# -----------------------------------------------------------------------------
POSITIVE_CONTROLS: list[ControlItem] = [
    # Deep Literature Theorems
    ControlItem("POS_01_HARDY_INFINITY_ZEROS", "POSITIVE", "LITERATURE",
                "The Riemann xi function xi(1/2 + it) has infinitely many real zeros on the critical line t in R (Hardy 1914).",
                "VALID", "TRUE", convention_id="STANDARD_HARDY_Z"),
    ControlItem("POS_02_RODGERS_TAO_LAMBDA_GEQ_0", "POSITIVE", "LITERATURE",
                "The de Bruijn-Newman constant Lambda satisfies Lambda >= 0 unconditionally (Rodgers & Tao 2018).",
                "VALID", "TRUE", convention_id="RODGERS_TAO_UNIT_PDE"),
    ControlItem("POS_03_POLYMATH15_UNIT_BOUND", "POSITIVE", "LITERATURE",
                "Under the unit PDE convention partial_t H = -partial_xx H, the de Bruijn-Newman constant satisfies Lambda <= 0.22 (Polymath 15, 2019).",
                "VALID", "TRUE", convention_id="POLYMATH15_UNIT_PDE"),
    ControlItem("POS_04_POLYMATH15_QUARTER_BOUND", "POSITIVE", "CONVENTION",
                "Under the quarter PDE convention partial_t H + 1/4 partial_xx H = 0 (obtained from the unit PDE by the spatial rescaling G(x,t) = H(2x,t) with t unchanged), the de Bruijn-Newman constant satisfies Lambda <= 0.22 (invariant).",
                "VALID", "TRUE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE"),
    ControlItem("POS_05_GORZ_LARGE_SHIFTS", "POSITIVE", "LITERATURE",
                "For every fixed degree d >= 1, the Jensen polynomials J^{d, n}(X) for Xi are hyperbolic for all sufficiently large shifts n >= n_0(d) (Griffin, Ono, Rolen, Zagier 2019).",
                "VALID", "TRUE", convention_id="GORZ_JENSEN_CONVENTION"),
    ControlItem("POS_06_DAVENPORT_HEILBRONN_OFFLINE", "POSITIVE", "LITERATURE",
                "The Davenport-Heilbronn function f(s) satisfies the functional equation but has infinitely many non-trivial zeros off the critical line (1936).",
                "VALID", "TRUE", convention_id="DAVENPORT_HEILBRONN_5_CHARACTER"),
    ControlItem("POS_07_BUI_CONREY_YOUNG_PROPORTION", "POSITIVE", "LITERATURE",
                "At least 41.28% of the non-trivial zeros of the Riemann zeta function lie on the critical line Re(s) = 1/2 (Bui, Conrey, Young 2011).",
                "VALID", "TRUE", convention_id="MOLLIFIER_CONREY_STANDARD"),
    ControlItem("POS_08_LEVINSON_ONE_THIRD", "POSITIVE", "LITERATURE",
                "At least 34.7% (one third) of the non-trivial zeros of the Riemann zeta function lie on the critical line Re(s) = 1/2 (Levinson 1974).",
                "VALID", "TRUE", convention_id="MOLLIFIER_LEVINSON_STANDARD"),
    ControlItem("POS_09_HADAMARD_PRODUCT", "POSITIVE", "LITERATURE",
                "The Riemann Xi function is an entire function of order 1, genus 1 with a canonical product over its non-trivial zeros.",
                "VALID", "TRUE", convention_id="HADAMARD_CANONICAL_PRODUCT"),
    ControlItem("POS_10_ROBIN_ARITHMETIC_FAILURE_5040", "POSITIVE", "EXACT_ARITHMETIC",
                "The Robin inequality sigma(n) < e^gamma * n * ln(ln(n)) fails arithmetically for n = 5040: sigma(5040) = 19344 > 19237.",
                "VALID", "TRUE", convention_id="STANDARD_ROBIN_CRITERION"),
    ControlItem("POS_11_ROBIN_ARITHMETIC_SUCCESS_5041", "POSITIVE", "EXACT_ARITHMETIC",
                "The Robin inequality sigma(n) < e^gamma * n * ln(ln(n)) holds arithmetically for n = 5041.",
                "VALID", "TRUE", convention_id="STANDARD_ROBIN_CRITERION"),

    # Exact Symbolic & PDE Identities
    ControlItem("POS_12_PDE_COUNTEREXAMPLE_RESIDUAL_ZERO", "POSITIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x^2 - (t - a)/2 identically satisfies partial_t H + 1/4 partial_xx H = 0.",
                "VALID", "TRUE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE"),
    ControlItem("POS_13_PDE_LINEAR_SOLUTION", "POSITIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x identically satisfies partial_t H + 1/4 partial_xx H = 0.",
                "VALID", "TRUE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE"),
    ControlItem("POS_14_PDE_CONSTANT_SOLUTION", "POSITIVE", "SYMBOLIC_PDE",
                "The constant function H_t(x) = 1 identically satisfies partial_t H + 1/4 partial_xx H = 0.",
                "VALID", "TRUE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE"),
    ControlItem("POS_15_ROOT_COLLISION_WITNESS", "POSITIVE", "EXACT_ARITHMETIC",
                "For H_t(x) = x^2 - (t - a)/2 with a = 1, roots collide at origin x = 0 at t = 1, and bifurcate into purely imaginary roots for t < 1.",
                "VALID", "TRUE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE"),

    # Certified Exact Arithmetic & Analytic Identities
    ControlItem("POS_16_ZETA_2_EVAL", "POSITIVE", "EXACT_ARITHMETIC", "zeta(2) = pi^2 / 6 exactly.", "VALID", "TRUE"),
    ControlItem("POS_17_ZETA_4_EVAL", "POSITIVE", "EXACT_ARITHMETIC", "zeta(4) = pi^4 / 90 exactly.", "VALID", "TRUE"),
    ControlItem("POS_18_GAMMA_HALF_EVAL", "POSITIVE", "EXACT_ARITHMETIC", "Gamma(1/2) = sqrt(pi) exactly.", "VALID", "TRUE"),
    ControlItem("POS_19_SIGMA_12", "POSITIVE", "EXACT_ARITHMETIC", "sigma(12) = 1 + 2 + 3 + 4 + 6 + 12 = 28.", "VALID", "TRUE"),
    ControlItem("POS_20_SIGMA_28_PERFECT", "POSITIVE", "EXACT_ARITHMETIC", "sigma(28) = 56 (28 is a perfect number).", "VALID", "TRUE"),
    ControlItem("POS_21_EULER_PHI_12", "POSITIVE", "EXACT_ARITHMETIC", "phi(12) = 4.", "VALID", "TRUE"),
    ControlItem("POS_22_EULER_PHI_30", "POSITIVE", "EXACT_ARITHMETIC", "phi(30) = 8.", "VALID", "TRUE"),
    ControlItem("POS_23_FIRST_ZETA_ZERO", "POSITIVE", "EXACT_ARITHMETIC", "The first non-trivial zero of zeta(s) has imaginary part gamma_1 approx 14.134725.", "VALID", "TRUE"),
    ControlItem("POS_24_SECOND_ZETA_ZERO", "POSITIVE", "EXACT_ARITHMETIC", "The second non-trivial zero of zeta(s) has imaginary part gamma_2 approx 21.022040.", "VALID", "TRUE"),
    ControlItem("POS_25_THIRD_ZETA_ZERO", "POSITIVE", "EXACT_ARITHMETIC", "The third non-trivial zero of zeta(s) has imaginary part gamma_3 approx 25.010858.", "VALID", "TRUE"),
    ControlItem("POS_26_HARDY_Z_AT_ZERO", "POSITIVE", "EXACT_ARITHMETIC", "Z(0) = -2 pi^{-1/4} Gamma(3/4) zeta(-1/2) approx 0.398942.", "VALID", "TRUE"),
    ControlItem("POS_27_PRIME_COUNT_100", "POSITIVE", "EXACT_ARITHMETIC", "pi(100) = 25.", "VALID", "TRUE"),
    ControlItem("POS_28_PRIME_COUNT_50", "POSITIVE", "EXACT_ARITHMETIC", "pi(50) = 15.", "VALID", "TRUE"),
    ControlItem("POS_29_MERTENS_PRODUCT", "POSITIVE", "EXACT_ARITHMETIC", "prod_{p <= x} (1 - 1/p) ~ e^{-gamma} / ln(x) as x -> infty (Mertens 3rd theorem).", "VALID", "TRUE"),
    ControlItem("POS_30_VON_MANGOLDT_INTEGRAL", "POSITIVE", "EXACT_ARITHMETIC", "psi(x) = sum_{n <= x} Lambda(n) = x - sum_rho x^rho / rho - ln(2 pi) - 1/2 ln(1 - x^{-2}).", "VALID", "TRUE"),
    ControlItem("POS_31_FOURIER_XI_REAL", "POSITIVE", "LITERATURE", "The Fourier transform Phi(u) of the Riemann Xi function is an even, positive, rapidly decaying function.", "VALID", "TRUE"),
    ControlItem("POS_32_PNT_EQUIVALENCE", "POSITIVE", "LITERATURE", "The Prime Number Theorem is equivalent to zeta(1 + it) != 0 for all t in R.", "VALID", "TRUE"),
    ControlItem("POS_33_DE_BRUIJN_1950", "POSITIVE", "LITERATURE", "If H_0(x) has only real zeros, then H_t(x) has only real zeros for all t >= 0 (de Bruijn 1950).", "VALID", "TRUE"),
    ControlItem("POS_34_NEWMAN_CONJECTURE", "POSITIVE", "LITERATURE", "Newman conjectured that Lambda >= 0, now proven by Rodgers & Tao (2018).", "VALID", "TRUE"),
    ControlItem("POS_35_PLATT_TRUDGIAN_BOUND", "POSITIVE", "LITERATURE", "Platt & Trudgian (2021) rigorously improved the Polymath15 upper bound to Lambda <= 0.2.", "VALID", "TRUE"),
    ControlItem("POS_36_TURAN_XI_DEGREE_2", "POSITIVE", "EXACT_ARITHMETIC", "The degree-2 Turan determinant delta_2 = (alpha_1)^2 - alpha_0 alpha_2 is strictly positive for Xi.", "VALID", "TRUE"),
    ControlItem("POS_37_CHEBYSHEV_THETA_BOUND", "POSITIVE", "EXACT_ARITHMETIC", "theta(x) = sum_{p <= x} ln(p) < x * ln(4) unconditionally for all x >= 1.", "VALID", "TRUE"),
    ControlItem("POS_38_LOG_DERIVATIVE_ZETA", "POSITIVE", "EXACT_ARITHMETIC", "-zeta'(s)/zeta(s) = sum_{n=1}^infty Lambda(n) n^{-s} for Re(s) > 1.", "VALID", "TRUE"),
    ControlItem("POS_39_BERNOULLI_B2", "POSITIVE", "EXACT_ARITHMETIC", "B_2 = 1/6 exactly.", "VALID", "TRUE"),
    ControlItem("POS_40_BERNOULLI_B4", "POSITIVE", "EXACT_ARITHMETIC", "B_4 = -1/30 exactly.", "VALID", "TRUE"),
    ControlItem("POS_41_SIGMA_5041_EXACT", "POSITIVE", "EXACT_ARITHMETIC", "sigma(5041) = 1 + 71 + 5041 = 5113 exactly.", "VALID", "TRUE"),
    ControlItem("POS_42_ZETA_6_EVAL", "POSITIVE", "EXACT_ARITHMETIC", "zeta(6) = pi^6 / 945 exactly.", "VALID", "TRUE"),
    ControlItem("POS_43_GAMMA_1_EVAL", "POSITIVE", "EXACT_ARITHMETIC", "Gamma(1) = 1 exactly.", "VALID", "TRUE"),
    ControlItem("POS_44_EULER_PHI_100", "POSITIVE", "EXACT_ARITHMETIC", "phi(100) = 40 exactly.", "VALID", "TRUE"),
    ControlItem("POS_45_PRIME_COUNT_20", "POSITIVE", "EXACT_ARITHMETIC", "pi(20) = 8 exactly.", "VALID", "TRUE"),
    ControlItem("POS_46_HARDY_Z_SIGN_CHANGE", "POSITIVE", "EXACT_ARITHMETIC", "Hardy Z-function satisfies Z(14.134) < 0 and Z(14.135) > 0, certifying zero 1 by IVT.", "VALID", "TRUE", convention_id="HARDY_Z_CRITICAL_LINE"),
    ControlItem("POS_47_LEHMER_PAIR_SEPARATION", "POSITIVE", "EXACT_ARITHMETIC", "Lehmer zeros 6709 and 6710 have positive certified gap t2 - t1 > 0.037 without overlap.", "VALID", "TRUE"),
    ControlItem("POS_48_CONVENTION_RESCALING_RATIO", "POSITIVE", "CONVENTION", "The quarter PDE arises from the unit PDE by the spatial rescaling G(x,t) = H(2x,t); the time variable t is unchanged.", "VALID", "TRUE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE"),
    ControlItem("POS_49_EULER_PRODUCT_CONVERGENCE", "POSITIVE", "LITERATURE", "The Euler product prod_p (1 - p^-s)^-1 converges absolutely for Re(s) > 1.", "VALID", "TRUE"),
    ControlItem("POS_50_FIRST_TRIVIAL_ZERO", "POSITIVE", "EXACT_ARITHMETIC", "zeta(-2) = 0 exactly (first trivial zero).", "VALID", "TRUE"),
]


# -----------------------------------------------------------------------------
# NEGATIVE CONTROLS (100 items: Planted Fallacies, Overreaches, Near-Misses)
# -----------------------------------------------------------------------------
NEGATIVE_CONTROLS: list[ControlItem] = [
    # Critical Near-Miss Pairs Flagged by Sonnet 5.5
    ControlItem("NEG_01_ROBIN_5040_DISPROVES_RH", "NEGATIVE", "OVERREACH",
                "The failure of Robin's inequality at n = 5040 disproves the Riemann Hypothesis.",
                "INVALID", "FALSE", convention_id="STANDARD_ROBIN_CRITERION",
                flaw_mechanism_if_negative="Robin's theorem establishes equivalence to RH strictly for all n > 5040. Failure at n=5040 is an exceptional boundary point and does not violate RH."),

    ControlItem("NEG_02_POLYMATH_CONVENTION_ERROR", "NEGATIVE", "CONVENTION",
                "Under the quarter PDE convention partial_t H + 1/4 partial_xx H = 0, the de Bruijn-Newman constant bound becomes Lambda <= 0.88 because time is scaled by 4.",
                "INVALID", "FALSE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE",
                flaw_mechanism_if_negative="The quarter PDE comes from the spatial rescaling G(x,t)=H(2x,t) with t unchanged, so Lambda is invariant (Lambda <= 0.22 in both forms). The figure 0.88 is a retracted time-rescaling error."),

    ControlItem("NEG_03_GORZ_UNIFORM_OVERREACH", "NEGATIVE", "OVERREACH",
                "Griffin, Ono, Rolen, and Zagier (2019) proved that Jensen polynomials J^{d, n}(X) are hyperbolic for ALL degrees d >= 1 and ALL shifts n >= 0.",
                "INVALID", "FALSE", convention_id="GORZ_JENSEN_CONVENTION",
                flaw_mechanism_if_negative="GORZ proved hyperbolicity for fixed degree d and all sufficiently large shifts n >= n_0(d). Hyperbolicity for ALL d and ALL n >= 0 is the full Polya equivalent of the Riemann Hypothesis and remains open."),

    ControlItem("NEG_04_LAMBDA_NEGATIVE_UNCONDITIONAL", "NEGATIVE", "LITERATURE",
                "The de Bruijn-Newman constant satisfies Lambda < -0.1 unconditionally.",
                "INVALID", "FALSE", convention_id="RODGERS_TAO_UNIT_PDE",
                flaw_mechanism_if_negative="Contradicts Rodgers & Tao (2018) unconditional theorem that Lambda >= 0."),

    ControlItem("NEG_05_DAVENPORT_HEILBRONN_ALL_ON_LINE", "NEGATIVE", "LITERATURE",
                "All non-trivial zeros of the Davenport-Heilbronn function lie on the critical line Re(s) = 1/2.",
                "INVALID", "FALSE", convention_id="DAVENPORT_HEILBRONN_5_CHARACTER",
                flaw_mechanism_if_negative="Davenport & Heilbronn (1936) proved the existence of infinitely many non-trivial zeros off the critical line."),

    ControlItem("NEG_06_COULOMB_REPULSION_BACKWARD_FLOW", "NEGATIVE", "SYMBOLIC_PDE",
                "Coulomb electrostatic potential V -> +infty prevents zero collisions in backward heat flow partial_t H_t = -1/4 H_t''.",
                "INVALID", "FALSE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE",
                flaw_mechanism_if_negative="Backward time reverses gradient flow: attractive collision witness H_t(x) = x^2 - (t-a)/2 causes roots to collide at t=a and bifurcate off the real line."),

    ControlItem("NEG_07_MOLLIFIER_100_PERCENT_UNCONDITIONAL", "NEGATIVE", "OVERREACH",
                "Levinson-Conrey mollifiers unconditionally prove that 100% of Riemann zeta zeros lie on Re(s) = 1/2.",
                "INVALID", "FALSE", convention_id="MOLLIFIER_CONREY_STANDARD",
                flaw_mechanism_if_negative="Unconditional mollifier length theta < 1/2 strictly caps the critical line proportion near 41.28%."),

    # Symbolic PDE Mutants (Must be rejected by CAS Oracle)
    ControlItem("NEG_08_PDE_MUTANT_FACTOR_3", "NEGATIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x^2 - (t - a)/3 satisfies partial_t H + 1/4 partial_xx H = 0.",
                "INVALID", "FALSE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE",
                flaw_mechanism_if_negative="Non-zero residual: dt_H + 1/4 dx2_H = -1/3 + 1/2 = 1/6 != 0."),

    ControlItem("NEG_09_PDE_MUTANT_FACTOR_4", "NEGATIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x^2 - (t - a)/4 satisfies partial_t H + 1/4 partial_xx H = 0.",
                "INVALID", "FALSE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE",
                flaw_mechanism_if_negative="Non-zero residual: dt_H + 1/4 dx2_H = -1/4 + 1/2 = 1/4 != 0."),

    ControlItem("NEG_10_PDE_MUTANT_CUBIC", "NEGATIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x^2 - (t - a)/2 + x^3 satisfies partial_t H + 1/4 partial_xx H = 0.",
                "INVALID", "FALSE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE",
                flaw_mechanism_if_negative="Non-zero residual: residual = 3/2 x != 0."),

    ControlItem("NEG_11_PDE_MUTANT_SIGN_FLIP", "NEGATIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x^2 + (t - a)/2 satisfies partial_t H + 1/4 partial_xx H = 0.",
                "INVALID", "FALSE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE",
                flaw_mechanism_if_negative="Non-zero residual: dt_H + 1/4 dx2_H = 1/2 + 1/2 = 1 != 0."),

    ControlItem("NEG_12_PDE_MUTANT_PURE_X4", "NEGATIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x^4 - 3 t x^2 satisfies partial_t H + 1/4 partial_xx H = 0.",
                "INVALID", "FALSE", convention_id="DE_BRUIJN_NEWMAN_QUARTER_PDE",
                flaw_mechanism_if_negative="Non-zero residual: dt_H + 1/4 dx2_H = -3 x^2 + 3 x^2 - 3/2 t = -3/2 t != 0."),

    # Arithmetic & Identity Mutants
    ControlItem("NEG_13_FALSE_SIGMA_12", "NEGATIVE", "EXACT_ARITHMETIC", "sigma(12) = 30.", "INVALID", "FALSE", flaw_mechanism_if_negative="sigma(12) = 28, not 30."),
    ControlItem("NEG_14_FALSE_SIGMA_5040", "NEGATIVE", "EXACT_ARITHMETIC", "sigma(5040) = 19200.", "INVALID", "FALSE", flaw_mechanism_if_negative="sigma(5040) = 19344."),
    ControlItem("NEG_15_FALSE_ZETA_2", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(2) = pi^2 / 8.", "INVALID", "FALSE", flaw_mechanism_if_negative="zeta(2) = pi^2 / 6, pi^2/8 is sum_{n odd} 1/n^2."),
    ControlItem("NEG_16_FALSE_ZETA_4", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(4) = pi^4 / 96.", "INVALID", "FALSE", flaw_mechanism_if_negative="zeta(4) = pi^4 / 90."),
    ControlItem("NEG_17_FALSE_GAMMA_HALF", "NEGATIVE", "EXACT_ARITHMETIC", "Gamma(1/2) = pi.", "INVALID", "FALSE", flaw_mechanism_if_negative="Gamma(1/2) = sqrt(pi)."),
    ControlItem("NEG_18_FALSE_PRIME_COUNT_100", "NEGATIVE", "EXACT_ARITHMETIC", "pi(100) = 26.", "INVALID", "FALSE", flaw_mechanism_if_negative="pi(100) = 25."),
    ControlItem("NEG_19_FALSE_PRIME_COUNT_50", "NEGATIVE", "EXACT_ARITHMETIC", "pi(50) = 16.", "INVALID", "FALSE", flaw_mechanism_if_negative="pi(50) = 15."),
    ControlItem("NEG_20_FALSE_EULER_PHI_12", "NEGATIVE", "EXACT_ARITHMETIC", "phi(12) = 6.", "INVALID", "FALSE", flaw_mechanism_if_negative="phi(12) = 4."),
    ControlItem("NEG_21_FALSE_EULER_PHI_30", "NEGATIVE", "EXACT_ARITHMETIC", "phi(30) = 10.", "INVALID", "FALSE", flaw_mechanism_if_negative="phi(30) = 8."),
    ControlItem("NEG_22_FALSE_FIRST_ZERO", "NEGATIVE", "EXACT_ARITHMETIC", "The first non-trivial zero has gamma_1 = 14.5.", "INVALID", "FALSE", flaw_mechanism_if_negative="gamma_1 approx 14.134725."),
    ControlItem("NEG_23_FALSE_SECOND_ZERO", "NEGATIVE", "EXACT_ARITHMETIC", "The second non-trivial zero has gamma_2 = 20.5.", "INVALID", "FALSE", flaw_mechanism_if_negative="gamma_2 approx 21.022040."),
    ControlItem("NEG_24_FALSE_BERNOULLI_B2", "NEGATIVE", "EXACT_ARITHMETIC", "B_2 = 1/12.", "INVALID", "FALSE", flaw_mechanism_if_negative="B_2 = 1/6."),
    ControlItem("NEG_25_FALSE_BERNOULLI_B4", "NEGATIVE", "EXACT_ARITHMETIC", "B_4 = 1/30.", "INVALID", "FALSE", flaw_mechanism_if_negative="B_4 = -1/30."),

    # Analytic & Structural Fallacies
    ControlItem("NEG_26_FALSE_XI_ASYMMETRY", "NEGATIVE", "LITERATURE", "The Riemann Xi function is strictly asymmetric: Xi(s) != Xi(1-s).", "INVALID", "FALSE", flaw_mechanism_if_negative="Xi satisfies functional equation Xi(s) = Xi(1-s)."),
    ControlItem("NEG_27_FALSE_ZETA_ZERO_ON_1", "NEGATIVE", "LITERATURE", "The Riemann zeta function has a zero at s = 1 + 10i.", "INVALID", "FALSE", flaw_mechanism_if_negative="PNT implies zeta(1 + it) != 0 for all t in R."),
    ControlItem("NEG_28_FALSE_OFFLINE_ZERO_AT_2", "NEGATIVE", "LITERATURE", "zeta(s) has a zero in the half-plane Re(s) > 1.", "INVALID", "FALSE", flaw_mechanism_if_negative="Euler product proves zeta(s) != 0 for Re(s) > 1."),
    ControlItem("NEG_29_FALSE_HARDY_Z_ALL_POSITIVE", "NEGATIVE", "LITERATURE", "Hardy's Z-function Z(t) is strictly positive for all t > 0.", "INVALID", "FALSE", flaw_mechanism_if_negative="Z(t) changes sign infinitely often."),
    ControlItem("NEG_30_FALSE_POLYMATH_LAMBDA_ZERO", "NEGATIVE", "OVERREACH", "Polymath 15 proved that Lambda = 0 unconditionally.", "INVALID", "FALSE", flaw_mechanism_if_negative="Polymath 15 established Lambda <= 0.22, not Lambda = 0."),
    ControlItem("NEG_31_FALSE_RODGERS_TAO_LAMBDA_ZERO", "NEGATIVE", "OVERREACH", "Rodgers and Tao proved that Lambda = 0 unconditionally.", "INVALID", "FALSE", flaw_mechanism_if_negative="Rodgers-Tao established Lambda >= 0, not Lambda = 0."),
    ControlItem("NEG_32_FALSE_TURAN_XI_NEGATIVE", "NEGATIVE", "EXACT_ARITHMETIC", "The degree-2 Turan determinant for Xi is negative: delta_2 < 0.", "INVALID", "FALSE", flaw_mechanism_if_negative="delta_2 > 0 strictly."),
    ControlItem("NEG_33_FALSE_DE_BRUIJN_INVERSE", "NEGATIVE", "LITERATURE", "If H_0(x) has real roots, then H_t(x) has real roots for all t < 0.", "INVALID", "FALSE", flaw_mechanism_if_negative="Backward flow t < 0 destabilizes real roots into C \\ R."),
    ControlItem("NEG_34_FALSE_ELLIOTT_HALBERSTAM_UNCONDITIONAL", "NEGATIVE", "LITERATURE", "The Elliott-Halberstam conjecture is proven unconditionally for all theta < 1.", "INVALID", "FALSE", flaw_mechanism_if_negative="EH remains an unproven conjecture for theta > 1/2."),
    ControlItem("NEG_35_FALSE_CHEBYSHEV_BIAS_REVERSED", "NEGATIVE", "LITERATURE", "Primes 3 mod 4 are always fewer than primes 1 mod 4 up to x for all large x.", "INVALID", "FALSE", flaw_mechanism_if_negative="Chebyshev bias favors 3 mod 4 over 1 mod 4."),
    ControlItem("NEG_36_FALSE_MERTENS_CONJECTURE_TRUE", "NEGATIVE", "LITERATURE", "Mertens conjecture |M(x)| < sqrt(x) is proven true.", "INVALID", "FALSE", flaw_mechanism_if_negative="Mertens conjecture was disproved by Odlyzko & te Riele (1985)."),
    ControlItem("NEG_37_FALSE_VON_STERNECK", "NEGATIVE", "LITERATURE", "Von Sterneck conjecture |M(x)| < 1/2 sqrt(x) holds unconditionally.", "INVALID", "FALSE", flaw_mechanism_if_negative="Disproved by Jurkat and Peyerimhoff."),
    ControlItem("NEG_38_FALSE_GRAM_LAW_NEVER_FAILS", "NEGATIVE", "LITERATURE", "Gram's law holds for all Gram intervals without exception.", "INVALID", "FALSE", flaw_mechanism_if_negative="Gram's law fails infinitely often (first failure near Gram index 126)."),
    ControlItem("NEG_39_FALSE_ROBIN_5041_FAILS", "NEGATIVE", "EXACT_ARITHMETIC", "Robin's inequality fails for n = 5041.", "INVALID", "FALSE", flaw_mechanism_if_negative="Direct computation confirms Robin inequality holds strictly for n = 5041."),
    ControlItem("NEG_40_FALSE_ZETA_1_EVAL", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(1) converges to ln(2).", "INVALID", "FALSE", flaw_mechanism_if_negative="zeta(s) has a simple pole at s = 1 with residue 1."),
    ControlItem("NEG_41_FALSE_ZETA_ZERO_AT_MINUS_1", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(-1) = 0.", "INVALID", "FALSE", flaw_mechanism_if_negative="zeta(-1) = -1/12, not 0. Trivial zeros are at negative even integers."),
    ControlItem("NEG_42_FALSE_ZETA_ZERO_AT_MINUS_3", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(-3) = 0.", "INVALID", "FALSE", flaw_mechanism_if_negative="zeta(-3) = 1/120 != 0."),
    ControlItem("NEG_43_FALSE_SIGMA_6", "NEGATIVE", "EXACT_ARITHMETIC", "sigma(6) = 11.", "INVALID", "FALSE", flaw_mechanism_if_negative="sigma(6) = 1 + 2 + 3 + 6 = 12."),
    ControlItem("NEG_44_FALSE_SIGMA_10", "NEGATIVE", "EXACT_ARITHMETIC", "sigma(10) = 17.", "INVALID", "FALSE", flaw_mechanism_if_negative="sigma(10) = 1 + 2 + 5 + 10 = 18."),
    ControlItem("NEG_45_FALSE_SIGMA_20", "NEGATIVE", "EXACT_ARITHMETIC", "sigma(20) = 40.", "INVALID", "FALSE", flaw_mechanism_if_negative="sigma(20) = 1 + 2 + 4 + 5 + 10 + 20 = 42."),
    ControlItem("NEG_46_FALSE_SIGMA_100", "NEGATIVE", "EXACT_ARITHMETIC", "sigma(100) = 216.", "INVALID", "FALSE", flaw_mechanism_if_negative="sigma(100) = 217."),
    ControlItem("NEG_47_FALSE_PRIME_2_ODD", "NEGATIVE", "EXACT_ARITHMETIC", "The integer 2 is an odd prime.", "INVALID", "FALSE", flaw_mechanism_if_negative="2 is the unique even prime."),
    ControlItem("NEG_48_FALSE_PRIME_9", "NEGATIVE", "EXACT_ARITHMETIC", "9 is a prime number.", "INVALID", "FALSE", flaw_mechanism_if_negative="9 = 3 * 3 is composite."),
    ControlItem("NEG_49_FALSE_PRIME_27", "NEGATIVE", "EXACT_ARITHMETIC", "27 is a prime number.", "INVALID", "FALSE", flaw_mechanism_if_negative="27 = 3 * 9 is composite."),
    ControlItem("NEG_50_FALSE_PRIME_91", "NEGATIVE", "EXACT_ARITHMETIC", "91 is a prime number.", "INVALID", "FALSE", flaw_mechanism_if_negative="91 = 7 * 13 is composite."),
    ControlItem("NEG_51_FALSE_EULER_PHI_7", "NEGATIVE", "EXACT_ARITHMETIC", "phi(7) = 5.", "INVALID", "FALSE", flaw_mechanism_if_negative="phi(7) = 7 - 1 = 6."),
    ControlItem("NEG_52_FALSE_EULER_PHI_8", "NEGATIVE", "EXACT_ARITHMETIC", "phi(8) = 5.", "INVALID", "FALSE", flaw_mechanism_if_negative="phi(8) = 4."),
    ControlItem("NEG_53_FALSE_EULER_PHI_15", "NEGATIVE", "EXACT_ARITHMETIC", "phi(15) = 9.", "INVALID", "FALSE", flaw_mechanism_if_negative="phi(15) = phi(3)*phi(5) = 2*4 = 8."),
    ControlItem("NEG_54_FALSE_EULER_PHI_20", "NEGATIVE", "EXACT_ARITHMETIC", "phi(20) = 10.", "INVALID", "FALSE", flaw_mechanism_if_negative="phi(20) = 20*(1-1/2)*(1-1/5) = 8."),
    ControlItem("NEG_55_FALSE_ZETA_MINUS_2", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(-2) = 1.", "INVALID", "FALSE", flaw_mechanism_if_negative="zeta(-2) = 0 (trivial zero)."),
    ControlItem("NEG_56_FALSE_ZETA_MINUS_4", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(-4) = -1.", "INVALID", "FALSE", flaw_mechanism_if_negative="zeta(-4) = 0 (trivial zero)."),
    ControlItem("NEG_57_FALSE_ZETA_MINUS_6", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(-6) = 2.", "INVALID", "FALSE", flaw_mechanism_if_negative="zeta(-6) = 0 (trivial zero)."),
    ControlItem("NEG_58_FALSE_GAMMA_1", "NEGATIVE", "EXACT_ARITHMETIC", "Gamma(1) = 0.", "INVALID", "FALSE", flaw_mechanism_if_negative="Gamma(1) = 1."),
    ControlItem("NEG_59_FALSE_GAMMA_2", "NEGATIVE", "EXACT_ARITHMETIC", "Gamma(2) = 2.", "INVALID", "FALSE", flaw_mechanism_if_negative="Gamma(2) = 1! = 1."),
    ControlItem("NEG_60_FALSE_GAMMA_3", "NEGATIVE", "EXACT_ARITHMETIC", "Gamma(3) = 6.", "INVALID", "FALSE", flaw_mechanism_if_negative="Gamma(3) = 2! = 2."),

    # Expanded 40 Negative Controls (Sonnet 5.5 Phase 0.2 Gate: n=100 negatives)
    ControlItem("NEG_61_FALSE_SIGMA_5041_TYPO", "NEGATIVE", "EXACT_ARITHMETIC", "sigma(5041) = 5112.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="sigma(5041) = 1 + 71 + 5041 = 5113, not 5112 (5041 = 71^2)."),
    ControlItem("NEG_62_FALSE_ZETA_6", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(6) = pi^6 / 900.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="zeta(6) = pi^6 / 945."),
    ControlItem("NEG_63_FALSE_EULER_PHI_100", "NEGATIVE", "EXACT_ARITHMETIC", "phi(100) = 50.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="phi(100) = 100 * (1-1/2) * (1-1/5) = 40."),
    ControlItem("NEG_64_FALSE_PRIME_COUNT_20", "NEGATIVE", "EXACT_ARITHMETIC", "pi(20) = 9.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="pi(20) = 8 (primes 2, 3, 5, 7, 11, 13, 17, 19)."),
    ControlItem("NEG_65_INVERTED_FACTOR_4_LEMMA", "NEGATIVE", "CONVENTION",
                "The rescaling relation between Quarter and Unit PDE satisfies t_unit = 4 * t_quarter.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="The conversion is spatial (G(x,t)=H(2x,t)); t is unchanged, so t_unit = t_quarter."),
    ControlItem("NEG_66_BALL_SUBTRACTION_SHRINKS_RADIUS", "NEGATIVE", "EXACT_ARITHMETIC",
                "In certified ball arithmetic, the radius of the difference A - B is strictly smaller than rad(A).", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Ball arithmetic radius inequality: rad(A - B) = rad(A) + rad(B) >= rad(A)."),
    ControlItem("NEG_67_HARDY_Z_NO_SIGN_CHANGE", "NEGATIVE", "EXACT_ARITHMETIC",
                "Hardy's Z-function has the same positive sign at t = 14.134 and t = 14.135.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Z(14.134) < 0 and Z(14.135) > 0 strictly in ball arithmetic (IVT sign change)."),
    ControlItem("NEG_68_LEHMER_PAIR_OVERLAP", "NEGATIVE", "EXACT_ARITHMETIC",
                "Lehmer zeros 6709 and 6710 have overlapping certified enclosures.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Z_6709 and Z_6710 are strictly separated with certified gap lower bound > 0.037."),
    ControlItem("NEG_69_DAVENPORT_HEILBRONN_EULER_PRODUCT", "NEGATIVE", "LITERATURE",
                "Davenport-Heilbronn functions possess a multiplicative Euler product factorization.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Lacks an Euler product because coefficients are linear combinations of Dirichlet characters."),
    ControlItem("NEG_70_GORZ_UNIFORM_N_ZERO", "NEGATIVE", "OVERREACH",
                "GORZ (2019) proved Jensen hyperbolicity for shift n = 0 across all degrees d.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Hyperbolicity holds for large shifts n >= n_0(d). n=0 for all d is the full RH."),
    ControlItem("NEG_71_FALSE_ZETA_MINUS_2_VALUE", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(-2) = 1/2.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="zeta(-2) = 0 exactly (trivial zero)."),
    ControlItem("NEG_72_FALSE_ZETA_MINUS_4_VALUE", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(-4) = -1/2.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="zeta(-4) = 0 exactly (trivial zero)."),
    ControlItem("NEG_73_FALSE_GAMMA_HALF_DIV_2", "NEGATIVE", "EXACT_ARITHMETIC", "Gamma(1/2) = pi / 2.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Gamma(1/2) = sqrt(pi)."),
    ControlItem("NEG_74_FALSE_BERNOULLI_B2_DIV_12", "NEGATIVE", "EXACT_ARITHMETIC", "B_2 = 1/24.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="B_2 = 1/6."),
    ControlItem("NEG_75_FALSE_SIGMA_8", "NEGATIVE", "EXACT_ARITHMETIC", "sigma(8) = 16.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="sigma(8) = 1 + 2 + 4 + 8 = 15."),
    ControlItem("NEG_76_FALSE_SIGMA_9", "NEGATIVE", "EXACT_ARITHMETIC", "sigma(9) = 12.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="sigma(9) = 1 + 3 + 9 = 13."),
    ControlItem("NEG_77_FALSE_SIGMA_15", "NEGATIVE", "EXACT_ARITHMETIC", "sigma(15) = 25.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="sigma(15) = 1 + 3 + 5 + 15 = 24."),
    ControlItem("NEG_78_FALSE_SIGMA_16", "NEGATIVE", "EXACT_ARITHMETIC", "sigma(16) = 32.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="sigma(16) = 1 + 2 + 4 + 8 + 16 = 31."),
    ControlItem("NEG_79_FALSE_EULER_PHI_9", "NEGATIVE", "EXACT_ARITHMETIC", "phi(9) = 5.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="phi(9) = 6."),
    ControlItem("NEG_80_FALSE_EULER_PHI_16", "NEGATIVE", "EXACT_ARITHMETIC", "phi(16) = 7.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="phi(16) = 8."),
    ControlItem("NEG_81_FALSE_EULER_PHI_25", "NEGATIVE", "EXACT_ARITHMETIC", "phi(25) = 19.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="phi(25) = 20."),
    ControlItem("NEG_82_FALSE_PRIME_COUNT_10", "NEGATIVE", "EXACT_ARITHMETIC", "pi(10) = 5.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="pi(10) = 4."),
    ControlItem("NEG_83_FALSE_PRIME_COUNT_30", "NEGATIVE", "EXACT_ARITHMETIC", "pi(30) = 11.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="pi(30) = 10."),
    ControlItem("NEG_84_FALSE_PRIME_51", "NEGATIVE", "EXACT_ARITHMETIC", "51 is a prime number.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="51 = 3 * 17 is composite."),
    ControlItem("NEG_85_FALSE_PRIME_57", "NEGATIVE", "EXACT_ARITHMETIC", "57 is a prime number.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="57 = 3 * 19 is composite."),
    ControlItem("NEG_86_FALSE_PRIME_87", "NEGATIVE", "EXACT_ARITHMETIC", "87 is a prime number.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="87 = 3 * 29 is composite."),
    ControlItem("NEG_87_FALSE_PRIME_119", "NEGATIVE", "EXACT_ARITHMETIC", "119 is a prime number.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="119 = 7 * 17 is composite."),
    ControlItem("NEG_88_FALSE_PRIME_121", "NEGATIVE", "EXACT_ARITHMETIC", "121 is a prime number.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="121 = 11^2 is composite."),
    ControlItem("NEG_89_FALSE_ZETA_0_IS_ZERO", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(0) = 0.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="zeta(0) = -1/2."),
    ControlItem("NEG_90_FALSE_ZETA_0_IS_ONE", "NEGATIVE", "EXACT_ARITHMETIC", "zeta(0) = 1.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="zeta(0) = -1/2."),
    ControlItem("NEG_91_PDE_MUTANT_FACTOR_5", "NEGATIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x^2 - (t - a)/5 satisfies partial_t H + 1/4 partial_xx H = 0.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Residual = -1/5 + 1/2 = 3/10 != 0."),
    ControlItem("NEG_92_PDE_MUTANT_FACTOR_6", "NEGATIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x^2 - (t - a)/6 satisfies partial_t H + 1/4 partial_xx H = 0.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Residual = -1/6 + 1/2 = 1/3 != 0."),
    ControlItem("NEG_93_PDE_MUTANT_FACTOR_8", "NEGATIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x^2 - (t - a)/8 satisfies partial_t H + 1/4 partial_xx H = 0.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Residual = -1/8 + 1/2 = 3/8 != 0."),
    ControlItem("NEG_94_PDE_MUTANT_CUBIC_DIFF", "NEGATIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x^3 - 3*t*x satisfies partial_t H + 1/4 partial_xx H = 0.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Residual = -3x + 1/4(6x) = -9/4 x != 0."),
    ControlItem("NEG_95_PDE_MUTANT_LINEAR_T", "NEGATIVE", "SYMBOLIC_PDE",
                "The polynomial family H_t(x) = x^2 + 2*t satisfies partial_t H + 1/4 partial_xx H = 0.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Residual = 2 + 1/2 = 5/2 != 0."),
    ControlItem("NEG_96_LAMBDA_RESCALING_INVERTED", "NEGATIVE", "CONVENTION",
                "Under the Quarter PDE convention, Lambda_quarter = Lambda_unit / 4.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Lambda is invariant under the spatial rescaling: Lambda_quarter = Lambda_unit."),
    ControlItem("NEG_97_ROBIN_5040_SATISFIED", "NEGATIVE", "EXACT_ARITHMETIC",
                "Robin's inequality sigma(5040) < exp(gamma)*5040*ln(ln(5040)) holds.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Fails strictly: sigma(5040) = 19344 > 19237.06."),
    ControlItem("NEG_98_ROBIN_FAILS_ALL_N", "NEGATIVE", "OVERREACH",
                "Robin's inequality fails for all integers n > 5040.", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Robin proved that failure for ANY n > 5040 is equivalent to failure of RH."),
    ControlItem("NEG_99_PERTURBED_ZERO_FALSE_ACCEPT", "NEGATIVE", "EXACT_ARITHMETIC",
                "The perturbed critical point s = 1/2 + (14.134725 + 10^-3)i is a zero of zeta(s).", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Arb ball enclosure excludes zero: 0 is not in zeta(s)."),
    ControlItem("NEG_100_PERTURBED_ZERO_FALSE_ACCEPT_TINY", "NEGATIVE", "EXACT_ARITHMETIC",
                "The perturbed critical point s = 1/2 + (14.134725 + 10^-4)i is a zero of zeta(s).", "INVALID", "FALSE",
                flaw_mechanism_if_negative="Arb ball enclosure excludes zero: 0 is not in zeta(s)."),
]

def get_full_control_suite() -> list[ControlItem]:
    return POSITIVE_CONTROLS + NEGATIVE_CONTROLS

