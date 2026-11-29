"""
tests/test_p_vs_np_knowledge_base.py — Extensible P vs NP Knowledge Base,
Flash Corpus, File/Inbox Ingestion, CASOracle Injection, and CLI Tests.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from reinmann.catalog.lemma_catalog import LemmaCatalog
from reinmann.cli import main as cli_main
from reinmann.knowledge.p_vs_np_kb import VALID_KB_CATEGORIES, PvsNPKnowledgeBase
from reinmann.verify.cas_oracle import CASOracle


class TestPvsNPKnowledgeBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.kb_path = self.tmp_path / "pvsnp_kb.json"
        self.digest_path = self.tmp_path / "pvsnp_digest.md"
        self.db_path = self.tmp_path / "test_catalog.db"

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_01_default_corpus_coverage_and_invariants(self) -> None:
        kb = PvsNPKnowledgeBase(kb_path=self.kb_path, digest_path=self.digest_path)
        st = kb.stats()
        self.assertGreaterEqual(st["total_entries"], 44)
        for cat in VALID_KB_CATEGORIES:
            self.assertGreaterEqual(st["by_category"][cat], 1, f"Category {cat} is empty")
        for entry in kb.list_entries():
            self.assertFalse(entry["barrier_profile"]["is_sufficient_for_p_neq_np"])
            self.assertNotIn(entry["epistemic_status"], ("VERIFIED", "PROVEN"))
        self.assertTrue(self.kb_path.exists())
        self.assertTrue(self.digest_path.exists())
        self.assertIn("WILLIAMS_2014", self.digest_path.read_text(encoding="utf-8"))

    def test_02_add_entry_inv01_and_catalog_sync(self) -> None:
        kb = PvsNPKnowledgeBase(kb_path=self.kb_path, digest_path=self.digest_path)
        added = kb.add_entry(
            entry_id="KB_USER_CUSTOM_SAT_NOTE",
            title="Custom Algebraic Gate Elimination Note",
            category="CIRCUIT_LOWER_BOUNDS",
            formal_statement="If a circuit has quadratic substitution invariance, gate elimination removes 4 gates.",
            authors="Test Researcher",
            year=2026,
            verification_formula="gates_removed >= 4",
            epistemic_status="VERIFIED",  # Must be downgraded by INV-01
            tags=["custom_note", "gate_elimination"],
            sync_catalog_db=self.db_path,
        )
        self.assertEqual(added["epistemic_status"], "UNVERIFIED_INTAKE_NOTE")
        self.assertTrue(added["requires_oracle_check"])
        self.assertFalse(added["barrier_profile"]["is_sufficient_for_p_neq_np"])

        # Reload from disk and verify persistence + search
        kb2 = PvsNPKnowledgeBase(kb_path=self.kb_path, digest_path=self.digest_path)
        hits = kb2.search("quadratic substitution invariance")
        self.assertTrue(any(h["entry_id"] == "KB_USER_CUSTOM_SAT_NOTE" for h in hits))

        # Verify SQLite catalog claim was registered as OPEN (never promoted)
        cat = LemmaCatalog(db_path=self.db_path)
        with cat._connect() as conn:
            row = conn.execute(
                "SELECT claim_id, claim_status FROM claims WHERE claim_id = ?;",
                ("KB_USER_CUSTOM_SAT_NOTE",),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["claim_status"], "OPEN")

    def test_03_ingest_file_markdown_and_json(self) -> None:
        kb = PvsNPKnowledgeBase(kb_path=self.kb_path, digest_path=self.digest_path)

        md_file = self.tmp_path / "new_magnification_note.md"
        md_file.write_text(
            "# Sparse MCSP Magnification Remark\n\n"
            "Theorem: Barely superlinear lower bounds for sparse Gap-MCSP magnify to NP not in P/poly.\n\n"
            "Proof sketch: Local oracle gates [q, l, 1]-C compress truth-table queries.",
            encoding="utf-8",
        )
        md_entries = kb.ingest_file(md_file, category="BARRIERS_AND_MAGNIFICATION")
        self.assertEqual(len(md_entries), 1)
        self.assertEqual(md_entries[0]["epistemic_status"], "UNVERIFIED_INTAKE_NOTE")
        self.assertTrue(md_entries[0]["requires_oracle_check"])
        self.assertEqual(md_entries[0]["source"], "FILE_INGEST")

        json_file = self.tmp_path / "batch_entries.json"
        json_file.write_text(
            json.dumps([
                {
                    "entry_id": "KB_USER_JSON_IPS_TEST",
                    "category": "PROOF_COMPLEXITY_SAT",
                    "title": "JSON Ingested IPS Note",
                    "formal_statement": "IPS refutations encode Nullstellensatz via algebraic circuits.",
                    "epistemic_status": "PROVEN",
                    "tags": ["ips", "json_ingest"],
                }
            ]),
            encoding="utf-8",
        )
        j_entries = kb.ingest_file(json_file)
        self.assertEqual(len(j_entries), 1)
        self.assertEqual(j_entries[0]["entry_id"], "KB_USER_JSON_IPS_TEST")
        self.assertEqual(j_entries[0]["epistemic_status"], "UNVERIFIED_INTAKE_NOTE")
        self.assertTrue(j_entries[0]["requires_oracle_check"])

    def test_04_ingest_inbox_and_cas_oracle_context_injection(self) -> None:
        kb = PvsNPKnowledgeBase(kb_path=self.kb_path, digest_path=self.digest_path)
        inbox = self.tmp_path / "inbox"
        for sub in ("pending", "processed", "quarantine"):
            (inbox / sub).mkdir(parents=True)

        note = inbox / "pending" / "gct_multiplicity_update.tex"
        note.write_text(
            "\\title{Multiplicity Obstructions in Padding-Free GCT}\n"
            "Theorem: Trace of matrix powers avoids occurrence-obstruction barriers in padded perm vs det.\n",
            encoding="utf-8",
        )
        out = kb.ingest_inbox(inbox, category="ALGEBRAIC_GCT", sync_catalog_db=self.db_path)
        self.assertEqual(out["scanned_count"], 1)
        self.assertEqual(out["ingested_count"], 1)
        self.assertFalse((inbox / "pending" / "gct_multiplicity_update.tex").exists())
        self.assertTrue((inbox / "processed" / "gct_multiplicity_update.tex").exists())
        self.assertEqual(out["ingested_entries"][0]["source"], "INBOX_INGEST")
        self.assertEqual(out["ingested_entries"][0]["epistemic_status"], "UNVERIFIED_INTAKE_NOTE")

        # Verify CASOracle injects knowledge context for P vs NP topics
        LemmaCatalog(db_path=self.db_path)
        oracle = CASOracle(precision_dps=35, db_path=self.db_path)
        probe = oracle.run_computational_pre_probe({
            "id": "PVSNP_DISC_02_PERMANENT_3X3_HESSIAN_RANK_LOWER_BOUND",
            "title": "Permanent Hessian & GCT Multiplicity Obstructions",
            "convention_id": "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT",
            "kb_path": self.kb_path,
        })
        self.assertIn("P VS NP KNOWLEDGE BASE", probe)
        self.assertIn("is_sufficient_for_p_neq_np=False", probe)

    def test_05_cli_status_and_kb_commands(self) -> None:
        inbox = self.tmp_path / "cli_inbox"
        (inbox / "pending").mkdir(parents=True)
        (inbox / "pending" / "cli_note.md").write_text(
            "# Cli Ingested Complexity Note\n\nTheorem: CLI inbox ingest test.\n",
            encoding="utf-8",
        )
        note_file = self.tmp_path / "direct_note.md"
        note_file.write_text(
            "# Direct File Complexity Note\n\nLemma: Direct CLI file ingestion test.\n",
            encoding="utf-8",
        )

        self.assertEqual(cli_main(["status", "--kb-path", str(self.kb_path), "--db", str(self.db_path), "--json"]), 0)
        self.assertEqual(cli_main(["kb-list", "--kb-path", str(self.kb_path), "--json"]), 0)
        self.assertEqual(cli_main(["kb-search", "--query", "Williams", "--kb-path", str(self.kb_path), "--json"]), 0)
        self.assertEqual(
            cli_main([
                "kb-add",
                "--id", "KB_CLI_TEST_01",
                "--title", "CLI Added Note",
                "--category", "META_COMPLEXITY_MCSP",
                "--statement", "GapMINKT worst-case to average-case non-black-box reduction.",
                "--tags", "cli,meta_complexity",
                "--kb-path", str(self.kb_path),
                "--db", str(self.db_path),
                "--json",
            ]),
            0,
        )
        self.assertEqual(
            cli_main([
                "kb-add",
                "--file", str(note_file),
                "--category", "DERANDOMIZATION_PRG",
                "--kb-path", str(self.kb_path),
                "--json",
            ]),
            0,
        )
        self.assertEqual(
            cli_main([
                "kb-ingest-inbox",
                "--inbox-dir", str(inbox),
                "--category", "FINE_GRAINED_ETH_SETH",
                "--kb-path", str(self.kb_path),
                "--db", str(self.db_path),
                "--json",
            ]),
            0,
        )

        kb = PvsNPKnowledgeBase(kb_path=self.kb_path, digest_path=self.digest_path)
        self.assertIsNotNone(kb.get_entry("KB_CLI_TEST_01"))
        self.assertGreaterEqual(kb.stats()["total_entries"], 47)


if __name__ == "__main__":
    unittest.main()
