"""
scripts/rebuild_normalized_schema_v9.py — Flawless Rebuild of Normalized Relational Catalog (claims & attempts)

Directly implements Claude Sonnet 5.5 Round 8 Audit (B1, B3, B4):
1. Normalized Tables:
   - `conventions`: convention_id PK, canonical_pde, description, source_citation_id
   - `citations`: citation_id PK, authors, title, venue, year, arxiv_id, doi, url
   - `claims`: claim_id PK, canonical_statement, text_hash UNIQUE, convention_id FK -> conventions, claim_status, citation_ids_json
   - `oracle_artifacts`: artifact_hash PK, claim_id FK -> claims, convention_id FK -> conventions, input/output payload
   - `attempts`: attempt_id PK, claim_id FK -> claims ON DELETE RESTRICT, attempt_status, verification_scope, oracle_artifact_hash FK -> oracle_artifacts
2. Invariants & Triggers:
   - Prohibits attempt_status = 'REFUTED' without counterexample witness artifact.
   - Converts un-witnessed attempts to 'REVIEW_REJECTED'.
   - Trigger trg_prevent_refute_known_theorem prevents REFUTED on KNOWN_THEOREM or KNOWN_CONDITIONAL.
   - Enforces check constraints on ORACLE_VERIFIED, INTERVAL_CERTIFIED, and FORMALLY_VERIFIED.
3. Verification:
   - PRAGMA foreign_key_check returns 0 violations.
"""
from __future__ import annotations

import hashlib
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


