"""Verifier sozlesmesi: verdict ve kernel durumu tutarliligi.

Regresyon: yanlis bir iddianin curutulmesi FULL_SOLUTION_CANDIDATE olarak
etiketlenebiliyordu; ayrica kernel calismadan `kernel_checked` yazilabiliyordu.
"""
from __future__ import annotations

from reinmann.agents.verifier.agent import Verifier


def _package(verdict="FULL_SOLUTION_CANDIDATE", surviving=None, refuted=None):
    return {
        "type": "verifier_package",
        "target_id": "N-1",
        "verdict": verdict,
        "surviving_claims": surviving or [],
        "refuted_claims": refuted or [],
        "coverage_ledger": {
            "nodes_examined": 1,
            "nodes_total": 1,
            "classes_applied": ["A:INDEPENDENT_REBUILD"],
        },
    }


def _verdict(data):
    return Verifier(graph=None).to_events(
        data, node_id="N-1", start_version=1)[0].payload["verdict"]


def test_full_requires_kernel_checked_survivors():
    data = _package(surviving=[
        {"id": "S1", "statement": "step", "status": "attacked_no_defect"},
    ])
    assert _verdict(data) == "PARTIAL_RESULT"


def test_full_survives_with_kernel_checked_survivors():
    data = _package(surviving=[
        {"id": "S1", "statement": "step", "status": "kernel_checked"},
    ])
    assert _verdict(data) == "FULL_SOLUTION_CANDIDATE"


def test_target_in_refuted_claims_forces_refuted():
    data = _package(
        verdict="FULL_SOLUTION_CANDIDATE",
        surviving=[{"id": "S1", "statement": "step", "status": "kernel_checked"}],
        refuted=[{"id": "N-1", "reason": "counterexample", "evidence": "n=41"}],
    )
    assert _verdict(data) == "REFUTED"


def test_full_without_surviving_claims_is_unresolved():
    assert _verdict(_package()) == "UNRESOLVED"


def test_build_task_carries_claim_and_assumptions():
    task = Verifier.build_task(
        "N-1", proof_chain=["step"], attacks_summary=["attack"],
        claim="the claim", assumptions=["A1: n is natural"],
    )
    assert "CLAIM UNDER AUDIT: the claim" in task
    assert "A1: n is natural" in task
