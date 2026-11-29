"""
tests/test_phase8_feedback_loop.py — Unit Tests for Discovery Feedback Loop & Retry Strategy
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from reinmann.memory.discovery_journal import DiscoveryJournal, JournalEntry
from reinmann.memory.episode_store import EpisodeState, EpisodeStore
from reinmann.orchestrator.agent_loop import AgentLoop
from reinmann.orchestrator.turn_budget import TurnBudgetManager


class TestPhase8FeedbackLoop(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_feedback.db"
        self.journal = DiscoveryJournal(db_path=self.db_path)
        self.ep_store = EpisodeStore(db_path=self.db_path)
        self.loop = AgentLoop(
            episode_store=self.ep_store,
            discovery_journal=self.journal,
            budget_manager=TurnBudgetManager(max_turns=5),
            max_retries_per_claim=3,
        )

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_similar_past_failures_retrieval(self) -> None:
        """DiscoveryJournal should find relevant entries matching query keywords."""
        self.journal.add_entry(
            JournalEntry(
                entry_id="JOURN_EULER_FAIL",
                episode_id="EP_OLD_01",
                role="R:MATHEMATICIAN",
                entry_type="FAILED_ROUTE",
                summary="Euler product diverges when applied inside the critical strip.",
                details={"topic": "Euler product"},
                related_claim_ids=["CLAIM_EULER"],
                severity="HIGH",
            )
        )
        self.journal.add_entry(
            JournalEntry(
                entry_id="JOURN_POLY_FAIL",
                episode_id="EP_OLD_02",
                role="R:VERIFIER",
                entry_type="OBSTACLE",
                summary="Polynomial roots escape to complex plane at t < -0.5.",
                details={"topic": "Root collision"},
                related_claim_ids=["CLAIM_POLY"],
                severity="MEDIUM",
            )
        )

        similar = self.journal.get_similar_past_failures("divergence in Euler product on critical strip")
        self.assertGreaterEqual(len(similar), 1)
        self.assertEqual(similar[0].entry_id, "JOURN_EULER_FAIL")

    def test_retry_strategy_recovers_after_firewall_rejection(self) -> None:
        """AgentLoop should capture firewall rejection, inject it into prompt, and allow model to correct."""
        calls = []

        def responsive_mock_llm(prompt: str, ctx: dict) -> str:
            calls.append((prompt, ctx))
            turn = ctx["turn"]

            if turn == 1:
                # Turn 1: Emit an implicit RH violation (NC-9)
                return json.dumps({
                    "episode_id": "EP_RETRY_01",
                    "role": "R:MATHEMATICIAN",
                    "scratchpad": "First pass reasoning.",
                    "claims": [
                        {
                            "claim_id": "CLM_BAD_01",
                            "type": "LEMMA",
                            "statement": "From this flow, all zeros lie on critical line.",
                            "definition_hash": "a1b2c3d4e5f67890123456789012345678901234567890123456789012345678",
                            "assumptions": [],
                            "formal_intent": "",
                            "tool_requests": [],
                            "lean_statement_attempt": None,
                        }
                    ],
                    "self_check": {
                        "implicit_rh_detected": False,
                        "circular_dependency_detected": False,
                        "required_lemmas": [],
                        "definition_hash_stable": True,
                    },
                })
            else:
                # Turn 2: Notice rejection in prompt and fix the statement into a sound conditional
                self.assertIn("PREVIOUS REJECTION FEEDBACK", prompt)
                self.assertIn("ImplicitRHViaZeroDistributionError", prompt)
                return json.dumps({
                    "episode_id": "EP_RETRY_01",
                    "role": "R:MATHEMATICIAN",
                    "scratchpad": "Corrected reasoning: conditioning on RH rather than assuming it unconditionally.",
                    "claims": [
                        {
                            "claim_id": "CLM_FIXED_01",
                            "type": "KNOWN_CONDITIONAL_ON_RH",
                            "statement": "Under RH, root density matches critical line asymptotics.",
                            "definition_hash": "a1b2c3d4e5f67890123456789012345678901234567890123456789012345678",
                            "assumptions": ["Riemann Hypothesis"],
                            "formal_intent": "",
                            "tool_requests": [],
                            "lean_statement_attempt": None,
                        }
                    ],
                    "self_check": {
                        "implicit_rh_detected": False,
                        "circular_dependency_detected": False,
                        "required_lemmas": [],
                        "definition_hash_stable": True,
                    },
                })

        result = self.loop.run_episode(
            episode_id="EP_RETRY_01",
            target_hypothesis="Analyze critical line zero density",
            llm_generator=responsive_mock_llm,
        )

        self.assertEqual(result.final_state, EpisodeState.COMPLETED)
        self.assertEqual(result.turns_completed, 2)
        self.assertIn("CLM_FIXED_01", result.promoted_claims)
        self.assertEqual(len(result.obstacles_encountered), 1)

    def test_max_retries_exceeded_fails_gracefully(self) -> None:
        """Persistent violations exceeding max_retries should terminate episode as FAILED."""
        stubborn_error_response = {
            "episode_id": "EP_STUBBORN_01",
            "role": "R:MATHEMATICIAN",
            "scratchpad": "Premature boxed answer: \\boxed{1}",
            "claims": [],
            "self_check": {
                "implicit_rh_detected": False,
                "circular_dependency_detected": False,
                "required_lemmas": [],
                "definition_hash_stable": True,
            },
        }

        def stubborn_mock_llm(prompt: str, ctx: dict) -> str:
            return json.dumps(stubborn_error_response)

        result = self.loop.run_episode(
            episode_id="EP_STUBBORN_01",
            target_hypothesis="Find closed form solution",
            llm_generator=stubborn_mock_llm,
        )

        self.assertEqual(result.final_state, EpisodeState.FAILED)
        self.assertGreaterEqual(result.turns_completed, 3)
        self.assertIn("MAX_RETRIES_EXCEEDED", result.outcome)


if __name__ == "__main__":
    unittest.main()
