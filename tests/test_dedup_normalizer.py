"""
tests/test_dedup_normalizer.py — Özellik 1.5: ClaimNormalizer (Dedup / Normalizasyon) testleri.
"""
from __future__ import annotations

from reinmann.memory.institutional_memory import ClaimNormalizer


def test_normalizer_latex_to_symbolic_reduction() -> None:
    normalizer = ClaimNormalizer()
    latex_claim = r"$$\frac{x^{2} - 1}{x - 1} = x + 1$$"
    symbolic_claim = "((x**2 - 1)/(x - 1)) = x + 1"

    assert normalizer.normalize(latex_claim) == normalizer.normalize(symbolic_claim)


def test_normalizer_variable_canonicalization() -> None:
    normalizer = ClaimNormalizer()
    claim_x = "x**2 + 2*x + 1 = (x + 1)**2"
    claim_t = "t**2 + 2*t + 1 = (t + 1)**2"
    claim_s = "s**2 + 2*s + 1 = (s + 1)**2"

    h_x = normalizer.normalize(claim_x)
    h_t = normalizer.normalize(claim_t)
    h_s = normalizer.normalize(claim_s)

    assert len(h_x) == 64
    assert h_x == h_t == h_s


def test_normalizer_sympy_algebraic_simplification() -> None:
    normalizer = ClaimNormalizer()
    # Farklı cebirsel yazılımlar ama aynı özdeşlik (LHS - RHS == 0)
    form_a = "(x + 1)**2 = x**2 + 2*x + 1"
    form_b = "y**2 + 2*y + 1 - (y + 1)**2 = 0"

    assert normalizer.normalize(form_a) == normalizer.normalize(form_b)


def test_normalizer_similarity_check_threshold() -> None:
    normalizer = ClaimNormalizer()
    base_claim = "For all t >= 10, the Hardy Z function Z(t) has a sign change in [t, t + 2*pi]"
    near_duplicate = "For all x >= 10, the Hardy Z function Z(x) has a sign change in [x, x + 2*pi]"
    unrelated_claim = "Every prime p > 2 satisfies p mod 4 in {1, 3}"

    normalizer.register_claim_text(base_claim)

    sim_match = normalizer.similarity_check(near_duplicate, threshold=0.92)
    assert sim_match["matched"] is True
    assert sim_match["score"] >= 0.92
    assert sim_match["best_match"] == base_claim

    sim_unrelated = normalizer.similarity_check(unrelated_claim, threshold=0.92)
    assert sim_unrelated["matched"] is False
    assert sim_unrelated["score"] < 0.92
    assert sim_unrelated["best_match"] is None
