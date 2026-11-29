"""
tests/test_milestone_selection.py — Unit Tests for Milestone Intelligence & Exploration Budget (Task 13.3)
"""
from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

from reinmann.curriculum.milestones import (
    NOVEL_CONJECTURE_SEEDS,
    get_milestone_curriculum,
    get_novel_conjecture_seeds,
)
from reinmann.graph.model import NodeStatus
from reinmann.graph.research_graph import ResearchGraph, compute_mathematical_signature
from reinmann.memory.gap_tracker import GapTracker
from reinmann.orchestrator.agent_loop import select_next_milestone


class TestMilestoneSelection(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_gaps.db"
        self.gap_tracker = GapTracker(db_path=self.db_path)
        self.proof_dag = ResearchGraph()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_01_redundancy_avoidance(self) -> None:
        """Milestones with recent or saturated verified signatures are avoided in curriculum selection."""
        pool = [
            {
                "id": "M_TOY_HEAT",
                "title": "Toy Heat Model",
                "target_statement": "H_t(x) = x^2 - 1 - 2*t satisfies backward heat equation.",
                "prompt": "Verify toy model heat equation.",
            },
            {
                "id": "M_HARDY_ZEROS",
                "title": "Hardy Critical Line Zeros",
                "target_statement": "Hardy Z-function has infinitely many real zeros.",
                "prompt": "Verify Hardy Z zeros.",
            },
        ]

        toy_sig = compute_mathematical_signature(pool[0]["target_statement"])

        # Mark Toy Heat as verified 3 times in Proof DAG
        from reinmann.graph.model import GraphNode
        for i in range(3):
            self.proof_dag.add_node(
                GraphNode(
                    id=f"TOY_VERIFIED_{i}",
                    kind="LEMMA",
                    statement=pool[0]["target_statement"],
                    status=NodeStatus.VERIFIED,
                    properties={"signature": toy_sig},
                )
            )

        # Force curriculum selection (r = 0.90, interval [0.80, 1.0))
        class FixedRNG:
            def random(self) -> float:
                return 0.90

            def choice(self, seq):
                return seq[0]

        selected = select_next_milestone(
            proof_dag=self.proof_dag,
            gap_tracker=self.gap_tracker,
            milestone_pool=pool,
            rng=FixedRNG(),
        )

        # Toy Heat was verified 3 times; M_HARDY_ZEROS must be selected instead
        self.assertEqual(selected["id"], "M_HARDY_ZEROS")
        self.assertEqual(selected["selection_mode"], "CURRICULUM_POOL")

    def test_02_gap_priority(self) -> None:
        """When open gaps exist, 60% budget selects highest priority gap (fewest attempts)."""
        # Record gap 1 (attempted 2 times)
        self.gap_tracker.record_gap(
            problem="Problem Alpha",
            missing_lemma="Bridge Lemma 1",
            flaw_mechanism="Missing tail bound",
        )
        self.gap_tracker.record_gap(
            problem="Problem Alpha",
            missing_lemma="Bridge Lemma 1",
        )

        # Record gap 2 (attempted 1 time) -> higher priority!
        gap2 = self.gap_tracker.record_gap(
            problem="Problem Beta",
            missing_lemma="Bridge Lemma 2",
            flaw_mechanism="Unjustified interchange of limits",
        )

        # Force gap interval (r = 0.50, interval [0.20, 0.80))
        class FixedRNG:
            def random(self) -> float:
                return 0.50

            def choice(self, seq):
                return seq[0]

        selected = select_next_milestone(
            proof_dag=self.proof_dag,
            gap_tracker=self.gap_tracker,
            rng=FixedRNG(),
        )

        self.assertEqual(selected["selection_mode"], "GAP_CLOSURE")
        self.assertTrue(selected.get("is_gap_closure"))
        self.assertEqual(selected.get("gap_id"), gap2.id)
        self.assertIn("Bridge Lemma 2", selected["title"])

    def test_03_exploration_budget_distribution(self) -> None:
        """Exploration budget selects novel conjecture with 20% +/- 3% over 1000 draws."""
        rng = random.Random(20261008)
        total_trials = 1000
        novel_count = 0

        # Empty gaps to test novel (20%) vs curriculum (80%)
        for _ in range(total_trials):
            selected = select_next_milestone(
                proof_dag=self.proof_dag,
                gap_tracker=self.gap_tracker,
                rng=rng,
            )
            if selected.get("selection_mode") == "NOVEL_CONJECTURE":
                novel_count += 1

        proportion = novel_count / total_trials
        # Target: 20% +/- 3% (0.17 <= proportion <= 0.23)
        self.assertGreaterEqual(
            proportion,
            0.17,
            f"Novel selection proportion {proportion:.3f} was below lower bound 0.17",
        )
        self.assertLessEqual(
            proportion,
            0.23,
            f"Novel selection proportion {proportion:.3f} was above upper bound 0.23",
        )

    def test_04_novel_seeds_presence(self) -> None:
        """Curriculum defines at least 5 novel conjecture seeds."""
        self.assertGreaterEqual(len(NOVEL_CONJECTURE_SEEDS), 5)
        structured_seeds = get_novel_conjecture_seeds()
        self.assertGreaterEqual(len(structured_seeds), 5)
        for seed in structured_seeds:
            self.assertTrue(seed.get("is_novel"))
            self.assertEqual(seed.get("expected_status"), "OPEN")


if __name__ == "__main__":
    unittest.main()
