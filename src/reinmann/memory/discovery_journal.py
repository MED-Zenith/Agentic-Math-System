"""
src/reinmann/memory/discovery_journal.py â€” Discovery Journal for Persistent Failure Learning
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
import os
from pathlib import Path
from typing import Any, Generator, Literal, Optional
from pydantic import BaseModel, Field

DEFAULT_DB_PATH = Path(os.environ.get("REINMANN_STATE_DB", str(Path(__file__).resolve().parents[3] / "data" / "knowledge_catalog.db")))
MIGRATION_PATH = Path(__file__).resolve().parents[3] / "migrations" / "003_discovery_journal.sql"

EntryType = Literal[
    "OBSTACLE",
    "FAILED_ROUTE",
    "REFACTORED_LEMMA",
    "DISPROVED_CLAIM",
    "DEFINITION_CHANGE",
]
SeverityLevel = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]


class JournalEntry(BaseModel):
    entry_id: str = Field(..., description="Unique journal entry ID, e.g. JOURN_01")
    episode_id: str = Field(..., description="Episode / session ID where event occurred")
    role: str = Field(..., description="Role that encountered the obstacle or failure")
    entry_type: EntryType = Field(..., description="Categorical entry type")
    summary: str = Field(..., description="Concise summary of the obstacle or failed route")
    details: dict[str, Any] = Field(default_factory=dict, description="Detailed diagnostic dictionary")
    related_claim_ids: list[str] = Field(default_factory=list, description="Associated claim IDs")
    related_concept_ids: list[str] = Field(default_factory=list, description="Associated concept IDs")
    severity: SeverityLevel = Field(default="MEDIUM", description="Epistemic severity")
    created_at: float = Field(default_factory=time.time, description="Unix timestamp of entry")


class DiscoveryJournal:
    """Persistent storage & retrieval for epistemic obstacles, failed routes, and negative discoveries."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self._init_db()

    @contextmanager
    def _connection(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        """Applies discovery journal migration to ensure tables, triggers, and indices exist."""
        if self.db_path.parent:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        if MIGRATION_PATH.exists():
            sql = MIGRATION_PATH.read_text(encoding="utf-8")
        else:
            sql = """
            CREATE TABLE IF NOT EXISTS discovery_journal (
                entry_id TEXT PRIMARY KEY,
                episode_id TEXT NOT NULL,
                role TEXT NOT NULL,
                entry_type TEXT NOT NULL CHECK (entry_type IN ('OBSTACLE', 'FAILED_ROUTE', 'REFACTORED_LEMMA', 'DISPROVED_CLAIM', 'DEFINITION_CHANGE')),
                summary TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}',
                related_claim_ids_json TEXT NOT NULL DEFAULT '[]',
                related_concept_ids_json TEXT NOT NULL DEFAULT '[]',
                severity TEXT NOT NULL CHECK (severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')),
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_discovery_journal_episode ON discovery_journal(episode_id);
            CREATE INDEX IF NOT EXISTS idx_discovery_journal_type ON discovery_journal(entry_type);
            CREATE INDEX IF NOT EXISTS idx_discovery_journal_created ON discovery_journal(created_at);
            """

        with self._lock, self._connection() as conn:
            conn.executescript(sql)

    def add_entry(self, entry: JournalEntry) -> str:
        """Stores a new journal entry in the database."""
        with self._lock, self._connection() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO discovery_journal (
                        entry_id, episode_id, role, entry_type, summary,
                        details_json, related_claim_ids_json, related_concept_ids_json,
                        severity, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        entry.entry_id,
                        entry.episode_id,
                        entry.role,
                        entry.entry_type,
                        entry.summary,
                        json.dumps(entry.details, ensure_ascii=False),
                        json.dumps(entry.related_claim_ids, ensure_ascii=False),
                        json.dumps(entry.related_concept_ids, ensure_ascii=False),
                        entry.severity,
                        entry.created_at,
                    ),
                )
        return entry.entry_id

    def _row_to_entry(self, row: sqlite3.Row) -> JournalEntry:
        return JournalEntry(
            entry_id=row["entry_id"],
            episode_id=row["episode_id"],
            role=row["role"],
            entry_type=row["entry_type"],
            summary=row["summary"],
            details=json.loads(row["details_json"]),
            related_claim_ids=json.loads(row["related_claim_ids_json"]),
            related_concept_ids=json.loads(row["related_concept_ids_json"]),
            severity=row["severity"],
            created_at=row["created_at"],
        )

    def get_entries_for_episode(self, episode_id: str) -> list[JournalEntry]:
        """Retrieves all journal entries for a given episode ID."""
        with self._lock, self._connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT * FROM discovery_journal WHERE episode_id = ? ORDER BY created_at ASC",
                (episode_id,),
            )
            rows = cur.fetchall()
            return [self._row_to_entry(r) for r in rows]

    def get_obstacles(self, severity: Optional[str] = None) -> list[JournalEntry]:
        """Retrieves obstacle entries, optionally filtered by severity."""
        with self._lock, self._connection() as conn:
            cur = conn.cursor()
            if severity:
                cur.execute(
                    "SELECT * FROM discovery_journal WHERE entry_type = 'OBSTACLE' AND severity = ? ORDER BY created_at DESC",
                    (severity,),
                )
            else:
                cur.execute(
                    "SELECT * FROM discovery_journal WHERE entry_type = 'OBSTACLE' ORDER BY created_at DESC"
                )
            rows = cur.fetchall()
            return [self._row_to_entry(r) for r in rows]

    def get_failed_routes(self) -> list[JournalEntry]:
        """Retrieves all failed route entries."""
        with self._lock, self._connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT * FROM discovery_journal WHERE entry_type = 'FAILED_ROUTE' ORDER BY created_at DESC"
            )
            rows = cur.fetchall()
            return [self._row_to_entry(r) for r in rows]

    def get_similar_past_failures(self, query: str, limit: int = 3) -> list[JournalEntry]:
        """Finds past obstacles and failed routes relevant to a mathematical query or claim."""
        query_words = set(re.findall(r"\w+", query.lower()))
        # Remove common short stopwords
        query_words = {w for w in query_words if len(w) > 2 and w not in {"the", "and", "for", "with", "that", "this"}}

        all_failures: list[JournalEntry] = []
        with self._lock, self._connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT * FROM discovery_journal
                WHERE entry_type IN ('OBSTACLE', 'FAILED_ROUTE', 'DISPROVED_CLAIM')
                ORDER BY created_at DESC LIMIT 50
                """
            )
            rows = cur.fetchall()
            all_failures = [self._row_to_entry(r) for r in rows]

        if not query_words:
            return all_failures[:limit]

        scored: list[tuple[float, JournalEntry]] = []
        for entry in all_failures:
            text = f"{entry.summary} {json.dumps(entry.details)} {' '.join(entry.related_claim_ids)}".lower()
            text_words = set(re.findall(r"\w+", text))
            overlap = query_words.intersection(text_words)
            if overlap:
                score = len(overlap) / (len(query_words) + len(text_words) - len(overlap))
                # Boost if claim ID directly matches
                if any(w in [c.lower() for c in entry.related_claim_ids] for w in query_words):
                    score += 0.5
                scored.append((score, entry))

        scored.sort(key=lambda x: x[0], reverse=True)
        if scored:
            return [entry for _, entry in scored[:limit]]
        return all_failures[:limit]

    def format_for_prompt(self, query: str = "", limit: int = 5) -> str:
        """Formats the most critical recent and similar obstacles/failed routes as prompt context."""
        entries = self.get_similar_past_failures(query=query, limit=limit) if query else []
        if not entries:
            with self._lock, self._connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT * FROM discovery_journal
                    WHERE entry_type IN ('OBSTACLE', 'FAILED_ROUTE', 'DISPROVED_CLAIM')
                    ORDER BY created_at DESC LIMIT ?
                    """,
                    (limit,),
                )
                rows = cur.fetchall()
                entries = [self._row_to_entry(r) for r in rows]

        if not entries:
            # GLM audit F7: sabit cift-mojibake (UTF-8 -> cp1252) tasiyordu;
            # test kapsamiyla eslessin diye temiz UTF-8 Turkce'ye cevrildi.
            return "### [KEŞİF GÜNLÜĞÜ / NEGATİF HAFIZA]: Kayıtlı aktif engel veya başarısız rota bulunmuyor."

        lines = [f"### [KEŞİF GÜNLÜĞÜ / NEGATİF HAFIZA] ( İlgili {len(entries)} epistemik ders):"]
        for i, entry in enumerate(entries, 1):
            sev_badge = f"[{entry.severity}]"
            type_badge = f"<{entry.entry_type}>"
            claims_str = f" (İlgili iddialar: {', '.join(entry.related_claim_ids)})" if entry.related_claim_ids else ""
            lines.append(f"{i}. {sev_badge} {type_badge} {entry.summary}{claims_str}")
        lines.append(
            "\n*UYARI: Yukarıdaki rotalar ve safsatalar daha önce kesin olarak çürütülmüştür veya tıkanmıştır. "
            "Aynı geçersiz adımları tekrarlamayın.*"
        )
        return "\n".join(lines)
