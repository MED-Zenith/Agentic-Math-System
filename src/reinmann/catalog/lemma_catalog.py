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
                round_idx = int(lemma_id.split("_R")[-1][:2])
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
                oracle_artifact_hash, None, refutation_reason, refutation_kind, actual_derivation, now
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

    def format_query_for_llm(self, query: str, limit: int = 4) -> str:
        clean_q = query.strip()
        if not clean_q:
            return "No previous matches."
        words = [w for w in clean_q.replace('"', '').replace("'", '').split() if len(w) > 1]
        if not words:
            return "No previous matches."
        and_terms = [f'"{w}"' for w in words]
        fts_query = " AND ".join(and_terms)

        with self._lock, self._connect() as conn:
            sql = """
                SELECT l.*, bm25(lemmas_fts) as rank
                FROM lemmas_fts f
                JOIN lemmas l ON f.id = l.id
                WHERE lemmas_fts MATCH ?
                ORDER BY rank LIMIT ?
            """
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
            lines.append(f"{i}. **{badge} {r['id']}**")
            lines.append(f"   - **İfade:** {r['statement'][:180]}")
            if r['claim_status'] == "KNOWN_THEOREM":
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
