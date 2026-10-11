"""
tests/pilot/test_de_bruijn_newman.py — Comprehensive 5-Scenario Pilot Pipeline Tests
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from reinmann.experiments.de_bruijn_newman_pilot import DeBruijnNewmanPipelineRunner
from reinmann.memory.discovery_journal import DiscoveryJournal


class TestDeBruijnNewmanPilot(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_pilot_journal.db"
        self.journal = DiscoveryJournal(db_path=self.db_path)
        self.runner = DeBruijnNewmanPipelineRunner(journal=self.journal)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_scenario_01_kernelless_lean_refused(self) -> None:
        """Senaryo 1 (GLM audit F2.2): vacuous 'by trivial' lean denemesi
        kernel ÇALIŞTIRILMADAN VERIFIED terfi yazamaz — AWAITING_KERNEL_CHECK.

        Eski davranış (hata mührü): statik metin denetimi geçen her lean_code
        doğrudan VERIFIED sayılıyordu. Yeni sözleşme: gerçek kernel-check'ten
        LEAN_KERNEL sertifikası gelmedikçe terfi reddedilir ve engel kaydı
        Journal'a düşer.
        """
        valid_payload = {
            "episode_id": "EP_PILOT_01",
            "role": "R:MATHEMATICIAN",
            "scratchpad": "Analyzing backward heat flow for polynomial H_t(x) = x^2 - 1 - 2*t.",
            "claims": [
                {
                    "claim_id": "CLAIM_TOY_01",
                    "type": "LEMMA",
                    "statement": "H_t(x) = x^2 - 1 - 2*t satisfies unit heat equation dt_H + dxx_H = 0.",
                    "definition_hash": "a1b2c3d4e5f67890123456789012345678901234567890123456789012345678",
                    "assumptions": [],
                    "formal_intent": "theorem heat_flow_residual_zero : True",
                    "tool_requests": [],
                    "lean_statement_attempt": "theorem heat_toy_lemma : True := by trivial",
                }
            ],
            "self_check": {
                "implicit_rh_detected": False,
                "circular_dependency_detected": False,
                "required_lemmas": [],
                "definition_hash_stable": True,
            },
        }

        res = self.runner.run_pipeline(
            raw_output=json.dumps(valid_payload),
            episode_id="EP_PILOT_01",
        )
        # Fail-closed: terfi YOK; kernel-check bekleniyor.
        self.assertEqual(res["status"], "AWAITING_KERNEL_CHECK")
        self.assertEqual(res["promoted_claims"], [])
        self.assertIn("CLAIM_TOY_01", res["awaiting_kernel_check"])

        # Proof DAG'a hiçbir düğüm yazılmamış olmalı.
        proof_node = self.runner.proof_graph.get_node("CLAIM_TOY_01")
        self.assertIsNone(proof_node)

        # Journal'da INV-01 engel kaydı olmalı.
        entries = self.journal.get_entries_for_episode("EP_PILOT_01")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].entry_type, "OBSTACLE")
        self.assertIn("Kernel-check", entries[0].summary)

    def test_scenario_02_implicit_rh_blocked_and_journaled(self) -> None:
        """Senaryo 2: Implicit RH içeren çıktı → Firewall engellemeli + Journal'a yazılmalı."""
        rh_payload = {
            "episode_id": "EP_PILOT_02",
            "role": "R:MATHEMATICIAN",
            "scratchpad": "Exploring zero distribution of perturbed polynomial.",
            "claims": [
                {
                    "claim_id": "CLAIM_RH_01",
                    "type": "LEMMA",
                    "statement": "From this polynomial flow, all zeros lie on critical line.",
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
        }

        res = self.runner.run_pipeline(
            raw_output=json.dumps(rh_payload),
            episode_id="EP_PILOT_02",
        )
        self.assertEqual(res["status"], "FIREWALL_BLOCKED")
        self.assertIn("ImplicitRHViaZeroDistributionError", res["exception_type"])

        # Discovery Journal'a kaydedildiğini doğrula
        entries = self.journal.get_entries_for_episode("EP_PILOT_02")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].entry_type, "OBSTACLE")
        self.assertEqual(entries[0].severity, "CRITICAL")
        self.assertIn("Firewall blocked claim", entries[0].summary)

    def test_scenario_03_schema_boxed_rejected_and_journaled(self) -> None:
        """Senaryo 3: Şema hatası (boxed içeren) → Validator reddetmeli + Journal'a yazılmalı."""
        bad_scratchpad_payload = {
            "episode_id": "EP_PILOT_03",
            "role": "R:MATHEMATICIAN",
            "scratchpad": "Premature conclusion: therefore \\boxed{\\Lambda = 0}.",
            "claims": [],
            "self_check": {
                "implicit_rh_detected": False,
                "circular_dependency_detected": False,
                "required_lemmas": [],
                "definition_hash_stable": True,
            },
        }

        res = self.runner.run_pipeline(
            raw_output=json.dumps(bad_scratchpad_payload),
            episode_id="EP_PILOT_03",
        )
        self.assertEqual(res["status"], "SCHEMA_REJECTED")
        self.assertIn("scratchpad", res["error"])

        # Discovery Journal'a yazıldığını doğrula
        entries = self.journal.get_entries_for_episode("EP_PILOT_03")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].entry_type, "OBSTACLE")
        self.assertIn("Schema validation failure", entries[0].summary)

    def test_scenario_04_euler_product_violation_blocked_and_journaled(self) -> None:
        """Senaryo 4: Euler product hatası (NC-11) → Firewall engellemeli + Journal'a yazılmalı."""
        euler_bad_payload = {
            "episode_id": "EP_PILOT_04",
            "role": "R:MATHEMATICIAN",
            "scratchpad": "Connecting polynomial zeros to zeta Euler product.",
            "claims": [
                {
                    "claim_id": "CLAIM_EULER_01",
                    "type": "LEMMA",
                    "statement": "Applying Euler product expansion on critical strip to approximate root motion.",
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
        }

        res = self.runner.run_pipeline(
            raw_output=json.dumps(euler_bad_payload),
            episode_id="EP_PILOT_04",
        )
        self.assertEqual(res["status"], "FIREWALL_BLOCKED")
        self.assertEqual(res["exception_type"], "EulerProductOutsideDomainError")

        # Discovery Journal'a yazıldığını doğrula
        entries = self.journal.get_entries_for_episode("EP_PILOT_04")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].entry_type, "OBSTACLE")
        self.assertIn("EulerProductOutsideDomainError", entries[0].details["exc_type"])

    def test_scenario_05_lean_sorry_rejected_and_journaled(self) -> None:
        """Senaryo 5: sorry içeren Lean formalizasyonu → Gate reddetmeli + Journal'a yazılmalı."""
        sorry_payload = {
            "episode_id": "EP_PILOT_05",
            "role": "R:MATHEMATICIAN",
            "scratchpad": "Attempting formalization with incomplete steps.",
            "claims": [
                {
                    "claim_id": "CLAIM_LEAN_01",
                    "type": "LEMMA",
                    "statement": "Real root preservation under backward heat flow.",
                    "definition_hash": "a1b2c3d4e5f67890123456789012345678901234567890123456789012345678",
                    "assumptions": [],
                    "formal_intent": "theorem root_preservation : True",
                    "tool_requests": [],
                    "lean_statement_attempt": "theorem root_preservation : True := by sorry",
                }
            ],
            "self_check": {
                "implicit_rh_detected": False,
                "circular_dependency_detected": False,
                "required_lemmas": [],
                "definition_hash_stable": True,
            },
        }

        res = self.runner.run_pipeline(
            raw_output=json.dumps(sorry_payload),
            episode_id="EP_PILOT_05",
        )
        self.assertEqual(res["status"], "FORMALIZATION_FAILED")
        self.assertIn("sorry", res["error"])

        # Discovery Journal'a yazıldığını doğrula
        entries = self.journal.get_entries_for_episode("EP_PILOT_05")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].entry_type, "FAILED_ROUTE")
        self.assertEqual(entries[0].role, "R:FORMALIZER")
        self.assertIn("Formalization rejected", entries[0].summary)


if __name__ == "__main__":
    unittest.main()
