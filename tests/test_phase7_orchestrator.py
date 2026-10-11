"""
tests/test_phase7_orchestrator.py — Unit Tests for Orchestrator State Machine & Turn Budget
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from reinmann.memory.discovery_journal import DiscoveryJournal
from reinmann.memory.episode_store import EpisodeRecord, EpisodeState, EpisodeStore
from reinmann.memory.gap_tracker import GapTracker
from reinmann.orchestrator.agent_loop import AgentLoop
from reinmann.orchestrator.turn_budget import TurnBudgetManager


class TestPhase7Orchestrator(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_orchestrator.db"
        # GLM audit M7: journal/gap_tracker varsayılanı ÜRETİM kataloğuydu —
        # testler temp DB'ye yazsın (REINMANN_STATE_DB yerine açık enjeksiyon).
        self.state_db = Path(self.tmp_dir.name) / "test_state.db"
        self.ep_store = EpisodeStore(db_path=self.db_path)
        self.budget_mgr = TurnBudgetManager(max_turns=5, max_tokens_per_episode=10000)
        self.loop = AgentLoop(
            episode_store=self.ep_store,
            budget_manager=self.budget_mgr,
            discovery_journal=DiscoveryJournal(db_path=self.state_db),
            gap_tracker=GapTracker(db_path=self.state_db),
        )

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_episode_store_persistence(self) -> None:
        """Episode record should persist and transition states accurately."""
        ep = EpisodeRecord(
            episode_id="EP_PERSIST_01",
            target_hypothesis="Prove root spacing bound",
            state=EpisodeState.PLANNING,
            max_turns=5,
        )
        self.ep_store.create_episode(ep)

        loaded = self.ep_store.get_episode("EP_PERSIST_01")
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.state, EpisodeState.PLANNING)

        # Update state and turn
        self.ep_store.record_turn("EP_PERSIST_01", 150, EpisodeState.VERIFY)
        updated = self.ep_store.get_episode("EP_PERSIST_01")
        self.assertEqual(updated.current_turn, 1)
        self.assertEqual(updated.total_tokens, 150)
        self.assertEqual(updated.state, EpisodeState.VERIFY)

    def test_turn_budget_manager(self) -> None:
        """Turn budget should halt execution when turns or tokens are exhausted."""
        can_proceed, _ = self.budget_mgr.can_proceed(current_turn=4, total_tokens=1000)
        self.assertTrue(can_proceed)

        # Max turns exceeded
        can_proceed, reason = self.budget_mgr.can_proceed(current_turn=5, total_tokens=1000)
        self.assertFalse(can_proceed)
        self.assertIn("Turn limiti aşıldı", reason)

        # Max tokens exceeded
        can_proceed, reason = self.budget_mgr.can_proceed(current_turn=2, total_tokens=12000)
        self.assertFalse(can_proceed)
        self.assertIn("token bütçesi aşıldı", reason)

    def test_kernelless_lean_attempt_is_refused(self) -> None:
        """GLM audit F2.2: kernelsiz lean denemesi VERIFIED terfi yazamaz (INV-01).

        Statik metin denetimi geçen 'theorem ... := by trivial' kodu, kernel-check
        ÇALIŞTIRILMADIĞI için terfi ettirilmemeli; bölüm fail-closed davranışla
        retry'lar tüketip FAILED'a düşmeli ve engel kaydı oluşturmalı.
        """
        kernelless_response = {
            "episode_id": "EP_SUCCESS_01",
            "role": "R:MATHEMATICIAN",
            "scratchpad": "Direct expansion of the heat equation.",
            "claims": [
                {
                    "claim_id": "CLM_VALID_01",
                    "type": "LEMMA",
                    "statement": "H_t(x) = x^2 - 1 - 2*t satisfies dt_H + dxx_H = 0.",
                    "definition_hash": "a1b2c3d4e5f67890123456789012345678901234567890123456789012345678",
                    "assumptions": [],
                    "formal_intent": "",
                    "tool_requests": [],
                    "lean_statement_attempt": "theorem heat_flow_valid : True := by trivial",
                }
            ],
            "self_check": {
                "implicit_rh_detected": False,
                "circular_dependency_detected": False,
                "required_lemmas": [],
                "definition_hash_stable": True,
            },
        }

        def mock_llm(prompt: str, ctx: dict) -> str:
            return json.dumps(kernelless_response)

        result = self.loop.run_episode(
            episode_id="EP_SUCCESS_01",
            target_hypothesis="Prove unit heat equation satisfaction",
            llm_generator=mock_llm,
        )

        # Fail-closed: terfi YOK, durum COMPLETED değil, engel kaydı var.
        self.assertNotIn("CLM_VALID_01", result.promoted_claims)
        self.assertNotEqual(result.final_state, EpisodeState.COMPLETED)
        self.assertTrue(
            any("kernel" in o.lower() for o in result.obstacles_encountered),
            f"kernel-check engeli kaydedilmeli; obstacles={result.obstacles_encountered}",
        )


if __name__ == "__main__":
    unittest.main()
