-- WEI-16 ②: posting-scoped cross analysis of an applicant's submission.
-- Apply before the worker that consumes POSTING_ANALYSIS_REQUESTED.
BEGIN;
CREATE TABLE IF NOT EXISTS posting_analyses (
    posting_public_id VARCHAR(36) PRIMARY KEY,
    applicant_id INTEGER NOT NULL,
    submission_version INTEGER NOT NULL,
    request_event_id VARCHAR NOT NULL,
    request_occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
    input_sha256 VARCHAR(64) NOT NULL,
    jd_input_sha256 VARCHAR(64) NOT NULL,
    jd_status VARCHAR(20) NOT NULL,
    portfolio_status VARCHAR(20) NOT NULL,
    portfolio_issue VARCHAR(30),
    documents JSONB NOT NULL,
    coverage JSONB NOT NULL,
    interview_focus JSONB NOT NULL,
    portfolio_projects JSONB NOT NULL,
    skill_tags JSONB NOT NULL,
    completed_result JSONB NOT NULL,
    analyzer_version VARCHAR(120) NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT ck_posting_analysis_jd_status CHECK (jd_status IN ('OK','INSUFFICIENT')),
    CONSTRAINT ck_posting_analysis_portfolio_status CHECK (portfolio_status IN ('pdf','none','unavailable'))
);
CREATE INDEX IF NOT EXISTS ix_posting_analyses_applicant_id ON posting_analyses (applicant_id);
COMMIT;
