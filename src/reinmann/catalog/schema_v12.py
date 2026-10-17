"""
src/reinmann/catalog/schema_v12.py — Core catalog schema v12 (single source of truth).

Used by: LemmaCatalog._init_db, scripts/rebuild_normalized_schema_v12.py, and the test suite
(tests build an empty temporary database from this module; they never touch production data).

Round 12 changes vs v11 (Sonnet 5.5 Round 11 report, B4/B5):
  * Direct INSERT of KNOWN_* claims is blocked (claims must be inserted OPEN and promoted
    after >=1 citation exists).
  * claim_citations: UPDATE blocked; DELETE blocked when it would orphan a KNOWN_* claim.
  * Verdict linkage fires on UPDATE of attempt_status, oracle_artifact_hash, verification_scope, claim_id.
  * REFUTED requires an artifact whose combined verdict is FAIL.
  * FORMALLY_VERIFIED requires lean_proofs.status = 'VERIFIED'; verified proofs cannot be downgraded
    while referenced.
  * Engine disagreement is recordable: no verdict-equality CHECK; artifact_verdict is a STORED
    generated column = engine verdict if both agree, else INCONCLUSIVE.
  * engine_*_role records what each engine can certify; INTERVAL_CERTIFIED scope requires a
    CERTIFYING engine 1.
  * Non-oracle statuses (INCONCLUSIVE / REVIEW_REJECTED / UNVERIFIED_SURVIVED_REVIEW) require scope NONE.

Round 15 amendment (R14-7 closure, referee condition 6):
  * New claim_status value VERIFIED_COMPUTATION for certified finite-computation facts,
    distinct from literature KNOWN_* and from unresolved OPEN. Insertion must be OPEN;
    promotion requires >=1 certified attempt (ORACLE_VERIFIED / INTERVAL_CERTIFIED) and
    no REFUTED attempts. REFUTED records against such claims are blocked like KNOWN_*.
"""
from __future__ import annotations

import sqlite3

KNOWN = "('KNOWN_THEOREM', 'KNOWN_CONDITIONAL')"
KNOWN_OR_COMPUTED = "('KNOWN_THEOREM', 'KNOWN_CONDITIONAL', 'VERIFIED_COMPUTATION')"

