"""
tests/unit/test_all_eleven_agents_envelopes.py

Verifies constitutional metadata, prompt/schema registration, build_task(),
ALLOWED_EMITTERS / spec/event_contract.json compliance, CoreEvent envelope
provenance, and deterministic Graph.apply folding (0 dead-letters) across
ALL 11 constitutional roles + ProofChecker.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from reinmann.agents.proof_checker.agent import ProofChecker
from reinmann.agents.registry import ROLES, build, implemented
from reinmann.core.event import ALLOWED_EMITTERS, PROVENANCE_FIELDS, Event as CoreEvent, _get
from reinmann.graph import fold

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "spec"


class TestAllElevenAgentsEnvelopes(unittest.TestCase):
    """Unified constitutional contract checks for all 11 roles."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.roles_spec = json.loads((SPEC / "roles.json").read_text(encoding="utf-8"))
        cls.contract_spec = json.loads((SPEC / "event_contract.json").read_text(encoding="utf-8"))
        cls.catalog_by_id = {c["id"]: c for c in cls.contract_spec["catalog"]}

    def test_all_eleven_roles_registered_and_implemented(self) -> None:
        expected_eleven = {
            "R:ORCHESTRATOR",
            "R:REPORTER",
            "R:RESEARCHER",
            "R:HYPOTHESIS_GENERATOR",
            "R:SKEPTIC",
            "R:MATHEMATICIAN",
            "R:ADVERSARY",
            "R:EXPERIMENTALIST",
            "R:VERIFIER",
            "R:PROOF_ENGINEER",
            "R:LIBRARY_CURATOR",
        }
        self.assertEqual(set(ROLES.keys()), expected_eleven)
        self.assertEqual(set(implemented()), expected_eleven)

    def test_reporter_schema_name_matches_roles_yaml(self) -> None:
        reporter = build("R:REPORTER", agent_id="REP-CHK")
        self.assertEqual(reporter.SCHEMA_NAME, "research_report")
        self.assertEqual(reporter.PROMPT_NAME, "reporter")

    def test_output_events_allowed_in_event_contract(self) -> None:
        for role_id in ROLES:
            with self.subTest(role=role_id):
                agent = build(role_id, agent_id=f"T-{role_id.replace(':', '-')}")
                self.assertTrue(agent.OUTPUT_EVENTS, f"{role_id} has empty OUTPUT_EVENTS")
                for etype in agent.OUTPUT_EVENTS:
                    self.assertIn(etype, self.catalog_by_id, f"{etype} missing from event_contract.json")
                    allowed = self.catalog_by_id[etype]["emits"]
                    self.assertTrue(
                        role_id in allowed or "R:*" in allowed,
                        f"{role_id} not permitted to emit {etype} (allowed={allowed})",
                    )
                    self.assertIn(etype, ALLOWED_EMITTERS)

    def test_eleven_agents_build_task_to_events_and_fold_zero_dead_letters(self) -> None:
        cases: list[tuple[str, str, dict]] = [
            (
                "R:ORCHESTRATOR",
                build("R:ORCHESTRATOR").build_task(target_id="RH-G1", action="evaluate_trigger"),
                {"event_type": "E:TaskAllocated", "target_id": "RH-G1", "assignee": "R:RESEARCHER"},
            ),
            (
                "R:RESEARCHER",
                build("R:RESEARCHER").build_task(
                    topic="De Bruijn-Newman heat flow",
                    sources=["de Bruijn 1950"],
                    known_failures=["naive backward heat divergence"],
                ),
                {
                    "finding": "Heat flow preserves real zeros for Lambda >= 0",
                    "basis": "Fourier integral kernel positivity",
                    "sources": ["de Bruijn 1950"],
                    "related_to": ["RH-G1"],
                    "new_direction": "Check discrete strip windings on [14, 26]",
                    "assumptions": ["Polya-type growth bound"],
                    "uncertainties": [],
                    "experiment_suggestion": "certified_zero_count(14, 26)",
                    "known_failures": ["naive backward heat divergence"],
                    "progress": {"step": "lead_extracted"},
                },
            ),
            (
                "R:HYPOTHESIS_GENERATOR",
                build("R:HYPOTHESIS_GENERATOR").build_task(
                    lead_summary="Z(t) has exact simple sign changes at first three zeros",
                    derived_from=["LEAD-1"],
                ),
                {
                    "claim": "Hardy Z has simple zeros near 14.1347, 21.0220, 25.0109",
                    "conditions": ["t in [14, 26]", "sigma = 1/2"],
                    "assumptions": ["Functional equation of Riemann xi"],
                    "derived_from": ["LEAD-1"],
                    "possible_approach": ["Argument principle + Arb enclosure"],
                    "uncertainties": [],
                    "testable_prediction": "Exactly 3 zeros in [14, 26]",
                    "status": "PENDING_SKEPTIC",
                },
            ),
            (
                "R:SKEPTIC",
                build("R:SKEPTIC").build_task(
                    target_id="HYP-RH1",
                    claim="Hardy Z has 3 simple zeros in [14, 26]",
                    conditions=["t in [14, 26]"],
                    assumptions=["xi(s) = xi(1-s)"],
                ),
                {
                    "target_id": "HYP-RH1",
                    "status": "ACCEPTED",
                    "supported_by": ["Arb ball arithmetic", "Argument principle"],
                    "problems": [],
                    "source_check": {"status": "not_checked", "notes": "Cite Platt-Trudgian"},
                    "next_action": "Send to Mathematician for formal derivation",
                },
            ),
            (
                "R:MATHEMATICIAN",
                build("R:MATHEMATICIAN").build_task(
                    claim="n^2 - 4 > 0 for all integers n >= 3",
                    accepted=["Order axioms on Z"],
                ),
                {
                    "claim": "n^2 - 4 > 0 for all integers n >= 3",
                    "assumptions": ["n >= 3"],
                    "steps": [
                        {"n": 1, "text": "n^2 - 4 = (n - 2)(n + 2)", "justification": "ring"},
                        {"n": 2, "text": "n >= 3 -> n - 2 >= 1 > 0 and n + 2 >= 5 > 0", "justification": "order"},
                    ],
                },
            ),
            (
                "R:ADVERSARY",
                build("R:ADVERSARY").build_task(
                    claim="n^2 - 4 > 0 for all integers n >= 3",
                    steps=["n^2 - 4 = (n - 2)(n + 2)", "both positive"],
                    target_id="CLM-RH1",
                ),
                {
                    "target_id": "CLM-RH1",
                    "status": "NO_DEFECT_IN_SCOPE",
                    "scope": {
                        "classes_attempted": sorted(fold.MACHINE),
                        "steps_examined": 2,
                        "boundary_cases_tested": 2,
                    },
                    "findings": [],
                    "recommended_revision": "",
                },
            ),
            (
                "R:EXPERIMENTALIST",
                build("R:EXPERIMENTALIST").build_task(
                    expression="HardyZ(t)",
                    task_type="certified_zero_count",
                    lower=14,
                    upper=26,
                ),
                {
                    "expression": "HardyZ(t) on [14, 26]",
                    "certified_count": 3,
                    "counterexamples_found": False,
                },
            ),
            (
                "R:VERIFIER",
                build("R:VERIFIER").build_task(
                    target_id="CLM-RH1",
                    proof_chain=["factor", "positivity"],
                    attacks_summary=["6/6 MACHINE + boundary cases clean"],
                    claim="n^2 - 4 > 0 for n >= 3",
                ),
                {
                    "target_id": "CLM-RH1",
                    "verdict": "FULL_SOLUTION_CANDIDATE",
                    "coverage_ledger": {"classes": sorted(fold.MACHINE)},
                    "surviving_claims": [{"id": "CLM-RH1", "status": "verified_step"}],
                    "refuted_claims": [],
                    "critical_assumptions": ["n >= 3"],
                    "new_lemmas": ["L:FACTOR_POS"],
                },
            ),
            (
                "R:PROOF_ENGINEER",
                build("R:PROOF_ENGINEER").build_task(
                    claim="n^2 - 4 > 0 for n >= 3",
                    steps=["nlinarith"],
                    target_id="CLM-PE1",
                ),
                {
                    "target_id": "CLM-PE1",
                    "theorem_name": "sq_sub_four_pos",
                    "statement_lean": "theorem sq_sub_four_pos (n : Int) (h : n >= 3) : n^2 - 4 > 0",
                    "lean_code": "theorem sq_sub_four_pos (n : Int) (h : n >= 3) : n^2 - 4 > 0 := by nlinarith\n",
                    "imports": [],
                    "sorry_free": True,
                    "ready_for_kernel": True,
                },
            ),
            (
                "R:LIBRARY_CURATOR",
                build("R:LIBRARY_CURATOR").build_task(
                    failures=["boundary missing at n=2"],
                    established_results=["sq_sub_four_pos"],
                ),
                {
                    "pattern": "Missing boundary guard for small integers",
                    "instances": ["CLM-OLD"],
                    "detector": "check_lower_bound",
                    "prevention_check": ["Test n=0,1,2,3"],
                    "technique": "Factorization + sign analysis",
                    "reusable_lemmas": [
                        {"statement": "n >= 3 -> n^2 - 4 > 0", "proof_id": "P-PE1", "applies_to": ["Int"]}
                    ],
                    "training_pairs_eligible": [
                        {"question": "Prove n^2-4>0 for n>=3", "evidence": "kernel_checked", "verified": True}
                    ],
                },
            ),
            (
                "R:REPORTER",
                build("R:REPORTER").build_task(
                    solved=["CLM-RH1"],
                    open_nodes=["CLM-PE1#LEAN"],
                    failures=[],
                ),
                {
                    "target_id": "REP-RH1",
                    "finding": "Milestone loop completed cleanly",
                    "merged_lemmas": ["L:FACTOR_POS"],
                    "partial_result": {"id": "PR-RH1", "statement": "n^2 - 4 > 0 for n >= 3"},
                },
            ),
        ]

        g = fold.Graph()
        seen_roles: set[str] = set()
        for idx, (role_id, task_str, sample_payload) in enumerate(cases, 1):
            seen_roles.add(role_id)
            agent = build(role_id, agent_id=f"AG-{idx:02d}")
            self.assertIsInstance(task_str, str)
            self.assertTrue(len(task_str) > 10, f"{role_id}.build_task returned too-short task")

            events = agent.to_events(
                sample_payload,
                node_id=f"N-{idx:02d}",
                correlation_id="CORR-E2E",
            )
            self.assertTrue(events, f"{role_id}.to_events returned no events")
            for ev in events:
                self.assertIsInstance(ev, CoreEvent)
                d = ev.to_dict()
                self.assertEqual(d["actor"]["role"], role_id)
                for pf in PROVENANCE_FIELDS:
                    self.assertNotIn(_get(d, pf), (None, ""), f"{role_id} missing provenance field {pf}")
                g.apply(d)

        self.assertEqual(seen_roles, set(ROLES.keys()))
        self.assertEqual(g.conflicts, [], f"Unexpected fold conflicts: {g.conflicts}")
        self.assertEqual(g.dead_letters, [], f"Unexpected dead letters: {g.dead_letters}")
        # Verify ProofEngineer advanced N-09#LEAN to S:FORMALIZED and Adversary marked N-06 S:ATTACKED_CLEAN
        self.assertEqual(g.status.get("N-06"), "S:ATTACKED_CLEAN")
        self.assertEqual(g.status.get("N-09#LEAN"), "S:FORMALIZED")
        # Verify ProofChecker class constants match constitution
        self.assertEqual(ProofChecker.ROLE, "PROOF_CHECKER")


if __name__ == "__main__":
    unittest.main()
