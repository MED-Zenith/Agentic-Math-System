-- migrations/003_discovery_journal.sql
-- Discovery Journal schema for persistent failure learning & epistemic obstacles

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

-- Trigger: Re-validate entry_type on insert/update defensively
CREATE TRIGGER IF NOT EXISTS trg_discovery_journal_validate_type_insert
BEFORE INSERT ON discovery_journal
FOR EACH ROW
WHEN NEW.entry_type NOT IN ('OBSTACLE', 'FAILED_ROUTE', 'REFACTORED_LEMMA', 'DISPROVED_CLAIM', 'DEFINITION_CHANGE')
BEGIN
    SELECT RAISE(ABORT, 'Geçersiz entry_type: OBSTACLE, FAILED_ROUTE, REFACTORED_LEMMA, DISPROVED_CLAIM, DEFINITION_CHANGE olmalıdır.');
END;

CREATE TRIGGER IF NOT EXISTS trg_discovery_journal_validate_type_update
BEFORE UPDATE OF entry_type ON discovery_journal
FOR EACH ROW
WHEN NEW.entry_type NOT IN ('OBSTACLE', 'FAILED_ROUTE', 'REFACTORED_LEMMA', 'DISPROVED_CLAIM', 'DEFINITION_CHANGE')
BEGIN
    SELECT RAISE(ABORT, 'Geçersiz entry_type: OBSTACLE, FAILED_ROUTE, REFACTORED_LEMMA, DISPROVED_CLAIM, DEFINITION_CHANGE olmalıdır.');
END;

-- Indexes for efficient querying by episode, entry type, and chronology
CREATE INDEX IF NOT EXISTS idx_discovery_journal_episode ON discovery_journal(episode_id);
CREATE INDEX IF NOT EXISTS idx_discovery_journal_type ON discovery_journal(entry_type);
CREATE INDEX IF NOT EXISTS idx_discovery_journal_created ON discovery_journal(created_at);