TABLES: dict[str, str] = {
    "citations": """
        CREATE TABLE IF NOT EXISTS citations (
            citation_id TEXT PRIMARY KEY,
            authors TEXT NOT NULL,
            title TEXT NOT NULL,
            venue TEXT NOT NULL,
            year INTEGER NOT NULL,
            arxiv_id TEXT,
            doi TEXT,
            url TEXT
        )""",
    "conventions": """
        CREATE TABLE IF NOT EXISTS conventions (
            convention_id TEXT PRIMARY KEY,
            canonical_pde TEXT NOT NULL,
            description TEXT NOT NULL,
            source_citation_id TEXT REFERENCES citations(citation_id) ON DELETE RESTRICT
        )""",
    "claims": """
        CREATE TABLE IF NOT EXISTS claims (
            claim_id TEXT PRIMARY KEY,
            canonical_statement TEXT NOT NULL,
            text_hash TEXT NOT NULL UNIQUE,
            convention_id TEXT NOT NULL REFERENCES conventions(convention_id) ON DELETE RESTRICT,
            claim_status TEXT NOT NULL CHECK(claim_status IN ('KNOWN_THEOREM', 'KNOWN_CONDITIONAL', 'VERIFIED_COMPUTATION', 'OPEN', 'FALSE_KNOWN')),
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )""",
    "claim_citations": """
        CREATE TABLE IF NOT EXISTS claim_citations (
            claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE RESTRICT,
            citation_id TEXT NOT NULL REFERENCES citations(citation_id) ON DELETE RESTRICT,
            PRIMARY KEY (claim_id, citation_id)
        )""",
    "lean_proofs": """
        CREATE TABLE IF NOT EXISTS lean_proofs (
            proof_hash TEXT NOT NULL,
            claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE RESTRICT,
            theorem_name TEXT NOT NULL,
            toolchain TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('VERIFIED', 'IN_PROGRESS', 'FAILED')),
            created_at REAL NOT NULL,
            PRIMARY KEY (proof_hash, claim_id)
        )""",
    "oracle_artifacts": """
        CREATE TABLE IF NOT EXISTS oracle_artifacts (
            artifact_id INTEGER PRIMARY KEY AUTOINCREMENT,
            artifact_hash TEXT NOT NULL,
            claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE RESTRICT,
            convention_id TEXT NOT NULL REFERENCES conventions(convention_id) ON DELETE RESTRICT,
            verification_scope TEXT NOT NULL CHECK(verification_scope IN ('EXACT_ARITHMETIC', 'SYMBOLIC_IDENTITY', 'INTERVAL_CERTIFIED', 'LEAN_KERNEL', 'ANALYTIC_QUADRATURE')),
            engine_1_name TEXT NOT NULL,
            engine_1_family TEXT NOT NULL,
            engine_1_role TEXT NOT NULL CHECK(engine_1_role IN ('CERTIFYING', 'SYMBOLIC', 'EXACT_INTEGER', 'NUMERICAL_CROSSCHECK')),
            engine_1_verdict TEXT NOT NULL CHECK(engine_1_verdict IN ('PASS', 'FAIL', 'INCONCLUSIVE')),
            engine_2_name TEXT NOT NULL,
            engine_2_family TEXT NOT NULL,
            engine_2_role TEXT NOT NULL CHECK(engine_2_role IN ('CERTIFYING', 'SYMBOLIC', 'EXACT_INTEGER', 'NUMERICAL_CROSSCHECK')),
            engine_2_verdict TEXT NOT NULL CHECK(engine_2_verdict IN ('PASS', 'FAIL', 'INCONCLUSIVE')),
            artifact_verdict TEXT GENERATED ALWAYS AS (
                CASE
                    WHEN (engine_1_role = 'CERTIFYING' AND engine_1_verdict = 'FAIL')
                      OR (engine_2_role = 'CERTIFYING' AND engine_2_verdict = 'FAIL') THEN 'FAIL'
                    WHEN engine_1_verdict = engine_2_verdict THEN engine_1_verdict
                    ELSE 'INCONCLUSIVE'
                END
            ) STORED,
            input_payload TEXT NOT NULL,
            output_payload TEXT NOT NULL,
            created_at REAL NOT NULL,
            UNIQUE (artifact_hash, claim_id, verification_scope),
            CHECK (engine_1_name != engine_2_name),
            CHECK (engine_1_family != engine_2_family),
            CHECK (NOT (verification_scope = 'INTERVAL_CERTIFIED' AND engine_1_role != 'CERTIFYING'))
        )""",
    "attempts": """
        CREATE TABLE IF NOT EXISTS attempts (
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
                'LEAN_KERNEL', 'ANALYTIC_QUADRATURE',
                'FLOAT_HEURISTIC', 'LITERATURE_MATCH', 'NONE'
            )),
            oracle_artifact_hash TEXT,
            lean4_proof_hash TEXT,
            refutation_reason TEXT,
            refutation_kind TEXT CHECK(refutation_kind IS NULL OR refutation_kind IN (
                'COUNTEREXAMPLE_WITNESS', 'PDE_COLLISION_WITNESS', 'ANALYTIC_OBSTRUCTION',
                'DEDUCTIVE_GAP'
            )),
            derivation_text TEXT NOT NULL,
            timestamp REAL NOT NULL,
            FOREIGN KEY (oracle_artifact_hash, claim_id, verification_scope)
                REFERENCES oracle_artifacts(artifact_hash, claim_id, verification_scope) ON DELETE RESTRICT,
            FOREIGN KEY (lean4_proof_hash, claim_id)
                REFERENCES lean_proofs(proof_hash, claim_id) ON DELETE RESTRICT,
            CHECK(NOT (attempt_status = 'LITERATURE_CONSISTENT' AND verification_scope != 'LITERATURE_MATCH')),
            CHECK(NOT (verification_scope = 'LITERATURE_MATCH' AND attempt_status != 'LITERATURE_CONSISTENT')),
            CHECK(NOT (attempt_status = 'ORACLE_VERIFIED' AND verification_scope NOT IN ('EXACT_ARITHMETIC', 'SYMBOLIC_IDENTITY', 'INTERVAL_CERTIFIED'))),
            CHECK(NOT (attempt_status = 'INTERVAL_CERTIFIED' AND verification_scope != 'INTERVAL_CERTIFIED')),
            CHECK(NOT (attempt_status IN ('ORACLE_VERIFIED', 'INTERVAL_CERTIFIED') AND (oracle_artifact_hash IS NULL OR length(oracle_artifact_hash) = 0))),
            CHECK(NOT (attempt_status = 'FORMALLY_VERIFIED' AND (lean4_proof_hash IS NULL OR length(lean4_proof_hash) = 0))),
            CHECK(NOT (attempt_status = 'REFUTED' AND (refutation_kind IS NULL OR oracle_artifact_hash IS NULL))),
            CHECK(NOT (attempt_status IN ('INCONCLUSIVE', 'REVIEW_REJECTED', 'UNVERIFIED_SURVIVED_REVIEW') AND verification_scope != 'NONE'))
        )""",
    "memory_entries": """
        CREATE TABLE IF NOT EXISTS memory_entries (
            id TEXT PRIMARY KEY,
            layer TEXT NOT NULL CHECK(layer IN ('MEM-POS','MEM-NEG','MEM-OPEN','MEM-NUM','MEM-COST')),
            canonical_hash TEXT NOT NULL,
            content_json TEXT NOT NULL,
            epistemic_status TEXT NOT NULL,
            model_family TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            superseded_by TEXT REFERENCES memory_entries(id),
            status TEXT DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','SUPERSEDED','INVALIDATED'))
        )""",
    "open_threads": """
        CREATE TABLE IF NOT EXISTS open_threads (
            id TEXT PRIMARY KEY,
            problem_statement TEXT NOT NULL,
            maturity TEXT DEFAULT 'PROPOSED' CHECK(maturity IN
                ('PROPOSED','UNDER_TEST','PARTIALLY_VERIFIED','REFUTED','PROMOTED')),
            claimed_by TEXT,
            claimed_at TIMESTAMP,
            effort_tokens_spent INTEGER DEFAULT 0,
            depends_on TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )""",
}

