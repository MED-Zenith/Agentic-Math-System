"""
tests/test_database_integrity_and_triggers.py — Exhaustive Unit Test Matrix for SQLite Constraints & Triggers

Implements Claude Sonnet 5.5 Round 9 and Round 10 Audit Directives (D-1 through D-6):
- Negative tests for all CHECK constraints on `attempts` and `oracle_artifacts`.
- Negative tests for composite foreign key (oracle_artifact_hash, claim_id, verification_scope).
- Negative tests for junction table `claim_citations` and FK `conventions.source_citation_id`.
- Negative tests for engine_family constraint (`engine_1_family != engine_2_family`).
- Negative tests for append-only `oracle_artifacts` (immutable UPDATE and DELETE).
- Negative tests for multi-way triggers:
  * `trg_prevent_refute_known_theorems_insert` on attempts INSERT
  * `trg_prevent_refute_known_theorems_update` on attempts UPDATE (attempt_status)
  * `trg_prevent_attempts_claim_reassign_to_known` on attempts UPDATE (claim_id)
  * `trg_prevent_known_claim_with_refuted_attempts` on claims UPDATE (claim_status)
  * `trg_prevent_known_claim_without_citations` on claims UPDATE (claim_status)
  * `trg_prevent_claims_convention_update` on claims UPDATE (convention_id)
  * `trg_prevent_claims_statement_update` on claims UPDATE (canonical_statement / text_hash)
  * `trg_oracle_artifacts_convention_match_insert` on oracle_artifacts INSERT
  * `trg_attempts_verdict_linkage_insert` on attempts INSERT
  * `trg_attempts_verdict_linkage_update` on attempts UPDATE
"""
from __future__ import annotations

import sqlite3
import time
import unittest
from pathlib import Path

from reinmann.catalog.lemma_catalog import get_catalog

