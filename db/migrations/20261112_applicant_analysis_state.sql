-- WEI-12: internal extraction checkpoint and idempotent analysis result.
-- Apply after the WEI-10 portfolio migrations, before the new worker.
BEGIN;
CREATE TABLE IF NOT EXISTS applicant_analysis_states (
    applicant_id INTEGER PRIMARY KEY REFERENCES user_essays (applicant_id),
    submission_version INTEGER NOT NULL,
    request_event_id VARCHAR NOT NULL,
    request_occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
    input_sha256 VARCHAR(64) NOT NULL,
    portfolio_status VARCHAR(20) NOT NULL,
    portfolio_file JSONB,
    document JSONB,
    completed_result JSONB,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT ck_analysis_portfolio_status CHECK (portfolio_status IN ('pdf','none','unavailable')),
    CONSTRAINT ck_analysis_submission_version CHECK (submission_version >= 1)
);
COMMIT;
