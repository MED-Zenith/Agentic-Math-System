"""
tests/test_gap_tracker.py — Unit Tests for GapTracker & Priority Queue (Task 13.2)
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from reinmann.memory.gap_tracker import GapTracker


class TestGapTracker(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_gaps.db"
        self.tracker = GapTracker(db_path=self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_01_record_new_gap_and_increment(self) -> None:
        """New gap inserted with attempt_count=1, subsequent record increments attempt_count."""
        prob = "De Bruijn-Newman constant Lambda <= 0"
        lemma = "Uniform tail decay of H_t(z) on critical strip"

        # 1st attempt
        gap = self.tracker.record_gap(
            problem=prob,
            missing_lemma=lemma,
            flaw_mechanism="Missing uniform bound for t in (0, 1/2)",
            episode_id="ep_001",
        )
        self.assertEqual(gap.attempt_count, 1)
        self.assertEqual(gap.status, "OPEN")
        self.assertEqual(gap.last_attempt_episode, "ep_001")
        self.assertIn("Missing uniform bound", gap.flaw_mechanism or "")

        # 2nd attempt
        gap2 = self.tracker.record_gap(
            problem=prob,
            missing_lemma=lemma,
            episode_id="ep_002",
        )
        self.assertEqual(gap2.id, gap.id)
        self.assertEqual(gap2.attempt_count, 2)
        self.assertEqual(gap2.last_attempt_episode, "ep_002")
        self.assertEqual(gap2.status, "OPEN")

    def test_02_auto_abandon_at_five_attempts(self) -> None:
        """Tuzak 1 Mitigation: 5 attempts should transition status to ABANDONED."""
        prob = "Intractable deduction step"
        lemma = "Unprovable bridge hypothesis"

        for i in range(1, 5):
            rec = self.tracker.record_gap(problem=prob, missing_lemma=lemma, episode_id=f"ep_{i}")
            self.assertEqual(rec.attempt_count, i)
            self.assertEqual(rec.status, "OPEN")

        # 5th attempt
        rec5 = self.tracker.record_gap(problem=prob, missing_lemma=lemma, episode_id="ep_5")
        self.assertEqual(rec5.attempt_count, 5)
        self.assertEqual(rec5.status, "ABANDONED")

        # ABANDONED gaps should not be returned in priority queue
        priority_gaps = self.tracker.get_priority_gaps()
        self.assertEqual(len(priority_gaps), 0)

    def test_03_priority_ordering(self) -> None:
        """Gaps ordered by attempt_count ASC (fewest attempts first)."""
        self.tracker.record_gap(problem="Problem A", missing_lemma="Lemma A1")
        # Bump Problem A to 2 attempts
        self.tracker.record_gap(problem="Problem A", missing_lemma="Lemma A1")

        # Problem B has 1 attempt
        self.tracker.record_gap(problem="Problem B", missing_lemma="Lemma B1")

        gaps = self.tracker.get_priority_gaps(limit=5)
        self.assertEqual(len(gaps), 2)
        # Fewest attempts first -> Problem B before Problem A
        self.assertEqual(gaps[0].problem_signature, "Problem B")
        self.assertEqual(gaps[0].attempt_count, 1)
        self.assertEqual(gaps[1].problem_signature, "Problem A")
        self.assertEqual(gaps[1].attempt_count, 2)

    def test_04_mark_resolved(self) -> None:
        """Marking a gap as resolved removes it from priority queue."""
        gap = self.tracker.record_gap(problem="Xi symmetry", missing_lemma="Functional equation reflection")
        self.assertEqual(len(self.tracker.get_priority_gaps()), 1)

        success = self.tracker.mark_resolved("Xi symmetry", "Functional equation reflection")
        self.assertTrue(success)
        self.assertEqual(len(self.tracker.get_priority_gaps()), 0)

        # Non-existent resolve returns False
        self.assertFalse(self.tracker.mark_resolved("Non-existent", "Non-existent"))

    def test_05_format_for_prompt(self) -> None:
        """Prompt formatting generates readable context string."""
        empty_prompt = self.tracker.format_for_prompt()
        self.assertEqual(empty_prompt, "")

        self.tracker.record_gap(
            problem="Hardy Z-function positivity",
            missing_lemma="Gram point sign alternation",
            flaw_mechanism="Sign pattern breakdown near t=100",
        )
        prompt_str = self.tracker.format_for_prompt()
        self.assertIn("OPEN GAPS requiring attention", prompt_str)
        self.assertIn("Hardy Z-function positivity", prompt_str)
        self.assertIn("Gram point sign alternation", prompt_str)
        self.assertIn("(attempted 1x)", prompt_str)

    def test_06_increment_gap_attempt_abandons_at_five(self) -> None:
        """increment_gap_attempt increments by gap_id and transitions to ABANDONED at 5."""
        gap = self.tracker.record_gap(
            problem="Intractable Bridge",
            missing_lemma="Missing bridge lemma",
            episode_id="run_1",
        )
        self.assertEqual(gap.attempt_count, 1)
        for expected in (2, 3, 4):
            rec = self.tracker.increment_gap_attempt(gap.id, episode_id=f"run_{expected}")
            self.assertIsNotNone(rec)
            self.assertEqual(rec.attempt_count, expected)
            self.assertEqual(rec.status, "OPEN")

        rec5 = self.tracker.increment_gap_attempt(gap.id, episode_id="run_5")
        self.assertIsNotNone(rec5)
        self.assertEqual(rec5.attempt_count, 5)
        self.assertEqual(rec5.status, "ABANDONED")
        self.assertEqual(len(self.tracker.get_priority_gaps()), 0)


if __name__ == "__main__":
    unittest.main()