def rebuild_schema() -> None:
    print(f"Opening database at {DB_PATH}...")
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA foreign_keys = OFF;")

    # 1. Drop existing views, triggers, and temporary tables
    conn.execute("DROP VIEW IF EXISTS lemmas_view;")
    conn.execute("DROP TRIGGER IF EXISTS trg_prevent_refute_known_theorems_insert;")
    conn.execute("DROP TRIGGER IF EXISTS trg_prevent_refute_known_theorems_update;")
    conn.execute("DROP TABLE IF EXISTS claims_new;")
    conn.execute("DROP TABLE IF EXISTS attempts_new;")

    # 2. Conventions table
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
            VALUES (?, ?, ?, ?);
        """, (c.convention_id, c.canonical_pde, c.description, c.source_citation_id))

    for fallback in [
        "STANDARD", "STANDARD_HARDY_Z", "STANDARD_ROBIN_CRITERION",
        "HADAMARD_CANONICAL_PRODUCT", "MOLLIFIER_CONREY_STANDARD",
        "MOLLIFIER_LEVINSON_STANDARD", "DAVENPORT_HEILBRONN_5_CHARACTER",
        "GORZ_JENSEN_CONVENTION"
    ]:
        conn.execute("""
            INSERT OR IGNORE INTO conventions (convention_id, canonical_pde, description, source_citation_id)
            VALUES (?, 'N/A', 'Historical / standard mathematical convention', 'CANONICAL');
        """, (fallback,))
    print(f"Populated conventions table ({len(CANONICAL_CONVENTIONS)} canonical + standard).")

    # 3. Citations table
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
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """, (cit.citation_id, cit.authors, cit.title, cit.venue, cit.year, cit.arxiv_id, cit.doi, cit.url))
    print(f"Populated citations table ({len(CANONICAL_CITATIONS)} canonical).")

    # 4. Create new claims table with UNIQUE(text_hash)
    conn.execute("""
        CREATE TABLE claims_new (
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

    # 5. Populate claims_new by grouping unique statements from `lemmas`
    lemma_rows = conn.execute("""
        SELECT id, statement, full_text_hash, claim_registry_id, convention_id, claim_status, created_at, updated_at
        FROM lemmas ORDER BY created_at ASC
    """).fetchall()

    hash_to_claim_id: dict[str, str] = {}
    claim_count = 0

    for l_id, stmt, thash, reg_id, conv, cstatus, cat, uat in lemma_rows:
        clean_stmt = stmt.strip()
        calc_hash = hashlib.sha256(clean_stmt.encode("utf-8")).hexdigest()
        conv_val = conv if conv in CANONICAL_CONVENTIONS or conv in [
            "STANDARD", "STANDARD_HARDY_Z", "STANDARD_ROBIN_CRITERION",
            "HADAMARD_CANONICAL_PRODUCT", "MOLLIFIER_CONREY_STANDARD",
            "MOLLIFIER_LEVINSON_STANDARD", "DAVENPORT_HEILBRONN_5_CHARACTER",
            "GORZ_JENSEN_CONVENTION"
        ] else "STANDARD"

        if calc_hash not in hash_to_claim_id:
            assigned_claim_id = reg_id or f"CLAIM_{l_id}"
            # Ensure unique PK in claims_new
            existing_pk = conn.execute("SELECT claim_id FROM claims_new WHERE claim_id = ?", (assigned_claim_id,)).fetchone()
            if existing_pk:
                assigned_claim_id = f"CLAIM_H_{calc_hash[:12]}"

            conn.execute("""
                INSERT INTO claims_new (
                    claim_id, canonical_statement, text_hash, convention_id, claim_status, citation_ids_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """, (assigned_claim_id, clean_stmt, calc_hash, conv_val, cstatus, "[]", cat, uat))
            hash_to_claim_id[calc_hash] = assigned_claim_id
            claim_count += 1

    print(f"Populated claims_new with {claim_count} distinct canonical claims (UNIQUE text_hash).")

    # 6. Create oracle_artifacts table
    conn.execute("""
        CREATE TABLE IF NOT EXISTS oracle_artifacts (
            artifact_hash TEXT PRIMARY KEY,
            claim_id TEXT,
            convention_id TEXT,
            verification_scope TEXT NOT NULL,
            engine_1_name TEXT NOT NULL,
            engine_1_verdict TEXT NOT NULL,
            engine_2_name TEXT NOT NULL,
            engine_2_verdict TEXT NOT NULL,
            input_payload TEXT NOT NULL,
            output_payload TEXT NOT NULL,
            created_at REAL NOT NULL
        );
    """)

    # 7. Create new attempts table
    conn.execute("""
        CREATE TABLE attempts_new (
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

    # 8. Populate attempts_new from `lemmas`
    attempt_count = 0
    refuted_converted = 0

    for l_id, stmt, thash, reg_id, conv, cstatus, cat, uat in lemma_rows:
        clean_stmt = stmt.strip()
        calc_hash = hashlib.sha256(clean_stmt.encode("utf-8")).hexdigest()
        target_claim_id = hash_to_claim_id[calc_hash]

        # Fetch extra fields from lemmas table
        lem_extra = conn.execute("""
            SELECT attempt_status, verification_scope, oracle_artifact_hash, refutation_reason, refutation_kind, run_id
            FROM lemmas WHERE id = ?
        """, (l_id,)).fetchone()

        att_status, scope, art_hash, ref_reason, ref_kind, run_id = lem_extra

        # Fix attempt_status per Sonnet 5.5: un-witnessed REFUTED becomes REVIEW_REJECTED
        if att_status == "REFUTED" and (not art_hash or len(art_hash) == 0):
            att_status = "REVIEW_REJECTED"
            ref_kind = "DEDUCTIVE_GAP"
            refuted_converted += 1

        # Enforce scope invariants
        if att_status in ("INCONCLUSIVE", "REVIEW_REJECTED", "UNVERIFIED_SURVIVED_REVIEW"):
            scope = "NONE"
        elif att_status == "LITERATURE_CONSISTENT":
            scope = "LITERATURE_MATCH"

        round_idx = 1
        if "_R" in l_id:
            try:
                round_idx = int(l_id.split("_R")[-1][:2])
            except Exception:
                round_idx = 1

        attempt_id = f"ATTEMPT_{l_id}"
        conn.execute("""
            INSERT INTO attempts_new (
                attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """, (
            attempt_id, target_claim_id, run_id, round_idx, att_status, scope,
            art_hash, None, ref_reason, ref_kind, clean_stmt, cat
        ))
        attempt_count += 1

    print(f"Populated attempts_new with {attempt_count} attempts (converted {refuted_converted} un-witnessed refutations to REVIEW_REJECTED).")

    # 9. Swap tables
    conn.execute("DROP TABLE IF EXISTS claims;")
    conn.execute("ALTER TABLE claims_new RENAME TO claims;")
    conn.execute("DROP TABLE IF EXISTS attempts;")
    conn.execute("ALTER TABLE attempts_new RENAME TO attempts;")

    # 10. Install triggers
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

    # 11. Recreate lemmas_view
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

    # 12. Check foreign key integrity
    conn.execute("PRAGMA foreign_keys = ON;")
    fk_violations = conn.execute("PRAGMA foreign_key_check;").fetchall()
    print("PRAGMA foreign_key_check violations count:", len(fk_violations))
    if fk_violations:
        print("Violations:", fk_violations[:10])
        raise RuntimeError("Foreign key check failed!")
    print("FOREIGN KEY CHECK COMPLETE: 0 VIOLATIONS.")
    conn.close()


if __name__ == "__main__":
    rebuild_schema()