TABLE_ORDER = ["citations", "conventions", "claims", "claim_citations", "lean_proofs", "oracle_artifacts", "attempts", "memory_entries", "open_threads"]



def _abort(msg: str) -> str:
    return f"SELECT RAISE(ABORT, 'CATALOG_ERROR: {msg}');"


ART_VERDICT = (
    "(SELECT artifact_verdict FROM oracle_artifacts WHERE artifact_hash = NEW.oracle_artifact_hash "
    "AND claim_id = NEW.claim_id AND verification_scope = NEW.verification_scope)"
)

TRIGGERS: dict[str, str] = {
    "trg_oracle_artifacts_immutable_update": f"""
        CREATE TRIGGER trg_oracle_artifacts_immutable_update BEFORE UPDATE ON oracle_artifacts
        BEGIN {_abort('oracle_artifacts is append-only; updates prohibited')} END""",
    "trg_oracle_artifacts_immutable_delete": f"""
        CREATE TRIGGER trg_oracle_artifacts_immutable_delete BEFORE DELETE ON oracle_artifacts
        BEGIN {_abort('oracle_artifacts is append-only; deletions prohibited')} END""",
    "trg_oracle_artifacts_no_replace": f"""
        CREATE TRIGGER trg_oracle_artifacts_no_replace BEFORE INSERT ON oracle_artifacts FOR EACH ROW
        WHEN EXISTS (SELECT 1 FROM oracle_artifacts WHERE artifact_hash = NEW.artifact_hash
                     AND claim_id = NEW.claim_id AND verification_scope = NEW.verification_scope)
        BEGIN {_abort('oracle_artifacts is append-only; INSERT OR REPLACE of an existing artifact prohibited')} END""",
    "trg_oracle_artifacts_convention_match_insert": f"""
        CREATE TRIGGER trg_oracle_artifacts_convention_match_insert BEFORE INSERT ON oracle_artifacts FOR EACH ROW
        WHEN NEW.convention_id IS NOT (SELECT convention_id FROM claims WHERE claim_id = NEW.claim_id)
        BEGIN {_abort('oracle_artifacts convention_id must match claims convention_id')} END""",
    "trg_prevent_known_claim_insert": f"""
        CREATE TRIGGER trg_prevent_known_claim_insert BEFORE INSERT ON claims FOR EACH ROW
        WHEN NEW.claim_status IN {KNOWN}
        BEGIN {_abort('KNOWN_THEOREM/KNOWN_CONDITIONAL claims must be inserted OPEN and promoted after a citation exists')} END""",
    "trg_prevent_refute_known_theorems_insert": f"""
        CREATE TRIGGER trg_prevent_refute_known_theorems_insert BEFORE INSERT ON attempts FOR EACH ROW
        WHEN (SELECT claim_status FROM claims WHERE claim_id = NEW.claim_id) IN {KNOWN_OR_COMPUTED} AND NEW.attempt_status = 'REFUTED'
        BEGIN {_abort('cannot record REFUTED attempt against a KNOWN_*/VERIFIED_COMPUTATION claim; reclassify the claim first')} END""",
    "trg_prevent_refute_known_theorems_update": f"""
        CREATE TRIGGER trg_prevent_refute_known_theorems_update BEFORE UPDATE OF attempt_status ON attempts FOR EACH ROW
        WHEN (SELECT claim_status FROM claims WHERE claim_id = NEW.claim_id) IN {KNOWN_OR_COMPUTED} AND NEW.attempt_status = 'REFUTED'
        BEGIN {_abort('cannot update attempt to REFUTED against a KNOWN_*/VERIFIED_COMPUTATION claim; reclassify the claim first')} END""",
    "trg_prevent_attempts_claim_reassign_to_known": f"""
        CREATE TRIGGER trg_prevent_attempts_claim_reassign_to_known BEFORE UPDATE OF claim_id ON attempts FOR EACH ROW
        WHEN NEW.attempt_status = 'REFUTED' AND (SELECT claim_status FROM claims WHERE claim_id = NEW.claim_id) IN {KNOWN_OR_COMPUTED}
        BEGIN {_abort('cannot reassign REFUTED attempt to a KNOWN/VERIFIED_COMPUTATION claim')} END""",
    "trg_prevent_verified_computation_claim_insert": f"""
        CREATE TRIGGER trg_prevent_verified_computation_claim_insert BEFORE INSERT ON claims FOR EACH ROW
        WHEN NEW.claim_status = 'VERIFIED_COMPUTATION'
        BEGIN {_abort('VERIFIED_COMPUTATION claims must be inserted OPEN and promoted after a certified attempt exists')} END""",
    "trg_prevent_verified_computation_without_certified_attempt": f"""
        CREATE TRIGGER trg_prevent_verified_computation_without_certified_attempt BEFORE UPDATE OF claim_status ON claims FOR EACH ROW
        WHEN NEW.claim_status = 'VERIFIED_COMPUTATION'
             AND (NOT EXISTS (SELECT 1 FROM attempts WHERE claim_id = NEW.claim_id
                              AND attempt_status IN ('ORACLE_VERIFIED', 'INTERVAL_CERTIFIED'))
                  OR EXISTS (SELECT 1 FROM attempts WHERE claim_id = NEW.claim_id AND attempt_status = 'REFUTED'))
        BEGIN {_abort('VERIFIED_COMPUTATION requires a certified attempt and no REFUTED attempts')} END""",
    "trg_prevent_known_claim_with_refuted_attempts": f"""
        CREATE TRIGGER trg_prevent_known_claim_with_refuted_attempts BEFORE UPDATE OF claim_status ON claims FOR EACH ROW
        WHEN NEW.claim_status IN {KNOWN} AND EXISTS (SELECT 1 FROM attempts WHERE claim_id = NEW.claim_id AND attempt_status = 'REFUTED')
        BEGIN {_abort('cannot promote claim to KNOWN while REFUTED attempts exist')} END""",
    "trg_prevent_known_claim_without_citations": f"""
        CREATE TRIGGER trg_prevent_known_claim_without_citations BEFORE UPDATE OF claim_status ON claims FOR EACH ROW
        WHEN NEW.claim_status IN {KNOWN} AND NOT EXISTS (SELECT 1 FROM claim_citations WHERE claim_id = NEW.claim_id)
        BEGIN {_abort('KNOWN claims require at least one claim_citations row')} END""",
    "trg_prevent_claims_convention_update": f"""
        CREATE TRIGGER trg_prevent_claims_convention_update BEFORE UPDATE OF convention_id ON claims FOR EACH ROW
        WHEN EXISTS (SELECT 1 FROM attempts WHERE claim_id = OLD.claim_id) OR EXISTS (SELECT 1 FROM oracle_artifacts WHERE claim_id = OLD.claim_id)
        BEGIN {_abort('cannot mutate convention_id of a claim with attempts or artifacts')} END""",
    "trg_prevent_claims_statement_update": f"""
        CREATE TRIGGER trg_prevent_claims_statement_update BEFORE UPDATE OF canonical_statement, text_hash ON claims FOR EACH ROW
        WHEN EXISTS (SELECT 1 FROM attempts WHERE claim_id = OLD.claim_id) OR EXISTS (SELECT 1 FROM oracle_artifacts WHERE claim_id = OLD.claim_id)
        BEGIN {_abort('cannot mutate canonical_statement/text_hash of a claim with attempts or artifacts')} END""",
    "trg_attempts_verdict_linkage_insert": f"""
        CREATE TRIGGER trg_attempts_verdict_linkage_insert BEFORE INSERT ON attempts FOR EACH ROW
        WHEN NEW.attempt_status IN ('ORACLE_VERIFIED', 'INTERVAL_CERTIFIED') AND {ART_VERDICT} IS NOT 'PASS'
        BEGIN {_abort('ORACLE_VERIFIED/INTERVAL_CERTIFIED require artifact verdict PASS (engines must agree)')} END""",
    "trg_attempts_verdict_linkage_update": f"""
        CREATE TRIGGER trg_attempts_verdict_linkage_update
        BEFORE UPDATE OF attempt_status, oracle_artifact_hash, verification_scope, claim_id ON attempts FOR EACH ROW
        WHEN NEW.attempt_status IN ('ORACLE_VERIFIED', 'INTERVAL_CERTIFIED') AND {ART_VERDICT} IS NOT 'PASS'
        BEGIN {_abort('ORACLE_VERIFIED/INTERVAL_CERTIFIED require artifact verdict PASS (engines must agree)')} END""",
    "trg_attempts_refuted_requires_fail_insert": f"""
        CREATE TRIGGER trg_attempts_refuted_requires_fail_insert BEFORE INSERT ON attempts FOR EACH ROW
        WHEN NEW.attempt_status = 'REFUTED' AND {ART_VERDICT} IS NOT 'FAIL'
        BEGIN {_abort('REFUTED requires an artifact whose combined verdict is FAIL')} END""",
    "trg_attempts_refuted_requires_fail_update": f"""
        CREATE TRIGGER trg_attempts_refuted_requires_fail_update
        BEFORE UPDATE OF attempt_status, oracle_artifact_hash, verification_scope, claim_id ON attempts FOR EACH ROW
        WHEN NEW.attempt_status = 'REFUTED' AND {ART_VERDICT} IS NOT 'FAIL'
        BEGIN {_abort('REFUTED requires an artifact whose combined verdict is FAIL')} END""",
    "trg_attempts_formal_requires_verified_proof_insert": """
        CREATE TRIGGER trg_attempts_formal_requires_verified_proof_insert BEFORE INSERT ON attempts FOR EACH ROW
        WHEN NEW.attempt_status = 'FORMALLY_VERIFIED' AND (SELECT status FROM lean_proofs
             WHERE proof_hash = NEW.lean4_proof_hash AND claim_id = NEW.claim_id) IS NOT 'VERIFIED'
        BEGIN SELECT RAISE(ABORT, 'CATALOG_ERROR: FORMALLY_VERIFIED requires lean_proofs.status = VERIFIED'); END""",
    "trg_attempts_formal_requires_verified_proof_update": """
        CREATE TRIGGER trg_attempts_formal_requires_verified_proof_update
        BEFORE UPDATE OF attempt_status, lean4_proof_hash, claim_id ON attempts FOR EACH ROW
        WHEN NEW.attempt_status = 'FORMALLY_VERIFIED' AND (SELECT status FROM lean_proofs
             WHERE proof_hash = NEW.lean4_proof_hash AND claim_id = NEW.claim_id) IS NOT 'VERIFIED'
        BEGIN SELECT RAISE(ABORT, 'CATALOG_ERROR: FORMALLY_VERIFIED requires lean_proofs.status = VERIFIED'); END""",
    "trg_lean_proofs_status_downgrade_guard": """
        CREATE TRIGGER trg_lean_proofs_status_downgrade_guard BEFORE UPDATE OF status ON lean_proofs FOR EACH ROW
        WHEN OLD.status = 'VERIFIED' AND NEW.status != 'VERIFIED'
             AND EXISTS (SELECT 1 FROM attempts WHERE lean4_proof_hash = OLD.proof_hash AND claim_id = OLD.claim_id)
        BEGIN SELECT RAISE(ABORT, 'CATALOG_ERROR: cannot downgrade a lean proof referenced by attempts'); END""",
    "trg_claim_citations_prevent_orphan_delete": f"""
        CREATE TRIGGER trg_claim_citations_prevent_orphan_delete BEFORE DELETE ON claim_citations FOR EACH ROW
        WHEN (SELECT claim_status FROM claims WHERE claim_id = OLD.claim_id) IN {KNOWN}
             AND (SELECT COUNT(*) FROM claim_citations WHERE claim_id = OLD.claim_id) <= 1
        BEGIN {_abort('cannot delete the last citation of a KNOWN claim; demote the claim first')} END""",
    "trg_claim_citations_immutable_update": f"""
        CREATE TRIGGER trg_claim_citations_immutable_update BEFORE UPDATE ON claim_citations
        BEGIN {_abort('claim_citations rows are immutable; delete and re-insert')} END""",
    "trg_claims_prevent_delete": f"""
        CREATE TRIGGER trg_claims_prevent_delete BEFORE DELETE ON claims FOR EACH ROW
        WHEN EXISTS (SELECT 1 FROM attempts WHERE claim_id = OLD.claim_id)
          OR EXISTS (SELECT 1 FROM oracle_artifacts WHERE claim_id = OLD.claim_id)
          OR EXISTS (SELECT 1 FROM lean_proofs WHERE claim_id = OLD.claim_id)
        BEGIN {_abort('cannot delete claim with associated attempts, artifacts, or proofs')} END""",
    "trg_claims_no_replace": f"""
        CREATE TRIGGER trg_claims_no_replace BEFORE INSERT ON claims FOR EACH ROW
        WHEN EXISTS (SELECT 1 FROM claims WHERE claim_id = NEW.claim_id)
          AND (EXISTS (SELECT 1 FROM attempts WHERE claim_id = NEW.claim_id)
               OR EXISTS (SELECT 1 FROM oracle_artifacts WHERE claim_id = NEW.claim_id))
        BEGIN {_abort('claims with attempts or artifacts cannot be replaced via INSERT OR REPLACE')} END""",
    "trg_attempts_immutable_delete": f"""
        CREATE TRIGGER trg_attempts_immutable_delete BEFORE DELETE ON attempts FOR EACH ROW
        WHEN OLD.attempt_status IN ('ORACLE_VERIFIED', 'INTERVAL_CERTIFIED', 'FORMALLY_VERIFIED', 'REFUTED', 'LITERATURE_CONSISTENT')
        BEGIN {_abort('terminal/certified attempts are immutable; deletions prohibited')} END""",
    "trg_attempts_no_replace": f"""
        CREATE TRIGGER trg_attempts_no_replace BEFORE INSERT ON attempts FOR EACH ROW
        WHEN EXISTS (SELECT 1 FROM attempts WHERE attempt_id = NEW.attempt_id
                     AND attempt_status IN ('ORACLE_VERIFIED', 'INTERVAL_CERTIFIED', 'FORMALLY_VERIFIED', 'REFUTED', 'LITERATURE_CONSISTENT'))
        BEGIN {_abort('terminal/certified attempts cannot be replaced via INSERT OR REPLACE')} END""",
}


def drop_core_objects(conn: sqlite3.Connection) -> None:
    for name in TRIGGERS:
        conn.execute(f"DROP TRIGGER IF EXISTS {name};")
    for name in reversed(TABLE_ORDER):
        conn.execute(f"DROP TABLE IF EXISTS {name};")


def apply_core_schema(conn: sqlite3.Connection) -> None:
    """Create tables (IF NOT EXISTS) and (re)create all triggers. Safe on empty or v12 databases."""
    for name in TABLE_ORDER:
        conn.execute(TABLES[name])
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_canonical
            ON memory_entries(canonical_hash, layer)
            WHERE status='ACTIVE';
    """)
    for name, ddl in TRIGGERS.items():
        conn.execute(f"DROP TRIGGER IF EXISTS {name};")
        conn.execute(ddl)

