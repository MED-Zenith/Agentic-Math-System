"""tests/test_sorry_policy.py — Özellik 2.4: SorryPolicy (çift-graf uyumu)."""
from __future__ import annotations

from reinmann.agents.proof_engineer.agent import ProofEngineer
from reinmann.verify.novel_math import (
    LeanFile,
    SorryPolicy,
    classify_novelty_tier,
    wrap_in_novel_namespace,
)

JENSEN_WITH_SORRY = """namespace Reinmann.Novel

noncomputable def jensenPoly (d n : Nat) (gamma : Nat -> Real) : Polynomial Real :=
  Finset.sum (Finset.range (d + 1)) (fun j =>
    (Nat.choose d j : Real) * gamma (n + j) * Polynomial.X ^ j)

theorem jensenPoly_degree (d n : Nat) (gamma : Nat -> Real) (hd : d > 0) :
    (jensenPoly d n gamma).degree <= d := by
  sorry

end Reinmann.Novel
"""


def test_sorry_allowed_in_speculation() -> None:
    pol = SorryPolicy()
    assert pol.ALLOWED_IN_SPECULATION is True
    assert pol.check_speculation(LeanFile(JENSEN_WITH_SORRY)).allowed is True


def test_sorry_file_cannot_promote_to_research_graph() -> None:
    """Bitiş Kriteri: sorry içeren dosya ResearchGraph'a terfi edemiyor."""
    pol = SorryPolicy()
    assert pol.ALLOWED_IN_RESEARCH is False
    res = pol.check_promotion(LeanFile(JENSEN_WITH_SORRY))
    assert res.allowed is False
    assert "sorry" in (res.reason or "")
    assert "koşullu" in (res.hint or "")


def test_admit_axiom_unsafe_also_blocked() -> None:
    pol = SorryPolicy()
    for bad in ("theorem t : True := by admit", "axiom foo : False",
                "unsafe def x : Nat := 0", "@[implemented_by bar] def f : Nat := 0"):
        assert pol.check_promotion(bad).allowed is False, bad


def test_clean_file_promotes_and_comments_ignored() -> None:
    pol = SorryPolicy()
    clean = "-- sorry this is only a comment\ntheorem t : 1 + 1 = 2 := by norm_num\n"
    assert pol.check_promotion(LeanFile(clean)).allowed is True


def test_novelty_tiers_and_namespace() -> None:
    assert classify_novelty_tier("theorem t : 1 + 1 = 2 := by norm_num") == "NOVEL-1"
    assert classify_novelty_tier("def f (n : Nat) : Nat := n + 1\ntheorem t : f 0 = 1 := rfl") == "NOVEL-2"
    assert classify_novelty_tier(JENSEN_WITH_SORRY) == "NOVEL-3"

    wrapped = wrap_in_novel_namespace("import Mathlib\ndef f (n : Nat) : Nat := n")
    assert wrapped.startswith("import Mathlib")
    assert "namespace Reinmann.Novel" in wrapped and "end Reinmann.Novel" in wrapped
    assert ProofEngineer.isolate_novel_definitions("def g : Nat := 1").count("namespace Reinmann.Novel") == 1
    assert "NOVEL-2 POLICY" in ProofEngineer.build_task("c", allow_novel_definitions=True)
