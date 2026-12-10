# Event contracts

## Current topology

- Topic exchange: `domain.events`
- Dead-letter exchange: `domain.events.dlx`
- Consumer queue: `ai.domain.events.queue`
- Dead-letter queue: `ai.domain.events.dlq`
- Binding keys live in `mq/queue.py`.
- Topology and consumer startup live in `mq/connection.py`.
- `mq/producer.py` publishes persistent JSON messages with broker confirms.

The consumer uses one delivery with bounded in-process retries. Pydantic
validation failures and a conflicting resubmission (same applicant analysis
version, different content) are rejected immediately; other failures are rolled
back, retried with backoff, and rejected to the DLQ after the limit.

An `APPLICANT_ANALYSIS_REQUESTED` that exhausts its retries first gets an
`APPLICANT_ANALYSIS_COMPLETED` with `outcome=FAILED` and `error.stage` /
`error.code` (`services/analysis_errors.py`), then goes to the DLQ. A
`POSTING_JD_ANALYSIS_REQUESTED` does the same with `POSTING_JD_ANALYSIS_COMPLETED`
(stage `JD_ANALYSIS`); its idempotency key is `posting_public_id` plus a hash of the
posting text (`services/posting_jd_analysis.py`), and an older edit arriving late is dropped. Immediate
rejections and unreadable bodies get no result; Spring's timeout covers them.

`POSTING_ANALYSIS_REQUESTED` (WEI-16 ②, posting-scoped cross analysis) is keyed by
`posting_public_id` and ordered by `submission_version`, not `occurred_at`
(`services/posting_analysis.py`): same version and content replays the stored reply
with the new correlation id; a lower version is dropped without a reply; the same version
with different content, or a posting owned by another applicant, is rejected to the DLQ
without a reply; a higher version is re-analyzed and replaces the row. A retry-exhausted
request gets `POSTING_ANALYSIS_COMPLETED` with `outcome=FAILED` and an `error.stage` of
`PORTFOLIO_DOWNLOAD`, `PORTFOLIO_ANALYSIS`, `JD_ANALYSIS`, `ANALYSIS` or `PROFILE_SAVE`
(unknown stages fall back to `ANALYSIS`) and a code of `S3_DOWNLOAD_FAILED`, `LLM_UNAVAILABLE`, `DB_ERROR` or
`INTERNAL`. `requirement_coverage` is empty unless `jd_status=OK`. ② runs the ① analysis
itself when none is stored but sends no ① reply. Spring draws the ② screen from the ②
reply alone, because requirement ids can change when ① re-analyzes the posting.
A `FAILED` result is never stored, so a redelivery can still succeed.

`INTERVIEW_QUESTION_REQUESTED` and `INTERVIEW_REPORT_REQUESTED` take an optional
`posting_public_id` (WEI-16 ③). With it, the interview pins the applicant's ②
posting-scoped analysis, then ①, to that posting for the whole session; a later request
naming a different posting than the pinned one is rejected. Without it (null), behavior
is unchanged. The question request digest includes the id only when it is present.

Problems with the portfolio file itself (`PortfolioProcessingError.issue`) are
not failures: the analysis finishes with `portfolio_status=unavailable` and
`portfolio_issue`. S3 download failures (`PortfolioDownloadError`) and
unexpected errors are retried instead.

## Envelope

`models/event_queue.py` defines the shared envelope:

- `event_id`: unique event identifier;
- `event_type`: stable enum value;
- `correlation_id`: request event ID on a response;
- `occurred_at`: timezone-aware timestamp;
- `version`: schema version;
- `data`: typed payload.

Response events should create a new `event_id`, retain the request event ID in
`correlation_id`, and use a timezone-aware UTC timestamp.

## Adding or changing an event

Inspect and update only the pieces the contract needs:

1. `EventType` and typed request/response payloads.
2. The parser's discriminated union or adapter.
3. Routing-key derivation and queue bindings.
4. Dispatcher branch and handler.
5. Persistence and idempotency boundary.
6. Completion event and correlation.
7. Producer/consumer tests, including invalid payload and redelivery paths.

Confirm the Spring server contract separately when it is outside this
repository. Do not infer that a local schema edit updates the other service.

## Transaction and delivery boundary

For handlers that mutate the database, the established order is database
commit followed by completion-event publication. This prevents publishing a
success for an uncommitted transaction, but it still permits redelivery if the
commit succeeds and publication or ack fails. The handler therefore needs an
idempotent lookup/upsert or another explicit duplicate-prevention mechanism.

Never acknowledge a delivery before required persistence and publishing have
completed. On failure, roll back the session before retry/reject.

## Review risks

- event enum value differs from routing key or parser type;
- binding does not match the new request routing key;
- required payload field breaks an older producer;
- response omits correlation or uses the request event ID as its own ID;
- blocking LLM/embedding work runs directly on the event loop;
- successful redelivery duplicates data or external side effects;
- retry logs expose raw candidate content;
- transaction commits after a success event is published.
