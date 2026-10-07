"""
tests/test_database_integrity_and_triggers.py — Exhaustive Unit Test Matrix for SQLite Constraints & Triggers

Implements Claude Sonnet 5.5 Round 9, Round 10, and Round 11 Audit Directives (D-1 to D-6, B4/B5):
- Negative tests for all CHECK constraints on `attempts` and `oracle_artifacts`.
- Negative tests for composite foreign key (oracle_artifact_hash, claim_id, verification_scope).
- Negative tests for junction table `claim_citations` and FK `conventions.source_citation_id`.
- Negative tests for engine_family constraint (`engine_1_family != engine_2_family`).
- Negative tests for append-only `oracle_artifacts` (immutable UPDATE, DELETE, and INSERT OR REPLACE).
- Negative tests for multi-way triggers:
  1. `trg_prevent_known_claim_insert` on claims INSERT
  2. `trg_prevent_refute_known_theorems_insert` on attempts INSERT
  3. `trg_prevent_refute_known_theorems_update` on attempts UPDATE (attempt_status)
  4. `trg_prevent_attempts_claim_reassign_to_known` on attempts UPDATE (claim_id)
  5. `trg_prevent_known_claim_with_refuted_attempts` on claims UPDATE (claim_status)
  6. `trg_prevent_known_claim_without_citations` on claims UPDATE (claim_status)
  7. `trg_prevent_claims_convention_update` on claims UPDATE (convention_id)
  8. `trg_prevent_claims_statement_update` on claims UPDATE (canonical_statement / text_hash)
  9. `trg_oracle_artifacts_convention_match_insert` on oracle_artifacts INSERT
  10. `trg_oracle_artifacts_no_replace` on oracle_artifacts INSERT
  11. `trg_attempts_verdict_linkage_insert` on attempts INSERT
  12. `trg_attempts_verdict_linkage_update` on attempts UPDATE
  13. `trg_attempts_refuted_requires_fail_insert` & `update` on attempts
  14. `trg_attempts_formal_requires_verified_proof_insert` & `update` on attempts
  15. `trg_lean_proofs_status_downgrade_guard` on lean_proofs UPDATE
  16. `trg_claim_citations_prevent_orphan_delete` on claim_citations DELETE
  17. `trg_claim_citations_immutable_update` on claim_citations UPDATE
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

                art_hash = "art_hash_test_counterexample_fail"
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (?, ?, 'STANDARD', 'EXACT_ARITHMETIC',
                              'EngineA', 'FAM_A', 'CERTIFYING', 'FAIL',
                              'EngineB', 'FAM_B', 'NUMERICAL_CROSSCHECK', 'FAIL',
                              '{}', '{}', 1000.0);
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
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (
                        'art_hash_identical_families', ?, 'HARDY_Z_CRITICAL_LINE', 'INTERVAL_CERTIFIED',
                        'FLINT_Ball', 'FLINT_C', 'CERTIFYING', 'PASS',
                        'FLINT_Sum', 'FLINT_C', 'NUMERICAL_CROSSCHECK', 'PASS',
                        '{}', '{}', 1000.0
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

    # -------------------------------------------------------------------------
    # NEW ROUND 12 TESTS CLOSING ALL BYPASS PATHS (Sonnet R11 B4)
    # -------------------------------------------------------------------------

    def test_16_direct_insert_known_claim_blocked(self):
        """B4-1: Direct INSERT of a KNOWN_THEOREM claim is blocked by trg_prevent_known_claim_insert."""
        with self.cat._connect() as conn:
            cid = "CLAIM_TEST_DIRECT_INSERT_KNOWN"
            thash = "thash_direct_insert_known"
            conn.execute("DELETE FROM claims WHERE claim_id = ?;", (cid,))

            with self.assertRaises(sqlite3.IntegrityError) as ctx:
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES (?, 'Direct known claim insert statement', ?, 'STANDARD', 'KNOWN_THEOREM', 1000.0, 1000.0);
                """, (cid, thash))
            self.assertIn("CATALOG_ERROR", str(ctx.exception))
            self.assertIn("must be inserted OPEN", str(ctx.exception))

    def test_17_delete_claim_citations_orphan_blocked(self):
        """B4-2: DELETE FROM claim_citations is blocked if it would orphan a KNOWN claim."""
        with self.cat._connect() as conn:
            cid = "M0_01_HARDY_INFINITY_ZEROS"
            # M0_01 is KNOWN_THEOREM with 1 citation (HARDY_1914)
            cits = conn.execute("SELECT citation_id FROM claim_citations WHERE claim_id = ?;", (cid,)).fetchall()
            self.assertEqual(len(cits), 1)

            with self.assertRaises(sqlite3.IntegrityError) as ctx:
                conn.execute("DELETE FROM claim_citations WHERE claim_id = ?;", (cid,))
            self.assertIn("CATALOG_ERROR", str(ctx.exception))
            self.assertIn("last citation", str(ctx.exception))

    def test_18_attempt_verdict_linkage_on_update_oracle_artifact_hash(self):
        """B4-3: Updating oracle_artifact_hash on a verified attempt to a non-PASS artifact is blocked."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_18_sp;")
            try:
                temp_cid = "CLAIM_TEST_VERDICT_REWIRING"
                temp_thash = "thash_test_verdict_rewiring"
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES (?, 'Test claim for rewiring', ?, 'STANDARD', 'OPEN', 1000.0, 1000.0);
                """, (temp_cid, temp_thash))

                # Pass artifact
                art_pass = "art_hash_rewire_pass"
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (?, ?, 'STANDARD', 'EXACT_ARITHMETIC',
                              'E1', 'FAM_1', 'CERTIFYING', 'PASS',
                              'E2', 'FAM_2', 'NUMERICAL_CROSSCHECK', 'PASS',
                              '{}', '{}', 1000.0);
                """, (art_pass, temp_cid))

                # Fail artifact
                art_fail = "art_hash_rewire_fail"
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (?, ?, 'STANDARD', 'EXACT_ARITHMETIC',
                              'E1', 'FAM_1', 'CERTIFYING', 'FAIL',
                              'E2', 'FAM_2', 'NUMERICAL_CROSSCHECK', 'FAIL',
                              '{}', '{}', 1000.0);
                """, (art_fail, temp_cid))

                att_id = "ATTEMPT_TEST_REWIRE"
                conn.execute("""
                    INSERT INTO attempts (
                        attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                        oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                    ) VALUES (
                        ?, ?, 'test_run', 1,
                        'ORACLE_VERIFIED', 'EXACT_ARITHMETIC', ?, NULL, NULL, NULL, 'derivation', 1000.0
                    );
                """, (att_id, temp_cid, art_pass))

                # Try rewiring artifact_hash to the FAIL artifact while status is ORACLE_VERIFIED
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("""
                        UPDATE attempts SET oracle_artifact_hash = ? WHERE attempt_id = ?;
                    """, (art_fail, att_id))
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
                self.assertIn("require artifact verdict PASS", str(ctx.exception))
            finally:
                conn.execute("ROLLBACK TO test_18_sp;")

    def test_19_refuted_requires_artifact_fail_verdict(self):
        """B4-4: REFUTED attempts strictly require an artifact whose combined verdict is FAIL."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_19_sp;")
            try:
                temp_cid = "CLAIM_TEST_REFUTED_PASS_ART"
                temp_thash = "thash_test_refuted_pass_art"
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES (?, 'Test claim refuted pass art', ?, 'STANDARD', 'OPEN', 1000.0, 1000.0);
                """, (temp_cid, temp_thash))

                # Create an artifact with PASS
                art_pass = "art_hash_pass_not_fail"
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (?, ?, 'STANDARD', 'EXACT_ARITHMETIC',
                              'E1', 'FAM_1', 'CERTIFYING', 'PASS',
                              'E2', 'FAM_2', 'NUMERICAL_CROSSCHECK', 'PASS',
                              '{}', '{}', 1000.0);
                """, (art_pass, temp_cid))

                # Try inserting REFUTED pointing to a PASS artifact
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("""
                        INSERT INTO attempts (
                            attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                            oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                        ) VALUES (
                            'ATT_ILLEGAL_REFUTE_PASS_ART', ?, 'test_run', 1,
                            'REFUTED', 'EXACT_ARITHMETIC', ?, NULL, 'Reason', 'COUNTEREXAMPLE_WITNESS', 'derivation', 1000.0
                        );
                    """, (temp_cid, art_pass))
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
                self.assertIn("requires an artifact whose combined verdict is FAIL", str(ctx.exception))
            finally:
                conn.execute("ROLLBACK TO test_19_sp;")

    def test_20_formal_requires_verified_lean_proof(self):
        """B4-5: FORMALLY_VERIFIED requires lean_proofs.status = 'VERIFIED'."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_20_sp;")
            try:
                temp_cid = "CLAIM_TEST_LEAN_UNVERIFIED"
                temp_thash = "thash_test_lean_unverified"
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES (?, 'Test claim lean unverified', ?, 'STANDARD', 'OPEN', 1000.0, 1000.0);
                """, (temp_cid, temp_thash))

                proof_h = "proof_hash_in_progress"
                conn.execute("""
                    INSERT INTO lean_proofs (proof_hash, claim_id, theorem_name, toolchain, status, created_at)
                    VALUES (?, ?, 'thm_test', 'lean4', 'IN_PROGRESS', 1000.0);
                """, (proof_h, temp_cid))

                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("""
                        INSERT INTO attempts (
                            attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                            oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                        ) VALUES (
                            'ATT_ILLEGAL_FORMAL_IN_PROGRESS', ?, 'test_run', 1,
                            'FORMALLY_VERIFIED', 'NONE', NULL, ?, NULL, NULL, 'derivation', 1000.0
                        );
                    """, (temp_cid, proof_h))
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
                self.assertIn("requires lean_proofs.status = VERIFIED", str(ctx.exception))
            finally:
                conn.execute("ROLLBACK TO test_20_sp;")

    def test_21_lean_proof_downgrade_guard(self):
        """B4-5: Downgrading a lean proof referenced by an attempt is blocked."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_21_sp;")
            try:
                temp_cid = "CLAIM_TEST_LEAN_DOWNGRADE"
                temp_thash = "thash_test_lean_downgrade"
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES (?, 'Test claim lean downgrade', ?, 'STANDARD', 'OPEN', 1000.0, 1000.0);
                """, (temp_cid, temp_thash))

                proof_h = "proof_hash_verified_downgrade"
                conn.execute("""
                    INSERT INTO lean_proofs (proof_hash, claim_id, theorem_name, toolchain, status, created_at)
                    VALUES (?, ?, 'thm_downgrade', 'lean4', 'VERIFIED', 1000.0);
                """, (proof_h, temp_cid))

                att_id = "ATT_FORMAL_TO_BE_DOWNGRADED"
                conn.execute("""
                    INSERT INTO attempts (
                        attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                        oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                    ) VALUES (
                        ?, ?, 'test_run', 1,
                        'FORMALLY_VERIFIED', 'NONE', NULL, ?, NULL, NULL, 'derivation', 1000.0
                    );
                """, (att_id, temp_cid, proof_h))

                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("""
                        UPDATE lean_proofs SET status = 'FAILED' WHERE proof_hash = ? AND claim_id = ?;
                    """, (proof_h, temp_cid))
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
                self.assertIn("cannot downgrade a lean proof", str(ctx.exception))
            finally:
                conn.execute("ROLLBACK TO test_21_sp;")

    def test_22_engine_disagreement_recordable(self):
        """B4-6: Engine disagreement is recordable in oracle_artifacts and maps to artifact_verdict = 'INCONCLUSIVE'."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_22_sp;")
            try:
                temp_cid = "CLAIM_TEST_DISAGREEMENT"
                temp_thash = "thash_test_disagreement"
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES (?, 'Test claim disagreement', ?, 'STANDARD', 'OPEN', 1000.0, 1000.0);
                """, (temp_cid, temp_thash))

                art_h = "art_hash_disagree"
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (?, ?, 'STANDARD', 'EXACT_ARITHMETIC',
                              'EngineA', 'FAM_A', 'CERTIFYING', 'PASS',
                              'EngineB', 'FAM_B', 'NUMERICAL_CROSSCHECK', 'FAIL',
                              '{}', '{}', 1000.0);
                """, (art_h, temp_cid))

                row = conn.execute("SELECT artifact_verdict FROM oracle_artifacts WHERE artifact_hash = ?;", (art_h,)).fetchone()
                self.assertEqual(row[0], "INCONCLUSIVE", "Mismatched verdicts must evaluate to INCONCLUSIVE in generated column")
            finally:
                conn.execute("ROLLBACK TO test_22_sp;")

    def test_23_interval_certified_scope_requires_certifying_engine(self):
        """B4-7: verification_scope = 'INTERVAL_CERTIFIED' strictly requires engine_1_role = 'CERTIFYING'."""
        with self.cat._connect() as conn:
            cid = "M0_01_HARDY_INFINITY_ZEROS"
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (
                        'art_illegal_scope_role', ?, 'HARDY_Z_CRITICAL_LINE', 'INTERVAL_CERTIFIED',
                        'EngineA', 'FAM_A', 'NUMERICAL_CROSSCHECK', 'PASS',
                        'EngineB', 'FAM_B', 'NUMERICAL_CROSSCHECK', 'PASS',
                        '{}', '{}', 1000.0
                    );
                """, (cid,))

    def test_24_non_oracle_status_requires_scope_none(self):
        """CHECK constraint: INCONCLUSIVE, REVIEW_REJECTED, UNVERIFIED_SURVIVED_REVIEW require scope NONE."""
        with self.cat._connect() as conn:
            cid = "M0_01_HARDY_INFINITY_ZEROS"
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("""
                    INSERT INTO attempts (
                        attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                        oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                    ) VALUES (
                        'ATT_ILLEGAL_INCONCLUSIVE_SCOPE', ?, 'run1', 1,
                        'INCONCLUSIVE', 'EXACT_ARITHMETIC', NULL, NULL, NULL, NULL, 'derivation', 1000.0
                    );
                """, (cid,))

    def test_25_claim_citations_immutable_update(self):
        """trg_claim_citations_immutable_update blocks UPDATE on claim_citations."""
        with self.cat._connect() as conn:
            cid = "M0_01_HARDY_INFINITY_ZEROS"
            with self.assertRaises(sqlite3.IntegrityError) as ctx:
                conn.execute("UPDATE claim_citations SET citation_id = 'ROBIN_1984' WHERE claim_id = ?;", (cid,))
            self.assertIn("CATALOG_ERROR", str(ctx.exception))
            self.assertIn("immutable", str(ctx.exception))

    def test_26_oracle_artifacts_no_replace_blocked(self):
        """trg_oracle_artifacts_no_replace blocks INSERT OR REPLACE of an existing artifact."""
        with self.cat._connect() as conn:
            row = conn.execute("SELECT artifact_hash, claim_id, convention_id, verification_scope, engine_1_name, engine_1_family, engine_1_role, engine_1_verdict, engine_2_name, engine_2_family, engine_2_role, engine_2_verdict FROM oracle_artifacts LIMIT 1;").fetchone()
            self.assertIsNotNone(row)
            ahash, cid, conv, scp, e1n, e1f, e1r, e1v, e2n, e2f, e2r, e2v = row

            with self.assertRaises(sqlite3.IntegrityError) as ctx:
                conn.execute("""
                    INSERT OR REPLACE INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', '{}', 1000.0);
                """, (ahash, cid, conv, scp, e1n, e1f, e1r, e1v, e2n, e2f, e2r, e2v))
            self.assertIn("CATALOG_ERROR", str(ctx.exception))
            self.assertIn("append-only", str(ctx.exception))

    def test_27_claims_statement_mutation_blocked_by_artifacts_without_attempts(self):
        """B7 gap: mutating statement on a claim with artifacts but NO attempts is blocked."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_27_sp;")
            try:
                temp_cid = "CLAIM_TEST_STATEMENT_ARTIFACT_NO_ATTEMPT"
                temp_hash = "thash_test_art_no_att"
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES (?, 'Initial statement', ?, 'STANDARD', 'OPEN', 1000.0, 1000.0);
                """, (temp_cid, temp_hash))
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (
                        'art_hash_test_art_no_att', ?, 'STANDARD', 'EXACT_ARITHMETIC',
                        'EngA', 'FAMA', 'EXACT_INTEGER', 'PASS',
                        'EngB', 'FAMB', 'NUMERICAL_CROSSCHECK', 'PASS',
                        '{}', '{}', 1000.0
                    );
                """, (temp_cid,))
                # Now try mutating statement without any attempt existing
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("UPDATE claims SET canonical_statement = 'Mutated statement' WHERE claim_id = ?;", (temp_cid,))
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
                self.assertIn("cannot mutate canonical_statement", str(ctx.exception))
            finally:
                conn.execute("ROLLBACK TO test_27_sp;")

    def test_28_certifying_fail_dominates_artifact_verdict(self):
        """B7 role-asymmetry: CERTIFYING engine returning FAIL forces artifact_verdict = 'FAIL' even if second engine is PASS or INCONCLUSIVE."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_28_sp;")
            try:
                temp_cid = "CLAIM_TEST_ROLE_ASYMMETRY"
                temp_hash = "thash_test_role_asymmetry"
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES (?, 'Test statement', ?, 'HARDY_Z_CRITICAL_LINE', 'OPEN', 1000.0, 1000.0);
                """, (temp_cid, temp_hash))
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (
                        'art_certifying_fail_dominates', ?, 'HARDY_Z_CRITICAL_LINE', 'INTERVAL_CERTIFIED',
                        'FLINT_ARB', 'FLINT_ARB_C', 'CERTIFYING', 'FAIL',
                        'MPMATH', 'MPMATH_PYTHON', 'NUMERICAL_CROSSCHECK', 'PASS',
                        '{}', '{}', 1000.0
                    );
                """, (temp_cid,))
                row = conn.execute("SELECT artifact_verdict FROM oracle_artifacts WHERE artifact_hash = 'art_certifying_fail_dominates';").fetchone()
                self.assertEqual(row[0], "FAIL", "Engine 1 CERTIFYING FAIL must dominate to produce artifact_verdict = 'FAIL'")

                # Test symmetric role behavior: Engine 2 CERTIFYING FAIL with Engine 1 PASS
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (
                        'art_certifying_fail_engine2_dominates', ?, 'HARDY_Z_CRITICAL_LINE', 'EXACT_ARITHMETIC',
                        'SYMPY_CAS', 'SYMPY_PYTHON', 'SYMBOLIC', 'PASS',
                        'FLINT_ARB', 'FLINT_ARB_C', 'CERTIFYING', 'FAIL',
                        '{}', '{}', 1000.0
                    );
                """, (temp_cid,))
                row2 = conn.execute("SELECT artifact_verdict FROM oracle_artifacts WHERE artifact_hash = 'art_certifying_fail_engine2_dominates';").fetchone()
                self.assertEqual(row2[0], "FAIL", "Engine 2 CERTIFYING FAIL must also dominate (role symmetry)")
            finally:
                conn.execute("ROLLBACK TO test_28_sp;")

    def test_29_claims_replace_and_delete_guards(self):
        """R14-6: DELETE and INSERT OR REPLACE on claims with dependents are blocked."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_29_sp;")
            try:
                temp_cid = "CLAIM_TEST_DELETE_GUARD_R14"
                temp_hash = "thash_test_delete_guard_r14"
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES (?, 'Statement with attempt', ?, 'STANDARD', 'OPEN', 1000.0, 1000.0);
                """, (temp_cid, temp_hash))
                conn.execute("""
                    INSERT INTO attempts (
                        attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                        oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                    ) VALUES (
                        'ATT_FOR_DELETE_GUARD', ?, 'run1', 1,
                        'INCONCLUSIVE', 'NONE', NULL, NULL, NULL, NULL, 'derivation', 1000.0
                    );
                """, (temp_cid,))

                # 1. DELETE FROM claims must be blocked by trg_claims_prevent_delete
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("DELETE FROM claims WHERE claim_id = ?;", (temp_cid,))
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
                self.assertIn("cannot delete claim with associated attempts", str(ctx.exception))

                # 2. INSERT OR REPLACE INTO claims must be blocked by trg_claims_no_replace
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("""
                        INSERT OR REPLACE INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                        VALUES (?, 'Mutated statement via REPLACE', ?, 'STANDARD', 'OPEN', 1000.0, 1000.0);
                    """, (temp_cid, temp_hash))
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
            finally:
                conn.execute("ROLLBACK TO test_29_sp;")

    def test_30_attempts_and_artifacts_replace_and_delete_guards(self):
        """R14-6: Certified attempts and oracle artifacts cannot be deleted or replaced."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_30_sp;")
            try:
                # 1. Oracle artifacts immutable delete
                row_art = conn.execute("SELECT artifact_hash FROM oracle_artifacts LIMIT 1;").fetchone()
                self.assertIsNotNone(row_art)
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("DELETE FROM oracle_artifacts WHERE artifact_hash = ?;", (row_art[0],))
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
                self.assertIn("append-only", str(ctx.exception))

                # 2. Terminal/certified attempt immutable delete
                row_att = conn.execute("SELECT attempt_id FROM attempts WHERE attempt_status IN ('ORACLE_VERIFIED', 'INTERVAL_CERTIFIED') LIMIT 1;").fetchone()
                self.assertIsNotNone(row_att)
                att_id = row_att[0]
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("DELETE FROM attempts WHERE attempt_id = ?;", (att_id,))
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
                self.assertIn("immutable", str(ctx.exception))

                # 3. Terminal/certified attempt INSERT OR REPLACE blocked
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("""
                        INSERT OR REPLACE INTO attempts (
                            attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                            oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                        ) VALUES (
                            ?, 'M0_01_HARDY_INFINITY_ZEROS', 'run_malicious', 1,
                            'INCONCLUSIVE', 'NONE', NULL, NULL, NULL, NULL, 'malicious replace', 1000.0
                        );
                    """, (att_id,))
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
            finally:
                conn.execute("ROLLBACK TO test_30_sp;")

    def test_31_verified_computation_insert_blocked(self):
        """R15 (R14-7): direct INSERT of a VERIFIED_COMPUTATION claim is blocked; insert OPEN and promote."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_31_sp;")
            try:
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("""
                        INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                        VALUES ('TEST_VC_DIRECT_INSERT', 'x', 'thash_vc_direct_insert', 'STANDARD', 'VERIFIED_COMPUTATION', 1000.0, 1000.0);
                    """)
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
                self.assertIn("must be inserted OPEN", str(ctx.exception))
            finally:
                conn.execute("ROLLBACK TO test_31_sp;")

    def test_32_verified_computation_promotion_requires_certified_attempt(self):
        """R15 (R14-7): promotion to VERIFIED_COMPUTATION without a certified attempt is blocked."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_32_sp;")
            try:
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES ('TEST_VC_NO_ATTEMPT', 'temp claim', 'thash_vc_no_attempt', 'STANDARD', 'OPEN', 1000.0, 1000.0);
                """)
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("UPDATE claims SET claim_status = 'VERIFIED_COMPUTATION' WHERE claim_id = 'TEST_VC_NO_ATTEMPT';")
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
                self.assertIn("requires a certified attempt", str(ctx.exception))
            finally:
                conn.execute("ROLLBACK TO test_32_sp;")

    def test_33_verified_computation_promotion_succeeds_and_is_registered(self):
        """R15 (R14-7): with a PASS artifact + ORACLE_VERIFIED attempt, promotion succeeds.
        Read-only check: the production Robin finite-computation claim carries the new status."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_33_sp;")
            try:
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES ('TEST_VC_PROMOTE_OK', 'temp claim', 'thash_vc_promote_ok', 'STANDARD', 'OPEN', 1000.0, 1000.0);
                """)
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (
                        'art_vc_promote_ok', 'TEST_VC_PROMOTE_OK', 'STANDARD', 'EXACT_ARITHMETIC',
                        'FLINT_ARB', 'FLINT_ARB_C', 'CERTIFYING', 'PASS',
                        'MPMATH', 'MPMATH_PYTHON', 'NUMERICAL_CROSSCHECK', 'PASS',
                        '{}', '{}', 1000.0
                    );
                """)
                conn.execute("""
                    INSERT INTO attempts (
                        attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                        oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                    ) VALUES (
                        'ATT_VC_PROMOTE_OK', 'TEST_VC_PROMOTE_OK', 'run1', 1,
                        'ORACLE_VERIFIED', 'EXACT_ARITHMETIC', 'art_vc_promote_ok', NULL, NULL, NULL, 'derivation', 1000.0
                    );
                """)
                conn.execute("UPDATE claims SET claim_status = 'VERIFIED_COMPUTATION' WHERE claim_id = 'TEST_VC_PROMOTE_OK';")
                st = conn.execute("SELECT claim_status FROM claims WHERE claim_id = 'TEST_VC_PROMOTE_OK';").fetchone()[0]
                self.assertEqual(st, "VERIFIED_COMPUTATION")

                row = conn.execute("SELECT claim_status FROM claims WHERE claim_id = 'CLAIM_ROBIN_CRITERION_FINITE_5040_5041';").fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(row[0], "VERIFIED_COMPUTATION", "migrated Robin finite-computation claim must carry VERIFIED_COMPUTATION")
            finally:
                conn.execute("ROLLBACK TO test_33_sp;")

    def test_34_refuted_attempt_against_verified_computation_blocked(self):
        """R15 (R14-7): REFUTED records against VERIFIED_COMPUTATION claims are blocked like KNOWN_*."""
        with self.cat._connect() as conn:
            conn.execute("SAVEPOINT test_34_sp;")
            try:
                conn.execute("""
                    INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES ('TEST_VC_REFUTE', 'temp claim', 'thash_vc_refute', 'STANDARD', 'OPEN', 1000.0, 1000.0);
                """)
                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (
                        'art_vc_refute_pass', 'TEST_VC_REFUTE', 'STANDARD', 'EXACT_ARITHMETIC',
                        'FLINT_ARB', 'FLINT_ARB_C', 'CERTIFYING', 'PASS',
                        'MPMATH', 'MPMATH_PYTHON', 'NUMERICAL_CROSSCHECK', 'PASS',
                        '{}', '{}', 1000.0
                    );
                """)
                conn.execute("""
                    INSERT INTO attempts (
                        attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                        oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                    ) VALUES (
                        'ATT_VC_REFUTE_CERT', 'TEST_VC_REFUTE', 'run1', 1,
                        'ORACLE_VERIFIED', 'EXACT_ARITHMETIC', 'art_vc_refute_pass', NULL, NULL, NULL, 'derivation', 1000.0
                    );
                """)
                conn.execute("UPDATE claims SET claim_status = 'VERIFIED_COMPUTATION' WHERE claim_id = 'TEST_VC_REFUTE';")

                conn.execute("""
                    INSERT INTO oracle_artifacts (
                        artifact_hash, claim_id, convention_id, verification_scope,
                        engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                        engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                        input_payload, output_payload, created_at
                    ) VALUES (
                        'art_vc_refute_fail', 'TEST_VC_REFUTE', 'STANDARD', 'EXACT_ARITHMETIC',
                        'FLINT_ARB', 'FLINT_ARB_C', 'CERTIFYING', 'FAIL',
                        'MPMATH', 'MPMATH_PYTHON', 'NUMERICAL_CROSSCHECK', 'FAIL',
                        '{}', '{}', 1000.0
                    );
                """)
                with self.assertRaises(sqlite3.IntegrityError) as ctx:
                    conn.execute("""
                        INSERT INTO attempts (
                            attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                            oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                        ) VALUES (
                            'ATT_VC_REFUTE_ILLEGAL', 'TEST_VC_REFUTE', 'run2', 2,
                            'REFUTED', 'EXACT_ARITHMETIC', 'art_vc_refute_fail', NULL, 'illegal', 'COUNTEREXAMPLE_WITNESS', 'derivation', 1000.0
                        );
                    """)
                self.assertIn("CATALOG_ERROR", str(ctx.exception))
                self.assertIn("VERIFIED_COMPUTATION", str(ctx.exception))
            finally:
                conn.execute("ROLLBACK TO test_34_sp;")

    def test_35_register_reuses_existing_claim_id_when_statement_matches(self):
        """R16 soak finding + GPT-6 Astra Round 18 audit remedy: register() under an
        existing claim id may only reuse the existing claim row when the incoming
        statement is identical (same text_hash, canonical_statement, convention_id) to
        the one already stored. INSERT OR IGNORE cannot be used here — BEFORE INSERT
        triggers fire before conflict resolution, so trg_claims_no_replace aborts the
        statement when the claim id already exists with attempts/artifacts (found live
        by the R16 soak run)."""
        import shutil
        import tempfile

        from reinmann.catalog.lemma_catalog import LemmaCatalog

        tmp_dir = tempfile.mkdtemp(prefix="reinmann_register_reuse_")
        tmp_db = Path(tmp_dir) / "catalog_copy.db"
        shutil.copy2(self.cat.db_path, tmp_db)
        try:
            cat = LemmaCatalog(db_path=tmp_db)
            claim_id = "M0_01_HARDY_INFINITY_ZEROS"
            with cat._connect() as conn:
                row = conn.execute(
                    "SELECT canonical_statement, convention_id FROM claims WHERE claim_id = ?;", (claim_id,)
                ).fetchone()
                self.assertIsNotNone(row, "regression target claim missing from catalog")
                same_statement, same_convention = row["canonical_statement"], row["convention_id"]
                before = conn.execute(
                    "SELECT COUNT(*) AS n FROM attempts WHERE claim_id = ?;", (claim_id,)
                ).fetchone()["n"]
                self.assertGreater(before, 0)
                before_status = conn.execute(
                    "SELECT claim_status FROM claims WHERE claim_id = ?;", (claim_id,)
                ).fetchone()["claim_status"]

            result = cat.register(
                lemma_id="MILESTONE_TEST_REUSE_R99",
                statement=same_statement,
                claim_registry_id=claim_id,
                convention_id=same_convention,
                attempt_status="REVIEW_REJECTED",
                verification_scope="NONE",
                run_id="TEST_RUN_REUSE",
            )
            self.assertIsNotNone(result)

            with cat._connect() as conn:
                after = conn.execute(
                    "SELECT COUNT(*) AS n FROM attempts WHERE claim_id = ?;", (claim_id,)
                ).fetchone()["n"]
                after_status = conn.execute(
                    "SELECT claim_status FROM claims WHERE claim_id = ?;", (claim_id,)
                ).fetchone()["claim_status"]
                new_attempt = conn.execute(
                    "SELECT attempt_status FROM attempts WHERE attempt_id = ?;",
                    ("ATTEMPT_MILESTONE_TEST_REUSE_R99",),
                ).fetchone()
            self.assertEqual(after, before + 1, "new attempt must be recorded against the reused claim")
            self.assertEqual(after_status, before_status, "reuse must not alter the existing claim status")
            self.assertIsNotNone(new_attempt)
            self.assertEqual(new_attempt["attempt_status"], "REVIEW_REJECTED")
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_36_register_rejects_claim_id_reuse_with_different_statement(self):
        """GPT-6 Astra Round 18 audit: register() must NOT silently bind an attempt to an
        existing claim_id when the incoming statement differs from the one already stored
        under that id (identity conflation). It must raise ClaimIdentityConflict instead,
        and the existing claim/attempts must be left untouched."""
        import shutil
        import tempfile

        from reinmann.catalog.lemma_catalog import ClaimIdentityConflict, LemmaCatalog

        tmp_dir = tempfile.mkdtemp(prefix="reinmann_register_conflict_")
        tmp_db = Path(tmp_dir) / "catalog_copy.db"
        shutil.copy2(self.cat.db_path, tmp_db)
        try:
            cat = LemmaCatalog(db_path=tmp_db)
            claim_id = "M0_01_HARDY_INFINITY_ZEROS"
            with cat._connect() as conn:
                before = conn.execute(
                    "SELECT COUNT(*) AS n FROM attempts WHERE claim_id = ?;", (claim_id,)
                ).fetchone()["n"]

            with self.assertRaises(ClaimIdentityConflict):
                cat.register(
                    lemma_id="MILESTONE_TEST_CONFLICT_R99",
                    statement="A completely different proposition never registered under this id before.",
                    claim_registry_id=claim_id,
                    attempt_status="REVIEW_REJECTED",
                    verification_scope="NONE",
                    run_id="TEST_RUN_CONFLICT",
                )

            with cat._connect() as conn:
                after = conn.execute(
                    "SELECT COUNT(*) AS n FROM attempts WHERE claim_id = ?;", (claim_id,)
                ).fetchone()["n"]
                orphan_attempt = conn.execute(
                    "SELECT attempt_id FROM attempts WHERE attempt_id = ?;",
                    ("ATTEMPT_MILESTONE_TEST_CONFLICT_R99",),
                ).fetchone()
            self.assertEqual(after, before, "a rejected conflict must not add an attempt row")
            self.assertIsNone(orphan_attempt)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_37_register_with_derivation_text_records_attempt_without_mutating_claim(self):
        """Verifies decoupled attempt derivation: passing canonical statement as statement
        and distinct derivation text as derivation_text succeeds, preserves the canonical
        claim row, and records the derivation text in attempts.derivation_text."""
        import shutil
        import tempfile

        from reinmann.catalog.lemma_catalog import LemmaCatalog

        tmp_dir = tempfile.mkdtemp(prefix="reinmann_register_derivation_")
        tmp_db = Path(tmp_dir) / "catalog_copy.db"
        shutil.copy2(self.cat.db_path, tmp_db)
        try:
            cat = LemmaCatalog(db_path=tmp_db)
            claim_id = "M0_01_HARDY_INFINITY_ZEROS"
            with cat._connect() as conn:
                row = conn.execute(
                    "SELECT canonical_statement, convention_id FROM claims WHERE claim_id = ?;", (claim_id,)
                ).fetchone()
                self.assertIsNotNone(row)
                canonical_stmt, canonical_conv = row["canonical_statement"], row["convention_id"]
                before_count = conn.execute(
                    "SELECT COUNT(*) AS n FROM attempts WHERE claim_id = ?;", (claim_id,)
                ).fetchone()["n"]

            derivation = "Hardy Theorem: Infinitely Many Zeros: By considering Z(t) = exp(i theta(t)) zeta(1/2+it)..."
            rec = cat.register(
                lemma_id="MILESTONE_TEST_DERIVATION_R99",
                statement=canonical_stmt,
                derivation_text=derivation,
                claim_registry_id=claim_id,
                convention_id=canonical_conv,
                attempt_status="REVIEW_REJECTED",
                verification_scope="NONE",
                run_id="TEST_RUN_DERIVATION",
            )
            self.assertIsNotNone(rec)

            with cat._connect() as conn:
                after_count = conn.execute(
                    "SELECT COUNT(*) AS n FROM attempts WHERE claim_id = ?;", (claim_id,)
                ).fetchone()["n"]
                self.assertEqual(after_count, before_count + 1)
                attempt_row = conn.execute(
                    "SELECT claim_id, derivation_text, attempt_status FROM attempts WHERE attempt_id = ?;",
                    ("ATTEMPT_MILESTONE_TEST_DERIVATION_R99",)
                ).fetchone()
                self.assertIsNotNone(attempt_row)
                self.assertEqual(attempt_row["claim_id"], claim_id)
                self.assertEqual(attempt_row["derivation_text"], derivation)
                self.assertEqual(attempt_row["attempt_status"], "REVIEW_REJECTED")

                # Ensure canonical statement in claims was not modified
                claim_row = conn.execute(
                    "SELECT canonical_statement FROM claims WHERE claim_id = ?;", (claim_id,)
                ).fetchone()
                self.assertEqual(claim_row["canonical_statement"], canonical_stmt)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

if __name__ == "__main__":
    unittest.main()

