-- migrations/004_episodes.sql
-- Episode persistence schema for REINMANN orchestrator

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
