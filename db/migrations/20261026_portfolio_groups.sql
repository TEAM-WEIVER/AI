-- WEI-10: selected production schema (two portfolio tables + interview snapshots).
-- Apply before starting the new worker. Existing candidate data is retained.
BEGIN;

-- Earlier five-table experiments are not an accepted production schema.
DO $$ BEGIN
    IF to_regclass('portfolio_starter_questions') IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid = to_regclass('portfolio_starter_questions')
          AND attname = 'group_id' AND NOT attisdropped
    ) THEN
        RAISE EXCEPTION 'Unsupported prototype portfolio schema; convert it separately before applying this migration';
    END IF;
END $$;

ALTER TABLE interview_sessions ADD COLUMN IF NOT EXISTS external_session_id VARCHAR(64);
ALTER TABLE interview_sessions ADD COLUMN IF NOT EXISTS portfolio_context JSONB;
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'interview_sessions'::regclass
          AND conname = 'interview_sessions_external_session_id_key'
    ) THEN
        ALTER TABLE interview_sessions ADD CONSTRAINT interview_sessions_external_session_id_key
            UNIQUE (external_session_id);
    END IF;
END $$;
ALTER TABLE interview_questions ADD COLUMN IF NOT EXISTS source_context JSONB;
ALTER TABLE interview_reports ADD COLUMN IF NOT EXISTS context_snapshot JSONB;

CREATE TABLE IF NOT EXISTS portfolio_groups (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    applicant_id INTEGER NOT NULL REFERENCES user_essays (applicant_id),
    group_type VARCHAR(20) NOT NULL,
    title VARCHAR(120) NOT NULL,
    content TEXT NOT NULL,
    source_pages INTEGER[] NOT NULL,
    file_key TEXT,
    appeal_points JSONB NOT NULL DEFAULT '[]'::JSONB,
    request_event_id VARCHAR NOT NULL,
    request_occurred_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT ck_portfolio_group_type CHECK (group_type IN ('project','unassigned')),
    CONSTRAINT ck_portfolio_page_numbers CHECK (
        array_ndims(source_pages) = 1 AND cardinality(source_pages) BETWEEN 1 AND 30
        AND array_position(source_pages, NULL) IS NULL
        AND 1 <= ALL(source_pages) AND 30 >= ALL(source_pages)
    )
);
CREATE INDEX IF NOT EXISTS ix_portfolio_groups_applicant_id ON portfolio_groups (applicant_id);
CREATE INDEX IF NOT EXISTS ix_portfolio_groups_request_event_id ON portfolio_groups (request_event_id);

CREATE TABLE IF NOT EXISTS portfolio_starter_questions (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    group_id VARCHAR(36) NOT NULL REFERENCES portfolio_groups (id) ON DELETE CASCADE,
    question VARCHAR(140) NOT NULL,
    purpose VARCHAR(20) NOT NULL,
    selection_reason JSONB NOT NULL,
    evidence JSONB NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT uq_starter_per_group UNIQUE (group_id),
    CONSTRAINT ck_group_starter_purpose CHECK (purpose IN ('rationale','knowing_use','depth','tradeoff')),
    CONSTRAINT ck_group_starter_question_length CHECK (length(question) BETWEEN 1 AND 140)
);

-- Keep inserts compatible with databases created during direct-generation rollout.
ALTER TABLE portfolio_groups ALTER COLUMN appeal_points SET DEFAULT '[]'::JSONB;
COMMIT;
