"""
tests/test_discovery_journal.py — Unit Tests for Discovery Journal Component
"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from reinmann.memory.discovery_journal import DiscoveryJournal, JournalEntry


class TestDiscoveryJournal(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_journal.db"
        self.journal = DiscoveryJournal(db_path=self.db_path)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_add_and_retrieve_entry(self) -> None:
        """Kayıt ekleme ve episode_id ile sorgulama doğrulanmalıdır."""
        entry = JournalEntry(
            entry_id="JOURN_01",
            episode_id="EP_TEST_01",
            role="R:MATHEMATICIAN",
            entry_type="FAILED_ROUTE",
            summary="Direct contour integration along critical strip failed due to pole singularity.",
            details={"t_param": 14.13, "singularity": "pole at s=1"},
            related_claim_ids=["CLAIM_101"],
            related_concept_ids=["CONCEPT_CONTOUR"],
            severity="HIGH",
        )
        returned_id = self.journal.add_entry(entry)
        self.assertEqual(returned_id, "JOURN_01")

        entries = self.journal.get_entries_for_episode("EP_TEST_01")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].entry_id, "JOURN_01")
        self.assertEqual(entries[0].summary, entry.summary)
        self.assertEqual(entries[0].details["singularity"], "pole at s=1")

    def test_filter_obstacles_and_failed_routes(self) -> None:
        """Engel (OBSTACLE) ve başarısız rota (FAILED_ROUTE) filtreleri çalışmalıdır."""
        e1 = JournalEntry(
            entry_id="JOURN_OBS_1",
            episode_id="EP_01",
            role="R:VERIFIER",
            entry_type="OBSTACLE",
            summary="Missing decay bound on horizontal segments.",
            severity="CRITICAL",
        )
        e2 = JournalEntry(
            entry_id="JOURN_OBS_2",
            episode_id="EP_01",
            role="R:SKEPTIC",
            entry_type="OBSTACLE",
            summary="Small spectral gap in toy model.",
            severity="LOW",
        )
        e3 = JournalEntry(
            entry_id="JOURN_ROUTE_1",
            episode_id="EP_02",
            role="R:MATHEMATICIAN",
            entry_type="FAILED_ROUTE",
            summary="Attempted integration by parts led to divergent tail.",
            severity="MEDIUM",
        )
        self.journal.add_entry(e1)
        self.journal.add_entry(e2)
        self.journal.add_entry(e3)

        # Tüm engeller
        obstacles = self.journal.get_obstacles()
        self.assertEqual(len(obstacles), 2)

        # Sadece CRITICAL engeller
        critical_obs = self.journal.get_obstacles(severity="CRITICAL")
        self.assertEqual(len(critical_obs), 1)
        self.assertEqual(critical_obs[0].entry_id, "JOURN_OBS_1")

        # Başarısız rotalar
        failed = self.journal.get_failed_routes()
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0].entry_id, "JOURN_ROUTE_1")

    def test_format_for_prompt(self) -> None:
        """Prompt formatlama çıktısı anlaşılır ve doğru bağlam üretmelidir."""
        # Boşken
        empty_text = self.journal.format_for_prompt()
        self.assertIn("Kayıtlı aktif engel veya başarısız rota bulunmuyor", empty_text)

        # Kayıt ekle
        self.journal.add_entry(
            JournalEntry(
                entry_id="JOURN_PROMPT_1",
                episode_id="EP_P1",
                role="R:MATHEMATICIAN",
                entry_type="OBSTACLE",
                summary="Euler product does not converge inside critical strip.",
                related_claim_ids=["C_EULER"],
                severity="HIGH",
            )
        )
        prompt_text = self.journal.format_for_prompt()
        self.assertIn("KEŞİF GÜNLÜĞÜ", prompt_text)
        self.assertIn("Euler product does not converge", prompt_text)
        self.assertIn("C_EULER", prompt_text)
        self.assertIn("Aynı geçersiz adımları tekrarlamayın", prompt_text)

    def test_invalid_entry_type_rejected(self) -> None:
        """Geçersiz entry_type Pydantic ve SQLite düzeyinde engellenmelidir."""
        # 1. Pydantic doğrulama engeli
        with self.assertRaises(Exception):
            JournalEntry(
                entry_id="JOURN_BAD_1",
                episode_id="EP_BAD",
                role="R:TEST",
                entry_type="INVALID_TYPE",  # type: ignore
                summary="Bad entry",
            )

        # 2. SQLite CHECK ve Trigger engeli
        with self.assertRaises(sqlite3.IntegrityError):
            with self.journal._connection() as conn:
                with conn:
                    conn.execute(
                    """
                    INSERT INTO discovery_journal (
                        entry_id, episode_id, role, entry_type, summary,
                        details_json, related_claim_ids_json, related_concept_ids_json,
                        severity, created_at
                    ) VALUES (?, ?, ?, ?, ?, '{}', '[]', '[]', 'MEDIUM', 100.0)
                    """,
                    ("BAD_SQL_ENTRY", "EP_BAD", "R:TEST", "ILLEGAL_TYPE", "Illegal summary"),
                )


if __name__ == "__main__":
    unittest.main()
