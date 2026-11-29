"""ProofEngineer lean_package sozlesmesi.

Regresyon: `build_task` modelden `sorry_free` ve `ready_for_kernel`
istiyordu, fakat semada bu alanlar yoktu. Model alanlari atlayinca
`to_events` yoklugu True sayip kernel denetimi istiyordu.
"""
from __future__ import annotations

import json
from pathlib import Path

from reinmann.agents.proof_engineer.agent import ProofEngineer
from reinmann.core.schema import validate

SCHEMA = json.loads(
    (Path(__file__).resolve().parents[1]
     / "src" / "reinmann" / "agents" / "schemas" / "lean_package.json")
    .read_text(encoding="utf-8")
)


def _package(**overrides):
    data = {
        "type": "lean_package",
        "target_id": "N-1",
        "statement": "True",
        "lean_code": "theorem triv : True := by trivial\n",
        "imports": ["Mathlib"],
        "axioms_used": [],
        "kernel_status": "unchecked",
        "compile_error": "",
        "repair_note": "",
        "sorry_free": True,
        "ready_for_kernel": True,
    }
    data.update(overrides)
    return data


def _types(events):
    return [e.event_type for e in events]


def test_schema_requires_readiness_flags():
    errors = validate(_package(sorry_free=None, ready_for_kernel=None), SCHEMA)
    assert errors
    # None is not a boolean; both fields are rejected.
    assert any("sorry_free" in e for e in errors)
    assert any("ready_for_kernel" in e for e in errors)


def test_missing_ready_flag_does_not_reach_kernel_check():
    data = _package()
    data.pop("ready_for_kernel")
    events = ProofEngineer().to_events(data, node_id="N-MISSING")
    types = _types(events)
    assert "E:DefectReported" in types
    assert "E:KernelCheckRequested" not in types


def test_explicit_ready_flag_reaches_kernel_check():
    events = ProofEngineer().to_events(
        _package(), node_id="N-READY", start_version=1)
    types = _types(events)
    assert "E:KernelCheckRequested" in types
    assert "E:DefectReported" not in types


def test_theorem_name_falls_back_to_lean_code():
    data = _package()
    data.pop("theorem_name", None)
    events = ProofEngineer().to_events(
        data, node_id="N-NAME", start_version=1)
    formal = next(e for e in events
                  if e.event_type == "E:FormalizationRequested")
    assert formal.payload["theorem_name"] == "triv"
