-- WEI-10: freeze selected portfolio sources for each interview.
-- Apply after 20261026_portfolio_groups.sql and before starting the new worker.
BEGIN;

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

COMMIT;
