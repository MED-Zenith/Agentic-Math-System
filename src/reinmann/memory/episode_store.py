"""
src/reinmann/memory/episode_store.py â€” Episode Persistence & State Store
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from enum import Enum
import os
from pathlib import Path
from typing import Any, Generator, Optional
from pydantic import BaseModel, Field

DEFAULT_DB_PATH = Path(os.environ.get("REINMANN_STATE_DB", str(Path(__file__).resolve().parents[3] / "data" / "knowledge_catalog.db")))
MIGRATION_PATH = Path(__file__).resolve().parents[3] / "migrations" / "004_episodes.sql"


class EpisodeState(str, Enum):
    PLANNING = "PLANNING"
    GENERATE_PROBE = "GENERATE_PROBE"
    VERIFY = "VERIFY"
    PROMOTE_OR_REJECT = "PROMOTE_OR_REJECT"
    JOURNAL = "JOURNAL"
    RETRY_OR_ADVANCE = "RETRY_OR_ADVANCE"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class EpisodeRecord(BaseModel):
    episode_id: str
    target_hypothesis: str
    state: EpisodeState = EpisodeState.PLANNING
    current_turn: int = 0
    max_turns: int = 10
    total_tokens: int = 0
    max_tokens: int = 50000
    outcome: Optional[str] = None
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    metadata: dict[str, Any] = Field(default_factory=dict)


class EpisodeStore:
    """Persistent SQLite store for Episode lifecycles and turn states."""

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
        if self.db_path.parent:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        if MIGRATION_PATH.exists():
            sql = MIGRATION_PATH.read_text(encoding="utf-8")
        else:
            sql = """
            CREATE TABLE IF NOT EXISTS episodes (
                episode_id TEXT PRIMARY KEY,
                target_hypothesis TEXT NOT NULL,
                state TEXT NOT NULL CHECK (state IN ('PLANNING', 'GENERATE_PROBE', 'VERIFY', 'PROMOTE_OR_REJECT', 'JOURNAL', 'RETRY_OR_ADVANCE', 'COMPLETED', 'FAILED')),
                current_turn INTEGER NOT NULL DEFAULT 0,
                max_turns INTEGER NOT NULL DEFAULT 10,
                total_tokens INTEGER NOT NULL DEFAULT 0,
                max_tokens INTEGER NOT NULL DEFAULT 50000,
                outcome TEXT,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE INDEX IF NOT EXISTS idx_episodes_state ON episodes(state);
            CREATE INDEX IF NOT EXISTS idx_episodes_created ON episodes(created_at);
            """

        with self._lock, self._connection() as conn:
            conn.executescript(sql)

    def create_episode(self, episode: EpisodeRecord) -> str:
        with self._lock, self._connection() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO episodes (
                        episode_id, target_hypothesis, state, current_turn,
                        max_turns, total_tokens, max_tokens, outcome,
                        created_at, updated_at, metadata_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        episode.episode_id,
                        episode.target_hypothesis,
                        episode.state.value,
                        episode.current_turn,
                        episode.max_turns,
                        episode.total_tokens,
                        episode.max_tokens,
                        episode.outcome,
                        episode.created_at,
                        episode.updated_at,
                        json.dumps(episode.metadata, ensure_ascii=False),
                    ),
                )
        return episode.episode_id

    def get_episode(self, episode_id: str) -> Optional[EpisodeRecord]:
        with self._lock, self._connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT * FROM episodes WHERE episode_id = ?", (episode_id,))
            row = cur.fetchone()
            if not row:
                return None
            return EpisodeRecord(
                episode_id=row["episode_id"],
                target_hypothesis=row["target_hypothesis"],
                state=EpisodeState(row["state"]),
                current_turn=row["current_turn"],
                max_turns=row["max_turns"],
                total_tokens=row["total_tokens"],
                max_tokens=row["max_tokens"],
                outcome=row["outcome"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
                metadata=json.loads(row["metadata_json"]),
            )

    def update_state(
        self,
        episode_id: str,
        state: EpisodeState,
        outcome: Optional[str] = None,
        metadata_update: Optional[dict[str, Any]] = None,
    ) -> None:
        with self._lock, self._connection() as conn:
            with conn:
                ep = self.get_episode(episode_id)
                if not ep:
                    raise KeyError(f"Episode not found: {episode_id}")
                meta = ep.metadata
                if metadata_update:
                    meta.update(metadata_update)

                conn.execute(
                    """
                    UPDATE episodes
                    SET state = ?, outcome = COALESCE(?, outcome), updated_at = ?, metadata_json = ?
                    WHERE episode_id = ?
                    """,
                    (
                        state.value,
                        outcome,
                        time.time(),
                        json.dumps(meta, ensure_ascii=False),
                        episode_id,
                    ),
                )

    def record_turn(
        self,
        episode_id: str,
        turn_tokens: int,
        state: Optional[EpisodeState] = None,
    ) -> tuple[int, int]:
        """Increments turn counter and consumed tokens. Returns (new_turn, new_total_tokens)."""
        with self._lock, self._connection() as conn:
            with conn:
                ep = self.get_episode(episode_id)
                if not ep:
                    raise KeyError(f"Episode not found: {episode_id}")
                new_turn = ep.current_turn + 1
                new_tokens = ep.total_tokens + turn_tokens
                new_state = state.value if state else ep.state.value

                conn.execute(
                    """
                    UPDATE episodes
                    SET current_turn = ?, total_tokens = ?, state = ?, updated_at = ?
                    WHERE episode_id = ?
                    """,
                    (new_turn, new_tokens, new_state, time.time(), episode_id),
                )
                return new_turn, new_tokens
