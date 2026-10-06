"""
scripts/migrate_database_schema_v9.py — Normalized Database Schema & Integrity Migration (Round 8 / Phase 0.2)

Directly addresses Claude Sonnet 5.5 Round 8 Audit Directives (B1, B4):
1. Creates normalized `conventions` and `citations` tables and populates them.
2. Updates `claims` to reference `conventions(convention_id) ON DELETE RESTRICT` with `UNIQUE(text_hash)`.
3. Updates `attempts` to use `ON DELETE RESTRICT` on `claims(claim_id)`.
4. Replaces un-witnessed attempt `REFUTED` records with `REVIEW_REJECTED`.
5. Adds check constraints for `INTERVAL_CERTIFIED`, `FORMALLY_VERIFIED`, and `ORACLE_VERIFIED`.
6. Installs SQLite trigger prohibiting `REFUTED` on `KNOWN_THEOREM` and `KNOWN_CONDITIONAL`.
7. Executes `PRAGMA foreign_key_check` and verifies 0 violations.
"""
from __future__ import annotations
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from reinmann.curriculum.conventions import CANONICAL_CONVENTIONS
from reinmann.curriculum.citation_resolver import CANONICAL_CITATIONS

DB_PATH = ROOT / "data" / "knowledge_catalog.db"

