"""tests/test_fidelity_audit.py — Özellik 2.7: DefinitionalFidelityAudit."""
from __future__ import annotations

from math import comb

from reinmann.verify.novel_math import DefinitionalFidelityAudit, NovelDefinition

GOOD = ("noncomputable def jensenPoly (d n : Nat) (gamma : Nat -> Real) : Polynomial Real :=\n"
        "  Finset.sum (Finset.range (d + 1)) (fun j => (Nat.choose d j : Real) * gamma (n + j) * Polynomial.X ^ j)")
BAD = GOOD.replace("Finset.range (d + 1)", "Finset.range d")


def test_correct_definition_passes() -> None:
    res = DefinitionalFidelityAudit().audit(NovelDefinition(name="jensenPoly", lean_code=GOOD))
    assert res.passed is True


def test_off_by_one_definition_rejected() -> None:
    res = DefinitionalFidelityAudit().audit(NovelDefinition(name="jensenPoly", lean_code=BAD))
    assert res.passed is False
    assert res.action == "FIX_DEFINITION_BEFORE_PROMOTION"
    assert "Tanım sapması" in (res.reason or "")


def test_numerical_cross_check_failure() -> None:
    # Literatürde karşılığı yok -> sadece sayısal kontrol; hatalı uygulama yakalanır
    nd = NovelDefinition(
        name="binomSum",
        eval_fn=lambda n: sum(comb(n, k) for k in range(n)),   # n dahil edilmemiş (hata)
        reference_fn=lambda n: 2 ** n,
    )
    res = DefinitionalFidelityAudit().audit(nd)
    assert res.passed is False
    assert res.reason == "Sayısal çapraz-kontrol başarısız"

    ok = NovelDefinition(name="binomSum",
                         eval_fn=lambda n: sum(comb(n, k) for k in range(n + 1)),
                         reference_fn=lambda n: 2 ** n)
    assert DefinitionalFidelityAudit().audit(ok).passed is True


def test_verifier_integration_and_expanded_standard_definitions() -> None:
    from reinmann.agents.researcher.agent import Researcher
    from reinmann.agents.verifier.agent import Verifier

    verifier = Verifier()
    researcher = Researcher()

    # Robin eşitsizliğinde n >= 5041 yerine n >= 1 yazılması yakalanmalı
    bad_robin = NovelDefinition(
        name="robinInequality",
        lean_code="def robinInequality (n : Nat) (h : n >= 1) : Prop := sigma n < exp gamma * n * log (Real.log n)",
    )
    res_bad = verifier.audit_novel_definition(bad_robin, researcher=researcher)
    assert res_bad.passed is False
    assert res_bad.action == "FIX_DEFINITION_BEFORE_PROMOTION"

    good_robin = NovelDefinition(
        name="robinInequality",
        lean_code="def robinInequality (n : Nat) (h : n >= 5041) : Prop := sigma n < exp gamma * n * log (Real.log n)",
    )
    res_good = verifier.audit_novel_definition(good_robin, researcher=researcher)
    assert res_good.passed is True

