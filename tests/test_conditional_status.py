"""tests/test_conditional_status.py — Özellik 2.6: S:KERNEL_CHECKED_CONDITIONAL + ConditionalEdge."""
from __future__ import annotations

import pytest

from reinmann.graph.model import ConditionalEdge, NodeStatus
from reinmann.verify.novel_math import mark_node_conditional


def test_node_status_values() -> None:
    assert NodeStatus.KERNEL_CHECKED_CONDITIONAL.value == "S:KERNEL_CHECKED_CONDITIONAL"
    assert NodeStatus.KERNEL_CHECKED.value == "S:KERNEL_CHECKED"
    assert NodeStatus.VERIFIED.value == "VERIFIED"  # eski değerler korunur


def test_conditional_edge_statuses() -> None:
    for st in ("ASSUMED", "UNPROVEN", "EXTERNAL"):
        e = ConditionalEdge("T1", "Turan_inequality_for_shift_n", st)
        assert e.to_dict()["axiom_status"] == st
    with pytest.raises(ValueError):
        ConditionalEdge("T1", "x", "PROVEN")


def test_mark_node_conditional_never_unconditional() -> None:
    node, edges = mark_node_conditional("T1", "J^{3,n} hyperbolic", {"turan_shift_n"})
    assert node.status == NodeStatus.KERNEL_CHECKED_CONDITIONAL
    assert node.status != NodeStatus.KERNEL_CHECKED
    assert len(edges) == 1 and edges[0].depends_on_axiom == "turan_shift_n"
    assert node.properties["depends_on_axioms"] == ["turan_shift_n"]
