-- WEI-15: record why an unreadable portfolio PDF was skipped, so a redelivered
-- completion event reports the same portfolio_issue.
-- Apply before starting the updated worker. Existing rows keep portfolio_issue NULL.
BEGIN;
ALTER TABLE applicant_analysis_states
    ADD COLUMN IF NOT EXISTS portfolio_issue VARCHAR(20);
ALTER TABLE applicant_analysis_states
    DROP CONSTRAINT IF EXISTS ck_analysis_portfolio_issue;
ALTER TABLE applicant_analysis_states
    ADD CONSTRAINT ck_analysis_portfolio_issue CHECK (
        portfolio_issue IS NULL OR (
            portfolio_status = 'unavailable'
            AND portfolio_issue IN ('encrypted', 'too_many_pages', 'text_too_long', 'no_text', 'unreadable')
        )
    );
COMMIT;
