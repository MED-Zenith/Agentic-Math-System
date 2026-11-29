-- migrations/005_open_gaps.sql — Open Deductive Gaps & Missing Lemma Priority Queue (Task 13.2)

CREATE TABLE IF NOT EXISTS open_gaps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    problem_signature TEXT NOT NULL,
    missing_lemma TEXT NOT NULL,        -- adversary'nin REQUIRED_LEMMA veya missing lemma alani
    flaw_mechanism TEXT,                -- adversary'nin FLAW_MECHANISM alani
    attempt_count INTEGER DEFAULT 1,
    last_attempt_episode TEXT,
    first_detected_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    status TEXT DEFAULT 'OPEN',         -- OPEN, RESOLVED, ABANDONED
    UNIQUE(problem_signature, missing_lemma)
);

CREATE INDEX IF NOT EXISTS idx_gaps_status ON open_gaps(status);
CREATE INDEX IF NOT EXISTS idx_gaps_attempts ON open_gaps(attempt_count);
