"""
tests/test_phase11_dry_run.py — Full Multi-Turn Dry Run & Proof of Execution
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from reinmann.llm.mock_provider import MockLLMProvider
from reinmann.memory.discovery_journal import DiscoveryJournal
from reinmann.memory.episode_store import EpisodeState, EpisodeStore
from reinmann.orchestrator.agent_loop import AgentLoop
from reinmann.orchestrator.turn_budget import TurnBudgetManager
from reinmann.telemetry.metrics import TelemetryCollector
from reinmann.tools.tool_executor import ToolExecutor


class TestPhase11DryRun(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_catalog.db"
        self.reports_dir = Path(__file__).resolve().parents[1] / "reports"
        self.reports_dir.mkdir(parents=True, exist_ok=True)

        self.episode_store = EpisodeStore(db_path=self.db_path)
        self.journal = DiscoveryJournal(db_path=self.db_path)
        self.telemetry = TelemetryCollector(log_dir=self.reports_dir)
        self.tool_executor = ToolExecutor()
        self.budget_manager = TurnBudgetManager(max_turns=5, max_tokens_per_episode=10000)

        self.agent_loop = AgentLoop(
            episode_store=self.episode_store,
            discovery_journal=self.journal,
            budget_manager=self.budget_manager,
            tool_executor=self.tool_executor,
            telemetry=self.telemetry,
            max_retries_per_claim=3,
        )

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_full_multi_turn_feedback_recovery_episode(self) -> None:
        """Executes a 2-turn research episode proving feedback loop, CAS tool execution, and proof promotion."""
        mock_provider = MockLLMProvider(scenario="de_bruijn_feedback_recovery")
        episode_id = "DRY_RUN_EPISODE_01"
        target_hypothesis = "Prove backward heat equation and zero dynamics for H_t polynomial"

        result = self.agent_loop.run_episode(
            episode_id=episode_id,
            target_hypothesis=target_hypothesis,
            llm_generator=mock_provider.generate,
            token_estimator=mock_provider.estimate_tokens,
            max_turns=5,
        )

        # 1. State Machine Completion Check
        self.assertEqual(result.final_state, EpisodeState.COMPLETED)
        self.assertEqual(result.turns_completed, 2)
        self.assertEqual(len(result.promoted_claims), 1)
        self.assertIn("LEMMA_HEAT_PDE_01", result.promoted_claims[0])

        # 2. Obstacle & Negative Control Verification
        self.assertEqual(len(result.obstacles_encountered), 1)
        self.assertIn("ImplicitRHViaZeroDistributionError", result.obstacles_encountered[0])

        # 3. Discovery Journal Memory Persistence
        journal_entries = self.journal.get_entries_for_episode(episode_id)
        self.assertGreaterEqual(len(journal_entries), 1)
        fw_entry = [e for e in journal_entries if e.entry_type == "OBSTACLE"][0]
        self.assertEqual(fw_entry.role, "R:VERIFIER")
        self.assertIn("ImplicitRHViaZeroDistributionError", fw_entry.summary)

        # 4. Turn 2 Feedback Prompt Verification
        self.assertEqual(len(mock_provider.call_history), 2)
        turn_2_prompt = mock_provider.call_history[1]["prompt"]
        self.assertIn("PREVIOUS REJECTION FEEDBACK", turn_2_prompt)
        self.assertIn("ImplicitRHViaZeroDistributionError", turn_2_prompt)

        # 5. Proof DAG Inspection
        promoted_node = self.agent_loop.proof_graph.get_node(result.promoted_claims[0])
        self.assertIsNotNone(promoted_node)
        self.assertEqual(promoted_node.properties.get("verification_scope"), "SYMBOLIC_IDENTITY")
        self.assertIn("CASOracle:SymPy", promoted_node.properties.get("verifier_identity", ""))
        self.assertEqual(len(promoted_node.properties.get("certificate_hash", "")), 64)

        # 6. Telemetry & Reporting Artifact Generation
        metrics = self.telemetry.get_metrics(episode_id)
        self.assertEqual(metrics.verified_nodes_count, 1)
        self.assertEqual(metrics.firewall_rejections_count, 1)
        self.assertEqual(metrics.tool_executions_count, 1)
        self.assertEqual(metrics.tool_failures_count, 0)

        # Export execution log files
        jsonl_path = self.reports_dir / "dry_run_episode_01.jsonl"
        self.telemetry.export_events_jsonl(episode_id, output_path=jsonl_path)
        self.assertTrue(jsonl_path.exists())

        md_path = self.reports_dir / "dry_run_episode_01.md"
        md_path.write_text(result.report, encoding="utf-8")
        self.assertTrue(md_path.exists())

        # Verify content of exported artifacts
        jsonl_lines = jsonl_path.read_text(encoding="utf-8").strip().splitlines()
        self.assertGreaterEqual(len(jsonl_lines), 2)

        md_content = md_path.read_text(encoding="utf-8")
        self.assertIn("# REINMANN Research Episode Report", md_content)
        self.assertIn("LEMMA_HEAT_PDE_01", md_content)
        self.assertIn("SYMBOLIC_IDENTITY", md_content)
