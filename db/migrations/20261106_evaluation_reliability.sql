-- WEI-10: session-owned culture results and resumable answer evaluation.
-- Apply after 20261102_portfolio_interview_context.sql, before starting workers.
BEGIN;
ALTER TABLE interview_transcripts ADD COLUMN IF NOT EXISTS culture_result JSONB;
ALTER TABLE interview_transcripts ADD COLUMN IF NOT EXISTS evaluation_progress JSONB;
ALTER TABLE interview_reports ADD COLUMN IF NOT EXISTS culture_result JSONB;
COMMIT;
