"""
tests/test_certified_range_counting.py — Phase 1 continuation (Round 16).

Covers the wide-range automation of the certified zero counter:
  * count_zeros_in_range: panel partition, honest UNKNOWN reporting, budget guard;
  * tall single-panel regression for the R16 soundness fix (reverse-oriented
    boundary sides — top H and left V — must subdivide on absolute spans; the
    pre-fix engine folded long descending sides mod 2*pi and returned 0 instead
    of 1 for single panels of height >= ~5 straddling a zero);
  * sign_scan + line_inventory coupled cross-check;
  * agent pipeline hook: Mathematician.request_zero_inventory ->
    Experimentalist 'certified_zero_count' -> EXPERIMENT_COMPLETED event whose
    payload is formatter-clean (leak detector passes).

Ranges are chosen so the whole module stays in the seconds range.
"""
from __future__ import annotations

import json
import unittest
import pytest

from flint import fmpq

from reinmann.agents.experimentalist.agent import Experimentalist
from reinmann.agents.mathematician.agent import Mathematician

pytestmark = pytest.mark.slow
from reinmann.bus.events import EventType
from reinmann.verify.certified_isolation import (
    BudgetExhausted,
    CertifiedIsolator,
    IsolationError,
    rational_from,
)

S_LO, S_HI = fmpq(2, 5), fmpq(3, 5)


def q_of(text: str) -> "fmpq":
    p, q = text.split("/")
    return fmpq(int(p), int(q))


class TestStripCounting(unittest.TestCase):
    """Automated panelized counting on tame ranges (fast, shared)."""

    @classmethod
    def setUpClass(cls):
        cls.iso = CertifiedIsolator()
        cls.one = cls.iso.count_zeros_in_range(S_LO, S_HI, fmpq(14), fmpq(15))
        cls.zero = cls.iso.count_zeros_in_range(S_LO, S_HI, fmpq(15), fmpq(20))
        cls.two = cls.iso.count_zeros_in_range(S_LO, S_HI, fmpq(20), fmpq(26))

    def test_first_zero_interval_exactly_one(self):
        self.assertTrue(self.one["fully_certified"])
        self.assertEqual(self.one["certified_count"], 1)

    def test_zero_free_control_interval(self):
        self.assertTrue(self.zero["fully_certified"])
        self.assertEqual(self.zero["certified_count"], 0)

    def test_two_zero_interval(self):
        self.assertTrue(self.two["fully_certified"])
        self.assertEqual(self.two["certified_count"], 2)

    def test_leaves_tile_the_range_exactly(self):
        for res in (self.one, self.zero, self.two):
            leaves = res["leaves"]
            self.assertTrue(leaves)
            width = sum((q_of(r["b"]) - q_of(r["a"]) for r in leaves), fmpq(0))
            self.assertEqual(width, q_of(res["b"]) - q_of(res["a"]))
            self.assertEqual(res["unknown_leaves"], 0)

    def test_degenerate_range_rejected(self):
        iso = CertifiedIsolator()
        with self.assertRaises(IsolationError):
            iso.count_zeros_in_range(S_LO, S_HI, fmpq(14), fmpq(14))


class TestTallPanelRegression(unittest.TestCase):
    """R16 soundness fix: single tall panels straddling a zero must count it."""

    def test_single_panel_14_20(self):
        iso = CertifiedIsolator()
        r = iso.count_zeros_in_range(S_LO, S_HI, fmpq(14), fmpq(20), panel_height=fmpq(6))
        self.assertEqual(r["initial_panels"], 1)
        self.assertTrue(r["fully_certified"])
        self.assertEqual(r["certified_count"], 1)

    def test_single_panel_19_24(self):
        iso = CertifiedIsolator()
        r = iso.count_zeros_in_range(S_LO, S_HI, fmpq(19), fmpq(24), panel_height=fmpq(5))
        self.assertEqual(r["initial_panels"], 1)
        self.assertTrue(r["fully_certified"])
        self.assertEqual(r["certified_count"], 1)


class TestBudgetAndHonesty(unittest.TestCase):
    def test_budget_exhaustion_raises_and_restores(self):
        iso = CertifiedIsolator()
        with self.assertRaises(BudgetExhausted):
            iso.count_zeros_in_range(
                S_LO, S_HI, fmpq(14), fmpq(20), panel_height=fmpq(1), eval_budget=50
            )
        self.assertEqual(iso.max_total_pieces, 400_000)