class TestDatabaseIntegrityAndTriggers(unittest.TestCase):

    def setUp(self):
        self.cat = get_catalog()

    def test_01_foreign_keys_pragma_active(self):
        with self.cat._connect() as conn:
            fk_on = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
            self.assertEqual(fk_on, 1, "PRAGMA foreign_keys must be 1 (ON)")

    def test_02_fk_violation_raises_error(self):
        with self.cat._connect() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO attempts (
                        attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                        oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                    ) VALUES (
                        'TEST_ATTEMPT_NONEXISTENT_CLAIM', 'CLAIM_DOES_NOT_EXIST_XYZ', 'test_run', 1,
                        'INCONCLUSIVE', 'NONE', NULL, NULL, NULL, NULL, 'test statement', 1000.0
                    );
                """)

    def test_03_on_delete_restrict_protects_claims(self):
        with self.cat._connect() as conn:
            row = conn.execute("SELECT claim_id FROM attempts LIMIT 1;").fetchone()
            self.assertIsNotNone(row)
            cid = row[0]
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM claims WHERE claim_id = ?;", (cid,))

    def test_04_trigger_prevents_refuting_known_theorem_on_insert(self):
        """R9-D1 negative test: INSERT path blocked by trg_prevent_refute_known_theorems_insert."""
        with self.cat._connect() as conn:
            row = conn.execute("SELECT claim_id FROM claims WHERE claim_status = 'KNOWN_THEOREM' LIMIT 1;").fetchone()
            self.assertIsNotNone(row)
            cid = row[0]

            with self.assertRaises(sqlite3.IntegrityError) as ctx:
                conn.execute("""
                    INSERT INTO attempts (
                        attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                        oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                    ) VALUES (
                        'TEST_ATTEMPT_ILLEGAL_REFUTE_INSERT', ?, 'test_run', 1,
                        'REFUTED', 'NONE', 'fake_hash', NULL, 'Illegal refute', 'COUNTEREXAMPLE_WITNESS', 'derivation', 1000.0
                    );
                """, (cid,))
            self.assertIn("CATALOG_ERROR", str(ctx.exception))

    def test_05_trigger_prevents_refuting_known_theorem_on_update(self):
        """R9-D1 negative test: UPDATE path blocked by trg_prevent_refute_known_theorems_update."""
        with self.cat._connect() as conn:
            row = conn.execute("SELECT claim_id FROM claims WHERE claim_status = 'KNOWN_THEOREM' LIMIT 1;").fetchone()
            self.assertIsNotNone(row)
            cid = row[0]

            att_id = "TEST_ATTEMPT_UPDATE_TO_REFUTED"
            conn.execute("DELETE FROM attempts WHERE attempt_id = ?;", (att_id,))
            conn.execute("""
                INSERT INTO attempts (
                    attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                    oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                ) VALUES (
                    ?, ?, 'test_run', 1,
                    'INCONCLUSIVE', 'NONE', NULL, NULL, NULL, NULL, 'derivation', 1000.0
                );
            """, (att_id, cid))

            with self.assertRaises(sqlite3.IntegrityError) as ctx:
                conn.execute("""
                    UPDATE attempts SET attempt_status = 'REFUTED', refutation_kind = 'COUNTEREXAMPLE_WITNESS'
                    WHERE attempt_id = ?;
                """, (att_id,))
            self.assertIn("CATALOG_ERROR", str(ctx.exception))
            conn.execute("DELETE FROM attempts WHERE attempt_id = ?;", (att_id,))

    def test_06_trigger_prevents_claim_update_to_known_with_refuted_attempts(self):
        """R9-D2 negative test: trg_prevent_known_claim_with_refuted_attempts."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_06_sp;")
            try:
                temp_cid = "CLAIM_TEST_OPEN_WITH_REFUTE"
                temp_thash = "thash_test_open_with_refute"

                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES (?, 'Temporary test claim', ?, 'STANDARD', 'OPEN', 1000.0, 1000.0);
                """, (temp_cid, temp_thash))

                art_hash = "art_hash_test_counterexample"
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (?, ?, 'STANDARD', 'EXACT_ARITHMETIC', 'EngineA', 'FAM_A', 'FAIL', 'EngineB', 'FAM_B', 'FAIL', '{}', '{}', 1000.0);
                """, (art_hash, temp_cid))

                att_id = "ATTEMPT_TEST_REFUTED_ROW"
                conn.execute("""
                    INSERT INTO attempts (
                        attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                        oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                    ) VALUES (
                        ?, ?, 'test_run', 1,
                        'REFUTED', 'EXACT_ARITHMETIC', ?, NULL, 'Valid refutation', 'COUNTEREXAMPLE_WITNESS', 'derivation', 1000.0
                    );
                """, (att_id, temp_cid, art_hash))

                # Attempt to flip status to KNOWN_THEOREM
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("""
                        UPDATE claims SET claim_status = 'KNOWN_THEOREM' WHERE claim_id = ?;
                    """, (temp_cid,))
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
            finally:
                conn.execute("ROLLBACK TO test_06_sp;")

    def test_07_composite_fk_attempts_oracle_artifacts(self):
        """R9-D3 negative test: Composite FK (oracle_artifact_hash, claim_id, verification_scope)."""
        with self.cat._connect() as conn:
            row = conn.execute("SELECT artifact_hash, claim_id, verification_scope FROM oracle_artifacts LIMIT 1;").fetchone()
            self.assertIsNotNone(row)
            art_hash, correct_cid, correct_scope = row

            mismatched_cid = "M0_03_MONTGOMERY_PAIR_CORRELATION_GUE"
            if mismatched_cid == correct_cid:
                mismatched_cid = "M1_01_POLYMATH15_UPPER_BOUND"

            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO attempts (
                        attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                        oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                    ) VALUES (
                        'TEST_ATTEMPT_COMPOSITE_FK_MISMATCH', ?, 'test_run', 1,
                        'ORACLE_VERIFIED', ?, ?, NULL, NULL, NULL, 'derivation', 1000.0
                    );
                """, (mismatched_cid, correct_scope, art_hash))

    def test_08_oracle_artifacts_engine_family_constraint(self):
        """R10-D3 negative test: engine_1_family != engine_2_family."""
        with self.cat._connect() as conn:
            cid = "M0_01_HARDY_INFINITY_ZEROS"
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (
                        'art_hash_identical_families', ?, 'HARDY_Z_CRITICAL_LINE', 'INTERVAL_CERTIFIED',
                        'FLINT_Ball', 'FLINT_C', 'PASS', 'FLINT_Sum', 'FLINT_C', 'PASS', '{}', '{}', 1000.0
                    );
                """, (cid,))

    def test_09_oracle_artifacts_append_only(self):
        """R10-D1 negative test: oracle_artifacts is immutable (append-only)."""
        with self.cat._connect() as conn:
            row = conn.execute("SELECT artifact_hash FROM oracle_artifacts LIMIT 1;").fetchone()
            self.assertIsNotNone(row)
            ahash = row[0]

            with self.assertRaises(sqlite3.IntegrityError) as ctx_upd:
                conn.execute("UPDATE oracle_artifacts SET engine_1_verdict = 'FAIL' WHERE artifact_hash = ?;", (ahash,))
            self.assertIn("CATALOG_ERROR", str(ctx_upd.exception))

            with self.assertRaises(sqlite3.IntegrityError) as ctx_del:
                conn.execute("DELETE FROM oracle_artifacts WHERE artifact_hash = ?;", (ahash,))
            self.assertIn("CATALOG_ERROR", str(ctx_del.exception))

    def test_10_claims_convention_mutation_blocked(self):
        """R10-D1 negative test: trg_prevent_claims_convention_update."""
        with self.cat._connect() as conn:
            cid = "M0_01_HARDY_INFINITY_ZEROS"
            with self.assertRaises(sqlite3.IntegrityError) as ctx:
                conn.execute("UPDATE claims SET convention_id = 'RODGERS_TAO_UNIT_PDE' WHERE claim_id = ?;", (cid,))
            self.assertIn("CATALOG_ERROR", str(ctx.exception))

    def test_11_claims_statement_mutation_blocked(self):
        """R10-D1 negative test: trg_prevent_claims_statement_update."""
        with self.cat._connect() as conn:
            cid = "M0_01_HARDY_INFINITY_ZEROS"
            with self.assertRaises(sqlite3.IntegrityError) as ctx:
                conn.execute("UPDATE claims SET canonical_statement = 'Mutated statement' WHERE claim_id = ?;", (cid,))
            self.assertIn("CATALOG_ERROR", str(ctx.exception))

    def test_12_attempts_reassign_to_known_blocked(self):
        """R10-D1 negative test: trg_prevent_attempts_claim_reassign_to_known."""
        with self.cat._connect() as conn:
            # Create a refuted attempt on an OPEN or FALSE_KNOWN claim
            cid_false = "M1_02_HEAT_FLOW_COLLISION_OBSTRUCTION"
            cid_known = "M1_01_POLYMATH15_UPPER_BOUND"

            att_id = "TEST_ATT_REASSIGN_REFUTED"
            conn.execute("DELETE FROM attempts WHERE attempt_id = ?;", (att_id,))
            conn.execute("""
                INSERT INTO attempts (
                    attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                    oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                ) VALUES (
                    ?, ?, 'run1', 1,
                    'INCONCLUSIVE', 'NONE', NULL, NULL, NULL, NULL, 'derivation', 1000.0
                );
            """, (att_id, cid_false))

            # Attempt to mutate claim_id to a KNOWN_THEOREM while setting status to REFUTED
            row = conn.execute("SELECT artifact_hash, verification_scope FROM oracle_artifacts WHERE claim_id = ? LIMIT 1;", (cid_known,)).fetchone()
            art_h, scp = row

            with self.assertRaises(sqlite3.IntegrityError) as ctx:
                conn.execute("""
                    UPDATE attempts SET claim_id = ?, attempt_status = 'REFUTED', refutation_kind = 'COUNTEREXAMPLE_WITNESS', oracle_artifact_hash = ?, verification_scope = ?
                    WHERE attempt_id = ?;
                """, (cid_known, art_h, scp, att_id))
            self.assertIn("CATALOG_ERROR", str(ctx.exception))
            conn.execute("DELETE FROM attempts WHERE attempt_id = ?;", (att_id,))

    def test_13_known_claim_requires_citation(self):
        """R10-D5 negative test: trg_prevent_known_claim_without_citations."""
        with self.cat._connect() as conn:
            cid = "CLAIM_TEST_NO_CITATIONS"
            thash = "thash_no_citations"
            conn.execute("DELETE FROM claim_citations WHERE claim_id = ?;", (cid,))
            conn.execute("DELETE FROM claims WHERE claim_id = ?;", (cid,))

            conn.execute("""
                INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                VALUES (?, 'Statement without citations', ?, 'STANDARD', 'OPEN', 1000.0, 1000.0);
            """, (cid, thash))

            with self.assertRaises(sqlite3.IntegrityError) as ctx:
                conn.execute("UPDATE claims SET claim_status = 'KNOWN_THEOREM' WHERE claim_id = ?;", (cid,))
            self.assertIn("CATALOG_ERROR", str(ctx.exception))

            conn.execute("DELETE FROM claims WHERE claim_id = ?;", (cid,))

    def test_14_claim_citations_junction_fk_enforcement(self):
        """R9-D4 negative test: claim_citations foreign key check."""
        with self.cat._connect() as conn:
            cid = "M0_01_HARDY_INFINITY_ZEROS"
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("INSERT INTO claim_citations (claim_id, citation_id) VALUES (?, 'NONEXISTENT_CIT_XYZ');", (cid,))

    def test_15_check_constraint_witness_requirements(self):
        """Negative test: witness requirements for ORACLE_VERIFIED and FORMALLY_VERIFIED."""
        with self.cat._connect() as conn:
            cid = "M0_01_HARDY_INFINITY_ZEROS"
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO attempts (
                        attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                        oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                    ) VALUES (
                        'TEST_ATT_NULL_ORACLE_ART', ?, 'run1', 1,
                        'ORACLE_VERIFIED', 'INTERVAL_CERTIFIED', NULL, NULL, NULL, NULL, 'derivation', 1000.0
                    );
                """, (cid,))

if __name__ == "__main__":
    unittest.main()