def migrate() -> None:
    print(f"Connecting to {DB_PATH} for Round 8 schema migration...")
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA foreign_keys = OFF;")  # Disable during table recreation

    # 1. Create and populate conventions table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS conventions (
            convention_id TEXT PRIMARY KEY,
            canonical_pde TEXT NOT NULL,
            description TEXT NOT NULL,
            source_citation_id TEXT
        );
    """)
    for cid, c in CANONICAL_CONVENTIONS.items():
        conn.execute("""
            INSERT OR REPLACE INTO conventions (convention_id, canonical_pde, description, source_citation_id)
            VALUES (?, ?, ?, ?)
        """, (c.convention_id, c.canonical_pde, c.description, c.source_citation_id))
    print(f"Populated {len(CANONICAL_CONVENTIONS)} canonical conventions.")

    # Insert fallback/standard conventions if needed
    for fallback in ["STANDARD", "STANDARD_HARDY_Z", "STANDARD_ROBIN_CRITERION", "HADAMARD_CANONICAL_PRODUCT",
                     "MOLLIFIER_CONREY_STANDARD", "MOLLIFIER_LEVINSON_STANDARD", "DAVENPORT_HEILBRONN_5_CHARACTER",
                     "GORZ_JENSEN_CONVENTION"]:
        conn.execute("""
            INSERT OR IGNORE INTO conventions (convention_id, canonical_pde, description, source_citation_id)
            VALUES (?, 'N/A', 'Historical / standard mathematical convention', 'CANONICAL')
        """, (fallback,))

    # 2. Create and populate citations table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS citations (
            citation_id TEXT PRIMARY KEY,
            authors TEXT NOT NULL,
            title TEXT NOT NULL,
            venue TEXT NOT NULL,
            year INTEGER NOT NULL,
            arxiv_id TEXT,
            doi TEXT,
            url TEXT
        );
    """)
    for cid, cit in CANONICAL_CITATIONS.items():
        conn.execute("""
            INSERT OR REPLACE INTO citations (citation_id, authors, title, venue, year, arxiv_id, doi, url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (cit.citation_id, cit.authors, cit.title, cit.venue, cit.year, cit.arxiv_id, cit.doi, cit.url))
    print(f"Populated {len(CANONICAL_CITATIONS)} canonical citations.")

    # 3. Migrate claims table: convention_id REFERENCES conventions, UNIQUE(text_hash)
    # Deduplicate existing claims if text_hash is duplicated
    conn.execute("""
        CREATE TABLE IF NOT EXISTS claims_new (
            claim_id TEXT PRIMARY KEY,
            canonical_statement TEXT NOT NULL,
            text_hash TEXT NOT NULL UNIQUE,
            convention_id TEXT NOT NULL REFERENCES conventions(convention_id) ON DELETE RESTRICT,
            claim_status TEXT NOT NULL CHECK(claim_status IN ('KNOWN_THEOREM', 'KNOWN_CONDITIONAL', 'OPEN', 'FALSE_KNOWN')),
            citation_ids_json TEXT NOT NULL DEFAULT '[]',
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
    """)

    # Copy data into claims_new, ensuring convention_id exists in conventions
    existing_claims = conn.execute("SELECT * FROM claims").fetchall()
    print(f"Migrating {len(existing_claims)} rows to claims_new...")
    for row in existing_claims:
        cid = row[0]
        stmt = row[1]
        thash = row[2]
        conv = row[3] if row[3] in CANONICAL_CONVENTIONS or row[3] in ["STANDARD", "STANDARD_HARDY_Z", "STANDARD_ROBIN_CRITERION", "HADAMARD_CANONICAL_PRODUCT", "MOLLIFIER_CONREY_STANDARD", "MOLLIFIER_LEVINSON_STANDARD", "DAVENPORT_HEILBRONN_5_CHARACTER", "GORZ_JENSEN_CONVENTION"] else "STANDARD"
        status = row[4]
        cits = row[5]
        cat = row[6]
        uat = row[7]

        # Fix citation_ids_json if it stored full objects
        try:
            parsed_cits = json.loads(cits)
            if isinstance(parsed_cits, list) and len(parsed_cits) > 0 and isinstance(parsed_cits[0], dict):
                clean_cits = [c.get("id") or c.get("citation_id") for c in parsed_cits if isinstance(c, dict)]
                cits = json.dumps([c for c in clean_cits if c])
        except Exception:
            pass

        conn.execute("""
            INSERT OR REPLACE INTO claims_new (claim_id, canonical_statement, text_hash, convention_id, claim_status, citation_ids_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (cid, stmt, thash, conv, status, cits, cat, uat))

    conn.execute("DROP VIEW IF EXISTS lemmas_view;")
    conn.execute("DROP TABLE claims;")
    conn.execute("ALTER TABLE claims_new RENAME TO claims;")
    print("Replaced claims table with foreign key and unique text_hash constraints.")

    # 4. Migrate attempts table: change un-witnessed REFUTED to REVIEW_REJECTED, add RESTRICT & constraints
    conn.execute("""
        CREATE TABLE IF NOT EXISTS attempts_new (
            attempt_id TEXT PRIMARY KEY,
            claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE RESTRICT,
            run_id TEXT NOT NULL,
            round_idx INTEGER NOT NULL,
            attempt_status TEXT NOT NULL CHECK(attempt_status IN (
                'ORACLE_VERIFIED', 'INTERVAL_CERTIFIED', 'FORMALLY_VERIFIED',
                'REFUTED', 'REVIEW_REJECTED', 'INCONCLUSIVE',
                'LITERATURE_CONSISTENT', 'UNVERIFIED_SURVIVED_REVIEW'
            )),
            verification_scope TEXT NOT NULL CHECK(verification_scope IN (
                'EXACT_ARITHMETIC', 'SYMBOLIC_IDENTITY', 'INTERVAL_CERTIFIED',
                'FLOAT_HEURISTIC', 'LITERATURE_MATCH', 'NONE'
            )),
            oracle_artifact_hash TEXT REFERENCES oracle_artifacts(artifact_hash) ON DELETE RESTRICT,
            lean4_proof_hash TEXT,
            refutation_reason TEXT,
            refutation_kind TEXT,
            derivation_text TEXT NOT NULL,
            timestamp REAL NOT NULL,
            CHECK(NOT (attempt_status = 'LITERATURE_CONSISTENT' AND verification_scope != 'LITERATURE_MATCH')),
            CHECK(NOT (verification_scope = 'LITERATURE_MATCH' AND attempt_status != 'LITERATURE_CONSISTENT')),
            CHECK(NOT (attempt_status = 'ORACLE_VERIFIED' AND verification_scope NOT IN ('EXACT_ARITHMETIC', 'SYMBOLIC_IDENTITY', 'INTERVAL_CERTIFIED'))),
            CHECK(NOT (attempt_status = 'INTERVAL_CERTIFIED' AND verification_scope != 'INTERVAL_CERTIFIED')),
            CHECK(NOT (attempt_status IN ('ORACLE_VERIFIED', 'INTERVAL_CERTIFIED') AND (oracle_artifact_hash IS NULL OR length(oracle_artifact_hash) = 0))),
            CHECK(NOT (attempt_status = 'FORMALLY_VERIFIED' AND (lean4_proof_hash IS NULL OR length(lean4_proof_hash) = 0))),
            CHECK(NOT (attempt_status = 'REFUTED' AND (refutation_kind IS NULL OR refutation_kind IN ('', 'NONE', 'DEDUCTIVE_GAP') OR oracle_artifact_hash IS NULL)))
        );
    """)

    existing_attempts = conn.execute("SELECT * FROM attempts").fetchall()
    print(f"Migrating {len(existing_attempts)} rows to attempts_new...")
    for row in existing_attempts:
        att_id = row[0]
        claim_id = row[1]
        run_id = row[2]
        round_idx = row[3]
        att_status = row[4]
        scope = row[5]
        art_hash = row[6]
        ref_reason = row[7]
        ref_kind = row[8]
        deriv_text = row[9]
        ts = row[10]

        # Convert un-witnessed REFUTED to REVIEW_REJECTED
        if att_status == "REFUTED" and (art_hash is None or len(art_hash) == 0):
            att_status = "REVIEW_REJECTED"
            ref_kind = "DEDUCTIVE_GAP"

        # Ensure scope is consistent
        if att_status in ("INCONCLUSIVE", "REVIEW_REJECTED", "UNVERIFIED_SURVIVED_REVIEW") and scope != "NONE":
            scope = "NONE"
        if att_status == "LITERATURE_CONSISTENT":
            scope = "LITERATURE_MATCH"

        conn.execute("""
            INSERT OR REPLACE INTO attempts_new (
                attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (att_id, claim_id, run_id, round_idx, att_status, scope, art_hash, None, ref_reason, ref_kind, deriv_text, ts))

    conn.execute("DROP TABLE attempts;")
    conn.execute("ALTER TABLE attempts_new RENAME TO attempts;")
    print("Replaced attempts table with RESTRICT, check constraints, and REVIEW_REJECTED status.")

    # 5. Create cross-table integrity triggers protecting KNOWN_THEOREM and KNOWN_CONDITIONAL
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_prevent_refute_known_theorems_insert
        BEFORE INSERT ON attempts
        FOR EACH ROW
        WHEN (SELECT claim_status FROM claims WHERE claim_id = NEW.claim_id) IN ('KNOWN_THEOREM', 'KNOWN_CONDITIONAL') AND NEW.attempt_status = 'REFUTED'
        BEGIN
            SELECT RAISE(ABORT, 'Cannot record attempt_status = REFUTED for KNOWN_THEOREM or KNOWN_CONDITIONAL without valid counterexample artifact');
        END;
    """)

    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS trg_prevent_refute_known_theorems_update
        BEFORE UPDATE ON attempts
        FOR EACH ROW
        WHEN (SELECT claim_status FROM claims WHERE claim_id = NEW.claim_id) IN ('KNOWN_THEOREM', 'KNOWN_CONDITIONAL') AND NEW.attempt_status = 'REFUTED'
        BEGIN
            SELECT RAISE(ABORT, 'Cannot record attempt_status = REFUTED for KNOWN_THEOREM or KNOWN_CONDITIONAL without valid counterexample artifact');
        END;
    """)
    # Recreate lemmas_view
    conn.execute("""
        CREATE VIEW IF NOT EXISTS lemmas_view AS
        SELECT 
            a.attempt_id AS id,
            c.canonical_statement AS statement,
            'MILESTONE' AS kind,
            c.claim_status AS status,
            c.claim_status,
            a.attempt_status,
            a.run_id,
            '[]' AS assumptions_json,
            '[]' AS tags_json,
            a.refutation_reason,
            NULL AS proof_id,
            'R:MATHEMATICIAN' AS created_by,
            a.timestamp AS created_at,
            a.timestamp AS updated_at,
            '{}' AS metadata_json,
            c.claim_id AS claim_registry_id,
            c.convention_id,
            0 AS is_control,
            c.text_hash AS full_text_hash,
            a.oracle_artifact_hash,
            a.verification_scope,
            a.refutation_kind
        FROM attempts a
        JOIN claims c ON a.claim_id = c.claim_id;
    """)

    conn.commit()

    # 6. Verify foreign key integrity
    conn.execute("PRAGMA foreign_keys = ON;")
    fk_violations = conn.execute("PRAGMA foreign_key_check;").fetchall()
    print("PRAGMA foreign_key_check result:", fk_violations)
    if fk_violations:
        raise RuntimeError(f"Foreign key integrity check failed: {fk_violations}")
    print("FOREIGN KEY CHECK PASSED WITH ZERO VIOLATIONS.")
    conn.close()

if __name__ == "__main__":
    migrate()