class TestSignScanAndInventory(unittest.TestCase):
    """Coupled strip count + critical-line sign scan with sound cross-check."""

    @classmethod
    def setUpClass(cls):
        cls.iso = CertifiedIsolator()
        cls.scan = cls.iso.sign_scan(fmpq(14), fmpq(16), samples=48)
        cls.inv = cls.iso.line_inventory(fmpq(14), fmpq(16), panel_height=fmpq(1), samples=48)
        cls.inv_two = cls.iso.line_inventory(fmpq(20), fmpq(26), panel_height=fmpq(1), samples=96)

    def test_sign_scan_finds_one_bracket(self):
        self.assertEqual(self.scan["bracket_count"], 1)
        self.assertEqual(self.scan["failures"], [])
        bracket = self.scan["sign_change_brackets"][0]
        self.assertEqual(bracket["sign_left"], -bracket["sign_right"])

    def test_inventory_single_zero_consistent(self):
        self.assertTrue(self.inv["strip_count"]["fully_certified"])
        self.assertEqual(self.inv["strip_count"]["certified_count"], 1)
        self.assertEqual(self.inv["sign_scan"]["bracket_count"], 1)
        self.assertTrue(self.inv["cross_check"]["consistent"])
        self.assertEqual(len(self.inv["artifact_hash"]), 64)

    def test_inventory_two_zeros_consistent(self):
        self.assertEqual(self.inv_two["strip_count"]["certified_count"], 2)
        self.assertEqual(self.inv_two["sign_scan"]["bracket_count"], 2)
        self.assertTrue(self.inv_two["cross_check"]["consistent"])

    def test_inventory_is_json_serializable(self):
        json.dumps(self.inv, sort_keys=True)


class TestRationalFrom(unittest.TestCase):
    def test_conversions(self):
        self.assertEqual(rational_from(14), fmpq(14))
        self.assertEqual(rational_from("7/2"), fmpq(7, 2))
        self.assertEqual(rational_from("14"), fmpq(14))
        self.assertEqual(rational_from(0.5), fmpq(1, 2))
        self.assertEqual(rational_from(fmpq(2, 5)), fmpq(2, 5))

    def test_bool_rejected(self):
        with self.assertRaises(TypeError):
            rational_from(True)


class TestPipelineIntegration(unittest.TestCase):
    """Mathematician -> Experimentalist certified_zero_count hook."""

    def test_mathematician_emits_well_formed_request(self):
        event = Mathematician().request_zero_inventory(14.0, 16.0)
        self.assertEqual(event.event_type, EventType.EXPERIMENT_REQUESTED)
        self.assertEqual(event.emitter, "R:MATHEMATICIAN")
        self.assertEqual(event.payload["task_type"], "certified_zero_count")
        params = event.payload["params"]
        self.assertEqual(params["a"], 14.0)
        self.assertEqual(params["b"], 16.0)

    def test_experimentalist_executes_certified_count(self):
        exp = Experimentalist()
        event = exp.execute_experiment(
            "R:MATHEMATICIAN",
            "certified_zero_count",
            "strip_inventory(sigma in [2/5, 3/5], t in [14, 16])",
            {"a": 14.0, "b": 16.0, "panel_height": 1},
        )
        self.assertEqual(event.event_type, EventType.EXPERIMENT_COMPLETED)
        self.assertFalse(event.payload["certified_proof"])  # epistemic constitution: never a proof
        result = event.payload["result"]
        self.assertEqual(result["kind"], "CERTIFIED_STRIP_INVENTORY")
        self.assertEqual(result["strip_count"], 1)
        self.assertTrue(result["fully_certified"])
        self.assertTrue(result["cross_check_consistent"])
        self.assertEqual(len(result["artifact_hash"]), 64)

    def test_forbidden_caller_rejected(self):
        exp = Experimentalist()
        with self.assertRaises(PermissionError):
            exp.execute_experiment("R:FORMATTER", "certified_zero_count", "x", {})

    def test_pipeline_text_content_is_leak_clean(self):
        """Model-facing prose must be leak-clean.

        Machine metadata (caller/emitter role ids such as 'R:MATHEMATICIAN') is by-design
        event scaffolding, not model-facing text; the detector intentionally flags those
        identifiers when they appear in generated prose, so only free-form content fields
        (expression, summary, verdict) are scanned here.
        """
        from scripts.run_nemotron_soak import detect_leak

        exp = Experimentalist()
        event = exp.execute_experiment(
            "R:MATHEMATICIAN",
            "certified_zero_count",
            "strip_inventory",
            {"a": 14.0, "b": 15.0, "panel_height": 1},
        )
        result = event.payload["result"]
        content_text = json.dumps(
            {
                "expression": event.payload["expression"],
                "summary": result["summary"],
                "verdict": event.payload["verdict"],
            },
            ensure_ascii=False,
        )
        has_leak, reason = detect_leak(content_text)
        self.assertFalse(has_leak, f"pipeline text content leaks: {reason}")


if __name__ == "__main__":
    unittest.main()
