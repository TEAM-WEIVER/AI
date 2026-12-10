-- WEI-16 ①: structured analysis of a job posting pasted by an applicant.
-- Apply before the worker that consumes POSTING_JD_ANALYSIS_REQUESTED.
BEGIN;
CREATE TABLE IF NOT EXISTS posting_jd_analyses (
    posting_public_id VARCHAR(36) PRIMARY KEY,
    applicant_id INTEGER NOT NULL,
    request_event_id VARCHAR NOT NULL,
    request_occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
    input_sha256 VARCHAR(64) NOT NULL,
    jd_status VARCHAR(20) NOT NULL,
    analysis JSONB NOT NULL,
    completed_result JSONB NOT NULL,
    analyzer_version VARCHAR(120) NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT ck_posting_jd_status CHECK (jd_status IN ('OK','INSUFFICIENT'))
);
CREATE INDEX IF NOT EXISTS ix_posting_jd_analyses_applicant_id ON posting_jd_analyses (applicant_id);
COMMIT;
