"""tests/test_novelty_budget.py — Özellik 2.8: NoveltyBudgetGuard (+ Özellik 3 yer tutucu)."""
from __future__ import annotations

import pytest

from reinmann.flywheel import HarvestLayer
from reinmann.verify.novel_math import NoveltyBudgetGuard, ProofAttemptBudget


def test_limits() -> None:
    assert NoveltyBudgetGuard.MAX_NOVEL_DEFINITIONS_PER_LEMMA == 3
    assert NoveltyBudgetGuard.MAX_PROOF_DEPTH_WITHOUT_MATHLIB_REUSE == 15


def test_within_budget_allowed() -> None:
    g = NoveltyBudgetGuard()
    assert g.check(ProofAttemptBudget(["a", "b", "c"], 15)).allowed is True


def test_too_many_definitions_blocked() -> None:
    r = NoveltyBudgetGuard().check({"novel_definitions": [1, 2, 3, 4], "depth_without_mathlib": 0})
    assert r.allowed is False and "ara kavramları" in (r.hint or "")


def test_too_deep_blocked() -> None:
    r = NoveltyBudgetGuard().check(ProofAttemptBudget([], 16))
    assert r.allowed is False and "Mathlib" in (r.hint or "")


def test_harvest_layer_is_placeholder() -> None:
    h = HarvestLayer()
    assert h.IMPLEMENTED is False
    with pytest.raises(NotImplementedError, match="Faz 2'de aktifleşecek"):
        h.extract_positive_pairs()
    with pytest.raises(NotImplementedError, match="Faz 2'de aktifleşecek"):
        h.extract_dpo_pairs()
    with pytest.raises(NotImplementedError, match="Faz 2'de aktifleşecek"):
        h.harvest()

