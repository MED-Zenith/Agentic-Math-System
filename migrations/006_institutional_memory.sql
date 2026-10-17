-- migrations/006_institutional_memory.sql
-- Institutional Memory Layer (MEM-POS, MEM-NEG, MEM-OPEN, MEM-NUM, MEM-COST) & Open Threads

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
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_canonical
    ON memory_entries(canonical_hash, layer)
    WHERE status='ACTIVE';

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
);
