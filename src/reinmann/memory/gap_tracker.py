"""
src/reinmann/memory/gap_tracker.py â€” Open Gap Tracking & Priority Queue (Task 13.2)

Records mathematical deductive gaps flagged by R:ADVERSARY (e.g. missing bridge lemmas,
flaw mechanisms) into a persistent priority queue. Automatically prioritizes gaps that
have been attempted fewer times to drive exploration and prevent infinite loops.
"""
from __future__ import annotations

import logging
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Any, Generator, Optional

logger = logging.getLogger("reinmann.memory.gap_tracker")
DEFAULT_DB_PATH = Path(os.environ.get("REINMANN_STATE_DB", str(Path(__file__).resolve().parents[3] / "data" / "knowledge_catalog.db")))
MIGRATION_PATH = Path(__file__).resolve().parents[3] / "migrations" / "005_open_gaps.sql"


@dataclass
class GapRecord:
    id: int
    problem_signature: str
    missing_lemma: str
    flaw_mechanism: Optional[str]
    attempt_count: int
    last_attempt_episode: Optional[str]
    first_detected_at: str
    status: str  # OPEN, RESOLVED, ABANDONED

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class GapTracker:
    """Persistent SQLite-backed open gaps priority queue."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path or DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_db()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        """Applies 005_open_gaps.sql migration schema."""
        with self._lock, self._connect() as conn:
            if MIGRATION_PATH.exists():
                sql = MIGRATION_PATH.read_text(encoding="utf-8")
                conn.executescript(sql)
            else:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS open_gaps (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        problem_signature TEXT NOT NULL,
                        missing_lemma TEXT NOT NULL,
                        flaw_mechanism TEXT,
                        attempt_count INTEGER DEFAULT 1,
                        last_attempt_episode TEXT,
                        first_detected_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        status TEXT DEFAULT 'OPEN',
                        UNIQUE(problem_signature, missing_lemma)
                    );
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_gaps_status ON open_gaps(status);")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_gaps_attempts ON open_gaps(attempt_count);")
            conn.commit()

    def record_gap(
        self,
        problem: str,
        missing_lemma: str,
        flaw_mechanism: str = "",
        episode_id: str = "",
    ) -> GapRecord:
        """Records a detected mathematical gap or increments its attempt counter."""
        prob_sig = " ".join(problem.strip().split())
        lemma_sig = " ".join(missing_lemma.strip().split())
        flaw = flaw_mechanism.strip() if flaw_mechanism else None

        with self._lock, self._connect() as conn:
            # Check if exists
            row = conn.execute(
                "SELECT * FROM open_gaps WHERE problem_signature = ? AND missing_lemma = ?;",
                (prob_sig, lemma_sig),
            ).fetchone()

            if row:
                gap_id = row["id"]
                new_attempts = row["attempt_count"] + 1
                new_status = row["status"]

                # Tuzak 1 Ã‡Ã¶zÃ¼mÃ¼: 5 veya daha fazla kez denenip Ã§Ã¶zÃ¼lememiÅŸse ABANDONED yap
                if new_attempts >= 5 and new_status == "OPEN":
                    new_status = "ABANDONED"
                    logger.warning(
                        "Gap #%d (%s -> %s) reached %d attempts. Marking as ABANDONED.",
                        gap_id, prob_sig, lemma_sig, new_attempts
                    )

                conn.execute(
                    """
                    UPDATE open_gaps
                    SET attempt_count = ?, flaw_mechanism = COALESCE(?, flaw_mechanism),
                        last_attempt_episode = ?, status = ?
                    WHERE id = ?;
                    """,
                    (new_attempts, flaw, episode_id, new_status, gap_id),
                )
                conn.commit()
                updated = conn.execute("SELECT * FROM open_gaps WHERE id = ?;", (gap_id,)).fetchone()
                return self._row_to_record(updated)

            else:
                now_str = datetime.now(timezone.utc).isoformat()
                cursor = conn.execute(
                    """
                    INSERT INTO open_gaps (problem_signature, missing_lemma, flaw_mechanism, attempt_count, last_attempt_episode, first_detected_at, status)
                    VALUES (?, ?, ?, 1, ?, ?, 'OPEN');
                    """,
                    (prob_sig, lemma_sig, flaw, episode_id, now_str),
                )
                conn.commit()
                inserted = conn.execute("SELECT * FROM open_gaps WHERE id = ?;", (cursor.lastrowid,)).fetchone()
                return self._row_to_record(inserted)

    def get_priority_gaps(self, limit: int = 3) -> list[GapRecord]:
        """Returns highest priority open gaps sorted by fewest attempts then earliest detected."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM open_gaps
                WHERE status = 'OPEN'
                ORDER BY attempt_count ASC, first_detected_at ASC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
            return [self._row_to_record(r) for r in rows]

    @staticmethod
    def _escape_like(value: str) -> str:
        """GLM audit F3.4: LIKE desenine giren değerlerde joker karakterleri kaçırır.

        % ve _ kullanıcı/metin verisinde geçerse joker DAVRANIR (yanlış gap'in
        çözülmesine yol açar); ESCAPE '\\' ile birlikte kullanılır.
        """
        return (
            value.replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
        )

    def mark_resolved(self, problem_signature: str, missing_lemma: str = "") -> bool:
        """Marks a gap as RESOLVED when the required lemma or target problem is verified."""
        prob_sig = " ".join(problem_signature.strip().split())
        lemma_sig = " ".join(missing_lemma.strip().split())
        if not prob_sig:
            return False

        with self._lock, self._connect() as conn:
            if lemma_sig:
                cursor = conn.execute(
                    """
                    UPDATE open_gaps
                    SET status = 'RESOLVED'
                    WHERE (problem_signature = ? OR problem_signature LIKE ? ESCAPE '\\')
                      AND (missing_lemma = ? OR missing_lemma LIKE ? ESCAPE '\\')
                      AND status = 'OPEN';
                    """,
                    (
                        prob_sig,
                        f"%{self._escape_like(prob_sig)}%",
                        lemma_sig,
                        f"%{self._escape_like(lemma_sig)}%",
                    ),
                )
            else:
                cursor = conn.execute(
                    """
                    UPDATE open_gaps
                    SET status = 'RESOLVED'
                    WHERE (problem_signature = ? OR problem_signature LIKE ? ESCAPE '\\')
                      AND status = 'OPEN';
                    """,
                    (
                        prob_sig,
                        f"%{self._escape_like(prob_sig)}%",
                    ),
                )
            conn.commit()
            return cursor.rowcount > 0

    def increment_gap_attempt(
        self,
        gap_id: int,
        episode_id: str = "",
        max_attempts: int = 5,
    ) -> Optional[GapRecord]:
        """Increments attempt_count for a gap by ID and abandons it at max_attempts."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM open_gaps WHERE id = ?;",
                (gap_id,),
            ).fetchone()
            if not row:
                return None
            new_attempts = int(row["attempt_count"] or 0) + 1
            new_status = row["status"]
            if new_attempts >= max_attempts and new_status == "OPEN":
                new_status = "ABANDONED"
                logger.warning(
                    "Gap #%d (%s -> %s) reached %d attempts via closure loop. Marking as ABANDONED.",
                    gap_id, row["problem_signature"], row["missing_lemma"], new_attempts,
                )
            conn.execute(
                """
                UPDATE open_gaps
                SET attempt_count = ?, last_attempt_episode = ?, status = ?
                WHERE id = ?;
                """,
                (new_attempts, episode_id or row["last_attempt_episode"], new_status, gap_id),
            )
            conn.commit()
            updated = conn.execute("SELECT * FROM open_gaps WHERE id = ?;", (gap_id,)).fetchone()
            return self._row_to_record(updated) if updated else None

    def mark_resolved_by_id(self, gap_id: int) -> bool:
        """Marks a gap as RESOLVED by its primary ID."""
        with self._lock, self._connect() as conn:
            cursor = conn.execute(
                "UPDATE open_gaps SET status = 'RESOLVED' WHERE id = ?;",
                (gap_id,),
            )
            conn.commit()
            return cursor.rowcount > 0

    def format_for_prompt(self, limit: int = 3) -> str:
        """Formats top priority open gaps for injection into R:MATHEMATICIAN prompt."""
        gaps = self.get_priority_gaps(limit=limit)
        if not gaps:
            return ""

        lines = ["OPEN GAPS requiring attention (prioritize closing these missing lemmas):"]
        for i, g in enumerate(gaps, 1):
            prob_excerpt = g.problem_signature[:60] + ("..." if len(g.problem_signature) > 60 else "")
            lemma_excerpt = g.missing_lemma[:80] + ("..." if len(g.missing_lemma) > 80 else "")
            lines.append(f"  {i}. {prob_excerpt} â†’ missing: {lemma_excerpt} (attempted {g.attempt_count}x)")
        lines.append("Try to formalize or close one of these missing bridge lemmas.")
        return "\n".join(lines)

    def _row_to_record(self, row: sqlite3.Row) -> GapRecord:
        return GapRecord(
            id=row["id"],
            problem_signature=row["problem_signature"],
            missing_lemma=row["missing_lemma"],
            flaw_mechanism=row["flaw_mechanism"],
            attempt_count=row["attempt_count"],
            last_attempt_episode=row["last_attempt_episode"],
            first_detected_at=row["first_detected_at"],
            status=row["status"],
        )
