"""
src/reinmann/catalog/lemma_catalog.py — Central Lemma & Knowledge Catalog (SQLite + FTS5)

Enhanced per Claude Sonnet 5.5 Round 7 Audit (F2, F3, F7, F8 Remediation):
1. Normalized Relational Architecture:
   - claims table: canonical statement, text_hash, convention_id NOT NULL, claim_status, citation_ids_json
   - attempts table: claim_id FK, run_id, round_idx, attempt_status, verification_scope, oracle_artifact_hash, derivation_text
2. Foreign Keys Enabled: PRAGMA foreign_keys = ON.
3. Invariant Enforcement:
   - attempt_status = 'INCONCLUSIVE' <=> verification_scope = 'NONE'
   - attempt_status = 'LITERATURE_CONSISTENT' <=> verification_scope = 'LITERATURE_MATCH'
   - attempt_status = 'ORACLE_VERIFIED' requires verification_scope IN ('EXACT_ARITHMETIC', 'SYMBOLIC_IDENTITY', 'INTERVAL_CERTIFIED')
4. Telemetry Isolation: format rejections stored in `telemetry_rejections` with zero re-insertion path.
5. Quarantine Isolation: prompt/reasoning leaks stored in `quarantine_lemmas`.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Generator, Iterable, Optional

from reinmann.catalog.schema_v12 import apply_core_schema

logger = logging.getLogger("reinmann.catalog")

# GLM audit O11/F7: testler ÜRETİM kataloğuna yazmasın — REINMANN_STATE_DB
# ortam değişkeni varsa katalog da onu kullanır (testler DB kopyasıyla çalışır).
DEFAULT_DB_PATH = Path(os.environ.get("REINMANN_STATE_DB",
                                      str(Path(__file__).resolve().parents[3] / "data" / "knowledge_catalog.db")))


class ClaimIdentityConflict(Exception):
    """Raised when claim_registry_id already exists but refers to a different
    canonical statement, text_hash, or convention_id. A claim_id must identify
    exactly one proposition; conflicting content must be registered under a
    new claim_id (e.g. a ':R2' revision) rather than silently merged."""

    def __init__(self, claim_id: str, old_statement: str, new_statement: str):
        self.claim_id = claim_id
        self.old_statement = old_statement
        self.new_statement = new_statement
        super().__init__(
            f"claim_id {claim_id!r} already refers to a different statement. "
            f"existing={old_statement!r} incoming={new_statement!r}. "
            "Register the new statement under a distinct claim_id instead of reusing this one."
        )


@dataclass
class LemmaRecord:
    id: str
    statement: str
    kind: str = "LEMMA"
    status: str = "UNVERIFIED"
    claim_status: str = "OPEN"
    attempt_status: str = "UNVERIFIED_SURVIVED_REVIEW"
    run_id: str = "default"
    assumptions: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    refutation_reason: str | None = None
    proof_id: str | None = None
    created_by: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)
    claim_registry_id: str | None = None
    convention_id: str | None = None
    is_control: int = 0
    full_text_hash: str = ""
    oracle_artifact_hash: str | None = None
    verification_scope: str = "NONE"
    refutation_kind: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class LemmaCatalog:
    """High-performance SQLite Lemma Catalog with normalized claims and attempts architecture."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_db()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA recursive_triggers = ON;")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA recursive_triggers = ON;")

            # CORE TABLES + TRIGGERS: single source of truth (schema v12)
            apply_core_schema(conn)

            # Ensure default canonical citation exists for auto-registered conventions
            conn.execute("""
                INSERT OR IGNORE INTO citations (citation_id, authors, title, venue, year)
                VALUES ('CANONICAL', 'System', 'Canonical Math Corpus', 'Reinmann', 2026);
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS lemmas (
                    id TEXT PRIMARY KEY,
                    statement TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    status TEXT NOT NULL,
                    claim_status TEXT NOT NULL CHECK(claim_status IN ('KNOWN_THEOREM', 'KNOWN_CONDITIONAL', 'VERIFIED_COMPUTATION', 'OPEN', 'FALSE_KNOWN')),
                    attempt_status TEXT NOT NULL CHECK(attempt_status IN ('ORACLE_VERIFIED', 'INTERVAL_CERTIFIED', 'FORMALLY_VERIFIED', 'REFUTED', 'REVIEW_REJECTED', 'INCONCLUSIVE', 'LITERATURE_CONSISTENT', 'UNVERIFIED_SURVIVED_REVIEW')),
                    run_id TEXT NOT NULL DEFAULT 'default',
                    assumptions_json TEXT NOT NULL DEFAULT '[]',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    refutation_reason TEXT,
                    proof_id TEXT,
                    created_by TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    claim_registry_id TEXT,
                    convention_id TEXT,
                    is_control INTEGER NOT NULL DEFAULT 0,
                    full_text_hash TEXT NOT NULL,
                    oracle_artifact_hash TEXT,
                    verification_scope TEXT NOT NULL CHECK(verification_scope IN ('EXACT_ARITHMETIC', 'SYMBOLIC_IDENTITY', 'INTERVAL_CERTIFIED', 'LEAN_KERNEL', 'ANALYTIC_QUADRATURE', 'FLOAT_HEURISTIC', 'LITERATURE_MATCH', 'NONE')),
                    refutation_kind TEXT,
                    CHECK(NOT (claim_status = 'KNOWN_THEOREM' AND attempt_status = 'REFUTED')),
                    CHECK(NOT (attempt_status = 'ORACLE_VERIFIED' AND verification_scope NOT IN ('EXACT_ARITHMETIC', 'SYMBOLIC_IDENTITY', 'INTERVAL_CERTIFIED')))
                );
            """)

            # 7. FTS5 FULL TEXT SEARCH
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS lemmas_fts USING fts5(
                    id UNINDEXED,
                    statement,
                    refutation_reason,
                    tags,
                    tokenize = 'porter unicode61'
                );
            """)

            # 8. Auxiliary isolation tables (quarantine & telemetry)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS quarantine_lemmas (
                    id TEXT PRIMARY KEY,
                    original_table TEXT NOT NULL,
                    statement TEXT NOT NULL,
                    quarantine_reason TEXT NOT NULL,
                    matching_rule TEXT NOT NULL,
                    run_id TEXT,
                    metadata_json TEXT,
                    quarantined_at REAL NOT NULL
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS telemetry_rejections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    round_idx INTEGER NOT NULL,
                    topic_id TEXT NOT NULL,
                    rejection_reason TEXT NOT NULL,
                    raw_output TEXT NOT NULL,
                    timestamp REAL NOT NULL
                );
            """)
            conn.commit()

    def record_telemetry_rejection(
        self,
        run_id: str,
        round_idx: int,
        topic_id: str,
        rejection_reason: str,
        raw_output: str,
    ) -> None:
        """Persists format rejections strictly in the telemetry table."""
        with self._lock, self._connect() as conn:
            conn.execute("""
                INSERT INTO telemetry_rejections (run_id, round_idx, topic_id, rejection_reason, raw_output, timestamp)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (run_id, round_idx, topic_id, rejection_reason, raw_output, time.time()))
            conn.commit()

    def quarantine(
        self,
        record_id: str,
        statement: str,
        quarantine_reason: str,
        matching_rule: str,
        run_id: str = "default",
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Quarantines leaked or corrupted outputs away from knowledge catalog."""
        with self._lock, self._connect() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO quarantine_lemmas (
                    id, original_table, statement, quarantine_reason, matching_rule, run_id, metadata_json, quarantined_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                record_id, "lemmas", statement, quarantine_reason, matching_rule,
                run_id, json.dumps(metadata or {}, ensure_ascii=False), time.time()
            ))
            conn.commit()

    def record_oracle_artifact(
        self,
        artifact_hash: str,
        claim_id: str,
        verification_scope: str,
        engine_1_name: str,
        engine_1_family: str,
        engine_1_role: str,
        engine_1_verdict: str,
        engine_2_name: str,
        engine_2_family: str,
        engine_2_role: str,
        engine_2_verdict: str,
        input_payload: dict[str, Any],
        output_payload: dict[str, Any],
        convention_id: str | None = None,
    ) -> str:
        """Append-only oracle_artifacts defterine bir kanit kaydi yazar.

        NEDEN GEREKLI (HARD_DBN 20261015_122527)
            attempts tablosundaki tetikleyiciler sertifikalı bir denemeyi
            BİR ARTIFAKTA BAĞLAR:
              trg_attempts_verdict_linkage_insert/update:
                ORACLE_VERIFIED/INTERVAL_CERTIFIED -> artifact_verdict = 'PASS'
              trg_attempts_refuted_requires_fail_insert/update:
                REFUTED -> artifact_verdict = 'FAIL'
            Ustelik uretilmis `artifact_verdict` kolonu iki motorun
            ANLASMASIYORSA 'INCONCLUSIVE' yazar. Yani motorlar hem farkli
            AD hem farkli AILE olmak zorunda (CHECK) VE ayni verdict'i
            vermek zorunda. Bu kayit OYLE YAZILMADAN ORACLE_VERIFIED bir
            deneme kaydi IntegrityError ile reddedilir — daha once olan
            tam da budur ("engines must agree").

        DONUS
            artifact_verdict kolonunun degeri ("PASS" | "FAIL" | "INCONCLUSIVE").

        NOTLAR
            - Tekrar (artifact_hash, claim_id, verification_scope) varsa
              append-only kurali gereği SILINMEZ; mevcut verdict dondurulur.
            - convention_id verilmezse claim'in kendi convention_id'si
              kullanilir (trg_oracle_artifacts_convention_match_insert).
        """
        if engine_1_name == engine_2_name:
            raise ValueError("oracle_artifacts: engine adlari farkli olmak zorunda")
        if engine_1_family == engine_2_family:
            raise ValueError("oracle_artifacts: engine aileleri farkli olmak zorunda")
        if not artifact_hash:
            raise ValueError("oracle_artifacts: artifact_hash bos olamaz")

        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT convention_id FROM claims WHERE claim_id = ?;", (claim_id,)
            ).fetchone()
            if row is None:
                raise ValueError(f"oracle_artifacts: claim yok ({claim_id}); "
                                 "once claim'i kaydet")
            conv = convention_id or row["convention_id"]

            existing = conn.execute(
                "SELECT artifact_verdict FROM oracle_artifacts "
                "WHERE artifact_hash = ? AND claim_id = ? AND verification_scope = ?;",
                (artifact_hash, claim_id, verification_scope),
            ).fetchone()
            if existing is not None:
                return existing["artifact_verdict"]

            conn.execute(
                """
                INSERT INTO oracle_artifacts (
                    artifact_hash, claim_id, convention_id, verification_scope,
                    engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                    engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                    input_payload, output_payload, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (artifact_hash, claim_id, conv, verification_scope,
                 engine_1_name, engine_1_family, engine_1_role, engine_1_verdict,
                 engine_2_name, engine_2_family, engine_2_role, engine_2_verdict,
                 json.dumps(input_payload, ensure_ascii=False),
                 json.dumps(output_payload, ensure_ascii=False),
                 time.time()),
            )
            conn.commit()
            verdict = conn.execute(
                "SELECT artifact_verdict FROM oracle_artifacts "
                "WHERE artifact_hash = ? AND claim_id = ? AND verification_scope = ?;",
                (artifact_hash, claim_id, verification_scope),
            ).fetchone()
            return verdict["artifact_verdict"] if verdict else "INCONCLUSIVE"

    def register(
        self,
        lemma_id: str,
        statement: str,
        kind: str = "LEMMA",
        status: str = "UNVERIFIED",
        claim_status: str | None = None,
        attempt_status: str | None = None,
        run_id: str = "default",
        assumptions: list[str] | None = None,
        tags: list[str] | None = None,
        refutation_reason: str | None = None,
        proof_id: str | None = None,
        created_by: str = "",
        metadata: dict[str, Any] | None = None,
        claim_registry_id: str | None = None,
        convention_id: str | None = None,
        is_control: int = 0,
        oracle_artifact_hash: str | None = None,
        verification_scope: str = "NONE",
        refutation_kind: str | None = None,
        citation_ids: list[str] | None = None,
        derivation_text: str | None = None,
        lean4_proof_hash: str | None = None,
    ) -> LemmaRecord | None:
        """Registers both into normalized relational tables (claims & attempts) and compatibility store."""
        if status == "FORMAT_REJECTED" or attempt_status == "FORMAT_REJECTED":
            logger.debug("Skipping FORMAT_REJECTED record %s from persistent catalog.", lemma_id)
            return None

        now = time.time()
        assumptions = assumptions or []
        tags = tags or []
        meta = metadata if isinstance(metadata, dict) else {}

        # Default claim_status mapping (Strict 4-value enum)
        if claim_status is None:
            if status in ("KNOWN_THEOREM", "KNOWN_CONDITIONAL", "FALSE_KNOWN"):
                claim_status = status
            else:
                claim_status = "OPEN"

        # Default attempt_status & verification_scope mapping
        if attempt_status is None:
            if status == "ORACLE_VERIFIED":
                attempt_status = "ORACLE_VERIFIED"
                if verification_scope == "NONE":
                    verification_scope = "SYMBOLIC_IDENTITY"
            elif status in ("KNOWN_THEOREM", "KNOWN_CONDITIONAL"):
                attempt_status = "LITERATURE_CONSISTENT"
                verification_scope = "LITERATURE_MATCH"
            elif status == "REFUTED":
                attempt_status = "REFUTED"
            elif status == "INCONCLUSIVE":
                attempt_status = "INCONCLUSIVE"
            else:
                attempt_status = "UNVERIFIED_SURVIVED_REVIEW"

        # Enforce F8 Constraint: LITERATURE_MATCH <=> LITERATURE_CONSISTENT
        if attempt_status == "INCONCLUSIVE" and verification_scope == "LITERATURE_MATCH":
            verification_scope = "NONE"
        if attempt_status == "LITERATURE_CONSISTENT" and verification_scope != "LITERATURE_MATCH":
            verification_scope = "LITERATURE_MATCH"

        # Guard: ORACLE_VERIFIED allowed ONLY for certified scopes
        if attempt_status == "ORACLE_VERIFIED" and verification_scope not in ('EXACT_ARITHMETIC', 'SYMBOLIC_IDENTITY', 'INTERVAL_CERTIFIED'):
            attempt_status = "LITERATURE_CONSISTENT"
            verification_scope = "LITERATURE_MATCH"

        # Guard: KNOWN_THEOREM cannot be REFUTED
        if claim_status == "KNOWN_THEOREM" and attempt_status == "REFUTED":
            attempt_status = "INCONCLUSIVE"
            verification_scope = "NONE"

        clean_stmt = statement.strip()
        full_text_hash = hashlib.sha256(clean_stmt.encode("utf-8")).hexdigest()
        convention = convention_id or "STANDARD"
        claim_id = claim_registry_id or f"CLAIM_{lemma_id}"

        # GLM audit K5: VERIFIED_COMPUTATION claim'i DOĞRUDAN insert edilemez
        # (trg_prevent_verified_computation_claim_insert). Sözleşme: OPEN olarak
        # girilir; sertifikalı deneme (ORACLE_VERIFIED / INTERVAL_CERTIFIED) kaydedildikten
        # SONRA trigger'ın kendi denetiminden geçerek terfi ettirilir.
        wants_verified_computation = claim_status == "VERIFIED_COMPUTATION"

        # Guard: REFUTED requires an actual counterexample artifact
        if attempt_status == "REFUTED" and (not oracle_artifact_hash or len(oracle_artifact_hash) == 0):
            attempt_status = "REVIEW_REJECTED"
            refutation_kind = refutation_kind or "DEDUCTIVE_GAP"

        # Guard: Inconclusive / review rejected must have scope NONE and no oracle artifact
        if attempt_status in ("INCONCLUSIVE", "REVIEW_REJECTED", "UNVERIFIED_SURVIVED_REVIEW") or verification_scope == "NONE":
            verification_scope = "NONE"
            oracle_artifact_hash = None

        # Parse round_idx if available
        round_idx = 1
        if "_R" in lemma_id:
            try:
                m_round = re.match(r"(\d+)", lemma_id.split("_R")[-1])
                round_idx = int(m_round.group(1)) if m_round else 1
            except Exception:
                round_idx = 1

        citations_json = json.dumps(citation_ids or [], ensure_ascii=False)

        with self._lock, self._connect() as conn:
            # Ensure convention exists in conventions table
            conn.execute("""
                INSERT OR IGNORE INTO conventions (convention_id, canonical_pde, description, source_citation_id)
                VALUES (?, 'N/A', 'Auto-registered convention', 'CANONICAL');
            """, (convention,))

            # 1. Canonical Claims lookup by text_hash, then by claim_id
            existing_claim = conn.execute("SELECT claim_id FROM claims WHERE text_hash = ?;", (full_text_hash,)).fetchone()
            if existing_claim:
                target_claim_id = existing_claim["claim_id"]
            else:
                existing_by_id = conn.execute(
                    "SELECT claim_id, canonical_statement, text_hash, convention_id FROM claims WHERE claim_id = ?;",
                    (claim_id,),
                ).fetchone()
                if existing_by_id:
                    # claim_id already exists but text_hash lookup above missed, meaning
                    # this statement's hash differs from the stored one. Reusing the row
                    # unconditionally would silently bind this attempt to a different
                    # proposition than the one it was actually run against. A claim_id
                    # must identify exactly one statement+convention; conflicts must be
                    # raised, not merged (GPT-6 Astra Round 18 audit finding).
                    same_identity = (
                        existing_by_id["text_hash"] == full_text_hash
                        and existing_by_id["canonical_statement"] == clean_stmt
                        and existing_by_id["convention_id"] == convention
                    )
                    if not same_identity:
                        raise ClaimIdentityConflict(
                            claim_id, existing_by_id["canonical_statement"], clean_stmt
                        )
                    # INSERT OR IGNORE cannot be used here: BEFORE INSERT triggers fire
                    # before conflict resolution, so trg_claims_no_replace aborts the
                    # statement when the claim id already exists with attempts/artifacts
                    # (found live by the R16 soak run).
                    target_claim_id = existing_by_id["claim_id"]
                else:
                    target_claim_id = claim_id
                    wants_known = claim_status in ("KNOWN_THEOREM", "KNOWN_CONDITIONAL")
                    insert_claim_status = "OPEN" if (wants_known or wants_verified_computation) else claim_status
                    conn.execute("""
                        INSERT OR IGNORE INTO claims (
                            claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?);
                    """, (target_claim_id, clean_stmt, full_text_hash, convention, insert_claim_status, now, now))
                    if citation_ids:
                        for cit_id in citation_ids:
                            conn.execute("INSERT OR IGNORE INTO claim_citations (claim_id, citation_id) VALUES (?, ?);", (target_claim_id, cit_id))
                    if wants_known:
                        if citation_ids:
                            conn.execute("UPDATE claims SET claim_status = ?, updated_at = ? WHERE claim_id = ?;", (claim_status, now, target_claim_id))
                        else:
                            logger.warning("Claim %s requested %s without citations; stored as OPEN.", target_claim_id, claim_status)

            # 2. Record attempt in attempts table
            if refutation_kind == "DEDUCTIVE_GAP":
                ddl_row = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='attempts';"
                ).fetchone()
                ddl_sql = str(ddl_row[0]) if ddl_row and ddl_row[0] else ""
                if "DEDUCTIVE_GAP" not in ddl_sql:
                    refutation_kind = "ANALYTIC_OBSTRUCTION"
            attempt_id = f"ATTEMPT_{lemma_id}"
            actual_derivation = (derivation_text if derivation_text is not None else clean_stmt).strip()
            conn.execute("""
                INSERT INTO attempts (
                    attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope,
                    oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(attempt_id) DO UPDATE SET
                    claim_id = excluded.claim_id,
                    run_id = excluded.run_id,
                    round_idx = excluded.round_idx,
                    attempt_status = excluded.attempt_status,
                    verification_scope = excluded.verification_scope,
                    oracle_artifact_hash = excluded.oracle_artifact_hash,
                    lean4_proof_hash = excluded.lean4_proof_hash,
                    refutation_reason = excluded.refutation_reason,
                    refutation_kind = excluded.refutation_kind,
                    derivation_text = excluded.derivation_text,
                    timestamp = excluded.timestamp;
            """, (
                attempt_id, target_claim_id, run_id, round_idx, attempt_status, verification_scope,
                oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, actual_derivation, now
            ))

            # GLM audit K5: VERIFIED_COMPUTATION terfisi — meşru yol. Yalnızca bu
            # deneme sertifikalıysa denenir; koşullar tutmazsa trigger reddeder ve
            # claim OPEN kalır (fail-soft, trigger yetkilidir — bypass YOK).
            if wants_verified_computation and attempt_status in ("ORACLE_VERIFIED", "INTERVAL_CERTIFIED"):
                try:
                    conn.execute(
                        "UPDATE claims SET claim_status = 'VERIFIED_COMPUTATION', updated_at = ? WHERE claim_id = ?;",
                        (now, target_claim_id),
                    )
                except sqlite3.IntegrityError as exc:
                    logger.warning(
                        "VERIFIED_COMPUTATION terfisi trigger tarafından reddedildi (claim %s OPEN kalıyor): %s",
                        target_claim_id, exc,
                    )

            # 3. Maintain compatibility lemmas table
            conn.execute("""
                INSERT INTO lemmas (
                    id, statement, kind, status, claim_status, attempt_status, run_id,
                    assumptions_json, tags_json, refutation_reason, proof_id, created_by,
                    created_at, updated_at, metadata_json, claim_registry_id, convention_id,
                    is_control, full_text_hash, oracle_artifact_hash, verification_scope, refutation_kind
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    statement = excluded.statement,
                    kind = excluded.kind,
                    status = excluded.status,
                    claim_status = excluded.claim_status,
                    attempt_status = excluded.attempt_status,
                    run_id = excluded.run_id,
                    assumptions_json = excluded.assumptions_json,
                    tags_json = excluded.tags_json,
                    refutation_reason = excluded.refutation_reason,
                    proof_id = COALESCE(excluded.proof_id, lemmas.proof_id),
                    updated_at = excluded.updated_at,
                    metadata_json = excluded.metadata_json,
                    claim_registry_id = excluded.claim_registry_id,
                    convention_id = excluded.convention_id,
                    is_control = excluded.is_control,
                    full_text_hash = excluded.full_text_hash,
                    oracle_artifact_hash = excluded.oracle_artifact_hash,
                    verification_scope = excluded.verification_scope,
                    refutation_kind = excluded.refutation_kind;
            """, (
                lemma_id, clean_stmt, kind, status, claim_status, attempt_status, run_id,
                json.dumps(assumptions, ensure_ascii=False), json.dumps(tags, ensure_ascii=False),
                refutation_reason, proof_id, created_by, now, now, json.dumps(meta, ensure_ascii=False),
                claim_id, convention, is_control, full_text_hash, oracle_artifact_hash,
                verification_scope, refutation_kind
            ))

            conn.execute("DELETE FROM lemmas_fts WHERE id = ?;", (lemma_id,))
            conn.execute("""
                INSERT INTO lemmas_fts (id, statement, refutation_reason, tags)
                VALUES (?, ?, ?, ?);
            """, (lemma_id, clean_stmt, refutation_reason or "", " ".join(tags)))
            conn.commit()

        return LemmaRecord(
            id=lemma_id,
            statement=clean_stmt,
            kind=kind,
            status=status,
            claim_status=claim_status,
            attempt_status=attempt_status,
            run_id=run_id,
            assumptions=assumptions,
            tags=tags,
            refutation_reason=refutation_reason,
            proof_id=proof_id,
            created_by=created_by,
            created_at=now,
            updated_at=now,
            metadata=meta,
            claim_registry_id=claim_id,
            convention_id=convention,
            is_control=is_control,
            full_text_hash=full_text_hash,
            oracle_artifact_hash=oracle_artifact_hash,
            verification_scope=verification_scope,
            refutation_kind=refutation_kind,
        )

    def count(self) -> int:
        with self._lock, self._connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]

    def stats(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            c_rows = conn.execute("SELECT claim_status, COUNT(*) as c FROM claims GROUP BY claim_status").fetchall()
            a_rows = conn.execute("SELECT attempt_status, COUNT(*) as c FROM attempts GROUP BY attempt_status").fetchall()
            v_rows = conn.execute("SELECT verification_scope, COUNT(*) as c FROM attempts GROUP BY verification_scope").fetchall()
            q_cnt = conn.execute("SELECT COUNT(*) FROM quarantine_lemmas").fetchone()[0]
            t_cnt = conn.execute("SELECT COUNT(*) FROM telemetry_rejections").fetchone()[0]
            claims_cnt = conn.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
            attempts_cnt = conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
            return {
                "claims_total": claims_cnt,
                "attempts_total": attempts_cnt,
                "claims_by_status": {r["claim_status"]: r["c"] for r in c_rows},
                "attempts_by_status": {r["attempt_status"]: r["c"] for r in a_rows},
                "attempts_by_scope": {r["verification_scope"]: r["c"] for r in v_rows},
                "quarantine_count": q_cnt,
                "telemetry_rejection_count": t_cnt,
            }

    def _row_to_record(self, row: sqlite3.Row) -> LemmaRecord:
        try:
            assumptions = json.loads(row["assumptions_json"] or "[]")
        except Exception:
            assumptions = []
        try:
            tags = json.loads(row["tags_json"] or "[]")
        except Exception:
            tags = []
        try:
            metadata = json.loads(row["metadata_json"] or "{}")
        except Exception:
            metadata = {}
        return LemmaRecord(
            id=row["id"],
            statement=row["statement"],
            kind=row["kind"],
            status=row["status"],
            claim_status=row["claim_status"],
            attempt_status=row["attempt_status"],
            run_id=row["run_id"],
            assumptions=assumptions,
            tags=tags,
            refutation_reason=row["refutation_reason"],
            proof_id=row["proof_id"],
            created_by=row["created_by"] or "",
            created_at=float(row["created_at"]),
            updated_at=float(row["updated_at"]),
            metadata=metadata,
            claim_registry_id=row["claim_registry_id"],
            convention_id=row["convention_id"],
            is_control=int(row["is_control"]),
            full_text_hash=row["full_text_hash"],
            oracle_artifact_hash=row["oracle_artifact_hash"],
            verification_scope=row["verification_scope"],
            refutation_kind=row["refutation_kind"],
        )

    def get(self, lemma_id: str) -> LemmaRecord | None:
        """Retrieves a single lemma record by ID, or None if not found."""
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM lemmas WHERE id = ?;", (lemma_id,)).fetchone()
            return self._row_to_record(row) if row is not None else None

    def search(self, query: str, limit: int = 10) -> list[LemmaRecord]:
        """Full-text FTS5 search over lemmas (statement, refutation_reason, tags) with OR/LIKE fallback."""
        clean_q = query.strip()
        if not clean_q:
            return []
        words = [
            "".join(ch for ch in w if ch.isalnum() or ch in ("_", "-"))
            for w in clean_q.split()
        ]
        words = [w for w in words if len(w) > 1]
        if not words:
            return []

        sql_fts = """
            SELECT l.*, bm25(lemmas_fts) AS rank
            FROM lemmas_fts f
            JOIN lemmas l ON f.id = l.id
            WHERE lemmas_fts MATCH ?
            ORDER BY rank LIMIT ?
        """
        rows: list[sqlite3.Row] = []
        with self._lock, self._connect() as conn:
            for joiner in (" AND ", " OR "):
                fts_query = joiner.join(f'"{w}"' for w in words)
                try:
                    rows = conn.execute(sql_fts, (fts_query, limit)).fetchall()
                except sqlite3.OperationalError:
                    rows = []
                if rows:
                    break
            if not rows:
                like_pat = f"%{clean_q.replace('%', '\\%').replace('_', '\\_')}%"
                rows = conn.execute(
                    "SELECT * FROM lemmas WHERE statement LIKE ? ESCAPE '\\' "
                    "OR COALESCE(refutation_reason, '') LIKE ? ESCAPE '\\' LIMIT ?;",
                    (like_pat, like_pat, limit),
                ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def update_status(
        self,
        lemma_id: str,
        status: str,
        refutation_reason: str | None = None,
    ) -> bool:
        """Updates compatibility status (and refutation_reason) cleanly without violating schema triggers."""
        now = time.time()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM lemmas WHERE id = ?;", (lemma_id,)).fetchone()
            if row is None:
                return False

            attempt_status = row["attempt_status"]
            refutation_kind = row["refutation_kind"]
            verif_scope = row["verification_scope"]
            has_artifact = bool(row["oracle_artifact_hash"])

            if status == "REFUTED":
                if not has_artifact:
                    attempt_status = "REVIEW_REJECTED"
                    verif_scope = "NONE"
                    refutation_kind = refutation_kind or "DEDUCTIVE_GAP"
                else:
                    attempt_status = "REFUTED"
            elif status == "UNVERIFIED":
                attempt_status = "UNVERIFIED_SURVIVED_REVIEW"
                verif_scope = "NONE"

            conn.execute(
                """
                UPDATE lemmas
                SET status = ?,
                    attempt_status = ?,
                    verification_scope = ?,
                    refutation_kind = ?,
                    refutation_reason = COALESCE(?, refutation_reason),
                    updated_at = ?
                WHERE id = ?;
                """,
                (status, attempt_status, verif_scope, refutation_kind, refutation_reason, now, lemma_id),
            )

            attempt_id = f"ATTEMPT_{lemma_id}"
            att_row = conn.execute(
                "SELECT attempt_status FROM attempts WHERE attempt_id = ?;", (attempt_id,)
            ).fetchone()
            if att_row is not None and att_row["attempt_status"] not in (
                "ORACLE_VERIFIED",
                "INTERVAL_CERTIFIED",
                "FORMALLY_VERIFIED",
                "REFUTED",
                "LITERATURE_CONSISTENT",
            ):
                conn.execute(
                    """
                    UPDATE attempts
                    SET attempt_status = ?,
                        verification_scope = ?,
                        refutation_kind = ?,
                        refutation_reason = COALESCE(?, refutation_reason),
                        timestamp = ?
                    WHERE attempt_id = ?;
                    """,
                    (attempt_status, verif_scope, refutation_kind, refutation_reason, now, attempt_id),
                )

            try:
                tags = json.loads(row["tags_json"] or "[]")
            except Exception:
                tags = []
            new_reason = refutation_reason if refutation_reason is not None else (row["refutation_reason"] or "")
            conn.execute("DELETE FROM lemmas_fts WHERE id = ?;", (lemma_id,))
            conn.execute(
                "INSERT INTO lemmas_fts (id, statement, refutation_reason, tags) VALUES (?, ?, ?, ?);",
                (lemma_id, row["statement"], new_reason, " ".join(tags)),
            )
            conn.commit()
            return True

    def connect_to_event_bus(self, bus: Any) -> None:
        """Subscribes live synchronization handlers on an EventBus instance."""
        from ..bus.events import EventType

        def _on_claim_posted(event: Any) -> None:
            p = dict(getattr(event, "payload", None) or {})
            cid = str(
                p.get("target_claim_id")
                or p.get("claim_id")
                or p.get("target_id")
                or ""
            ).strip()
            stmt = str(
                p.get("target_statement")
                or p.get("statement")
                or p.get("claim")
                or ""
            ).strip()
            if not cid or not stmt:
                return
            tags = [str(p["technique"])] if p.get("technique") else []
            self.register(
                lemma_id=cid,
                statement=stmt,
                status="UNVERIFIED",
                tags=tags,
                created_by=str(getattr(event, "emitter", "") or ""),
            )

        def _on_attack_or_refutation(event: Any) -> None:
            p = dict(getattr(event, "payload", None) or {})
            etype = getattr(event, "event_type", "")
            eval_str = etype.value if hasattr(etype, "value") else str(etype)
            verdict = str(p.get("verdict") or p.get("status") or "").upper()
            if eval_str == "STEP_ATTACKED" and verdict != "GAP_FOUND":
                return
            cid = str(
                p.get("claim_id")
                or p.get("target_claim_id")
                or p.get("target_id")
                or ""
            ).strip()
            if not cid:
                return
            reason = str(
                p.get("counterexample")
                or p.get("refutation_reason")
                or p.get("flaw")
                or p.get("reason")
                or "Gap reported by adversary"
            )
            self.update_status(lemma_id=cid, status="REFUTED", refutation_reason=reason)

        def _on_verified(event: Any) -> None:
            p = dict(getattr(event, "payload", None) or {})
            cid = str(
                p.get("target_id")
                or p.get("claim_id")
                or p.get("target_claim_id")
                or ""
            ).strip()
            if not cid:
                return
            if self.get(cid) is not None:
                self.update_status(lemma_id=cid, status="VERIFIED")
            elif p.get("statement"):
                self.register(
                    lemma_id=cid,
                    statement=str(p["statement"]),
                    status="VERIFIED",
                    created_by=str(getattr(event, "emitter", "") or ""),
                )

        bus.subscribe(EventType.CLAIM_POSTED, _on_claim_posted)
        bus.subscribe(EventType.STEP_ATTACKED, _on_attack_or_refutation)
        bus.subscribe(EventType.GAP_FOUND, _on_attack_or_refutation)
        bus.subscribe("REFUTED", _on_attack_or_refutation)
        bus.subscribe("VERIFIED", _on_verified)
        bus.subscribe(EventType.KERNEL_CHECK_PASSED, _on_verified)

    def format_query_for_llm(self, query: str, limit: int = 4) -> str:
        clean_q = query.strip()
        if not clean_q:
            return "No previous matches."
        words = [
            "".join(ch for ch in w if ch.isalnum() or ch in ("_", "-"))
            for w in clean_q.replace('"', '').replace("'", '').split()
        ]
        words = [w for w in words if len(w) > 1]
        if not words:
            return "No previous matches."

        sql = """
            SELECT l.*, bm25(lemmas_fts) as rank
            FROM lemmas_fts f
            JOIN lemmas l ON f.id = l.id
            WHERE lemmas_fts MATCH ?
            ORDER BY rank LIMIT ?
        """
        rows: list[sqlite3.Row] = []
        fts_query = " AND ".join(f'"{w}"' for w in words)
        with self._lock, self._connect() as conn:
            try:
                rows = conn.execute(sql, (fts_query, limit)).fetchall()
            except sqlite3.OperationalError:
                rows = []

        if not rows:
            return (
                f"### [LEMMA_KATALOG_SORGUSU]: '{query}'\n"
                f"Sonuç: Veri tabanında eşleşen önceden kayıtlı bir lemma bulunamadı. "
            )

        lines = [f"### [LEMMA_KATALOG_SORGUSU]: '{query}' ({len(rows)} eşleşme bulundu)\n"]
        for i, r in enumerate(rows, 1):
            badge = f"[{r['claim_status']} | {r['attempt_status']} | conv={r['convention_id']}]"
            lines.append(f"{i}. **{badge} [{r['status']}] {r['id']}**")
            lines.append(f"   - **İfade:** {r['statement'][:180]}")
            if r['status'] == "REFUTED":
                lines.append(f"   - **Statü:** DİKKAT (ÇÜRÜTÜLDÜ): {r['refutation_reason'] or ''}.")
            elif r['claim_status'] == "KNOWN_THEOREM":
                lines.append(f"   - **Statü:** LİTERATÜR TEOREMİ (Doğrulanmış gerçek).")
            elif r['claim_status'] == "FALSE_KNOWN":
                lines.append(f"   - **Statü:** BİLİNEN YANLIŞ / KARŞIT ÖRNEK ({r['refutation_reason'] or ''}).")
            lines.append("")

        return "\n".join(lines).strip()

    def get_definition_hash(self, claim_id: str) -> Optional[str]:
        """Returns definition or text hash for a claim/concept from claims or lemmas table."""
        with self._lock, self._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT text_hash FROM claims WHERE claim_id = ?", (claim_id,))
            row = cur.fetchone()
            if row and row["text_hash"]:
                return row["text_hash"]
            cur.execute("SELECT full_text_hash FROM lemmas WHERE id = ?", (claim_id,))
            row2 = cur.fetchone()
            if row2 and row2["full_text_hash"]:
                return row2["full_text_hash"]
            return None


_CATALOG: LemmaCatalog | None = None

def get_catalog() -> LemmaCatalog:
    global _CATALOG
    if _CATALOG is None:
        _CATALOG = LemmaCatalog()
    return _CATALOG
