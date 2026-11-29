"""
tests/test_phase10_telemetry.py — Test Suite for Telemetry, Metrics & Observability
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from reinmann.telemetry.metrics import EpisodeMetrics, TelemetryCollector


class TestTelemetry(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.log_dir = Path(self.tmp_dir.name) / "reports" / "telemetry"
        self.collector = TelemetryCollector(log_dir=self.log_dir)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_01_metrics_counters_and_rates(self) -> None:
        m = EpisodeMetrics(episode_id="EP_TEST_METRICS")
        self.assertEqual(m.firewall_rejection_rate, 0.0)
        self.assertEqual(m.tool_success_rate, 1.0)

        m.verified_nodes_count = 3
        m.firewall_rejections_count = 1
        self.assertAlmostEqual(m.firewall_rejection_rate, 0.25)

        m.tool_executions_count = 4
        m.tool_failures_count = 1
        self.assertAlmostEqual(m.tool_success_rate, 0.75)

    def test_02_collector_event_recording_and_jsonl_export(self) -> None:
        ep_id = "EP_TELEMETRY_01"

        # Record events
        self.collector.record_turn_event(
            episode_id=ep_id,
            turn_index=1,
            role="R:MATHEMATICIAN",
            event_type="GENERATE_PROBE",
            status="SUCCESS",
            tokens=450,
            duration_ms=120.5,
        )
        self.collector.record_verified_node(
            episode_id=ep_id,
            node_id="THM_DE_BRUIJN_01",
            statement="H_t satisfies heat equation",
            scope="SYMBOLIC_IDENTITY",
            verifier="CASOracle:SymPy-1.14.0",
            certificate_hash="abc123hash",
        )
        self.collector.record_firewall_rejection(
            episode_id=ep_id,
            claim_id="CLAIM_BAD_01",
            violation_type="ImplicitRHViaZeroDistributionError",
            statement="All zeros lie on critical line",
            reason="NC-9 violation",
        )
        self.collector.record_schema_violation(
            episode_id=ep_id,
            error_message="Missing required field 'statement'",
            raw_snippet="{'claim_id': 'X'}",
        )
        self.collector.record_tool_execution(
            episode_id=ep_id,
            engine="flint_arb",
            task="zero_isolation",
            success=True,
            duration_ms=45.2,
        )

        metrics = self.collector.get_metrics(ep_id)
        self.assertEqual(metrics.verified_nodes_count, 1)
        self.assertEqual(metrics.firewall_rejections_count, 1)
        self.assertEqual(metrics.schema_violations_count, 1)
        self.assertEqual(metrics.tool_executions_count, 1)
        self.assertEqual(metrics.tool_failures_count, 0)
        self.assertEqual(metrics.total_tokens, 450)

        # Export to JSON Lines
        jsonl_path = self.collector.export_events_jsonl(ep_id)
        self.assertTrue(jsonl_path.exists())

        lines = jsonl_path.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        parsed_event = json.loads(lines[0])
        self.assertEqual(parsed_event["episode_id"], ep_id)
        self.assertEqual(parsed_event["role"], "R:MATHEMATICIAN")

    def test_03_markdown_report_generation(self) -> None:
        ep_id = "EP_REPORT_TEST"
        self.collector.record_verified_node(
            episode_id=ep_id,
            node_id="NODE_P01",
            statement="H_t polynomial satisfies backward heat equation",
            scope="SYMBOLIC_IDENTITY",
            verifier="CASOracle:SymPy",
            certificate_hash="def456hash",
        )
        self.collector.record_firewall_rejection(
            episode_id=ep_id,
            claim_id="CLAIM_ERR_01",
            violation_type="NumericalEvidenceAsProofError",
            statement="Numerical roots verified on critical line",
            reason="NC-15 violation",
        )

        report = self.collector.generate_markdown_report(
            episode_id=ep_id,
            target_hypothesis="De Bruijn-Newman backward heat flow toy model",
            outcome="COMPLETED",
        )

        self.assertIn("# REINMANN Research Episode Report", report)
        self.assertIn("EP_REPORT_TEST", report)
        self.assertIn("De Bruijn-Newman backward heat flow toy model", report)
        self.assertIn("NODE_P01", report)
        self.assertIn("NumericalEvidenceAsProofError", report)
        self.assertIn("Epistemic Soundness Audit", report)

    def test_04_global_summary_aggregation(self) -> None:
        self.collector.record_verified_node(
            episode_id="EP_GLOBAL_A",
            node_id="NODE_A1",
            statement="stmt A1",
            scope="SYMBOLIC_IDENTITY",
            verifier="CASOracle",
        )
        self.collector.record_verified_node(
            episode_id="EP_GLOBAL_B",
            node_id="NODE_B1",
            statement="stmt B1",
            scope="LEAN_KERNEL",
            verifier="Lean4",
        )
        self.collector.record_firewall_rejection(
            episode_id="EP_GLOBAL_B",
            claim_id="CLAIM_B2",
            violation_type="DefinitionDriftError",
            statement="drifted definition",
        )

        summary = self.collector.get_global_summary()
        self.assertEqual(summary["total_episodes"], 2)
        self.assertEqual(summary["total_verified_nodes"], 2)
        self.assertEqual(summary["total_firewall_rejections"], 1)
