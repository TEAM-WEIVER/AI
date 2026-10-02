# Pipeline contracts

## Layer ownership

- `signatures/`: DSPy input and output fields. A field change can affect prompt
  construction, parsing, module code, tests, and outbound contracts.
- `modules/`: inference orchestration and reusable domain computations.
- `services/`: database-facing helpers and application operations.
- `api/`: request validation, dependency injection, and HTTP response mapping.
- `models/schemas.py`: HTTP Pydantic contracts.
- `models/event_queue.py`: cross-service RabbitMQ contracts.
- `models/database.py`: SQLAlchemy storage shape.

Do not move a type between these layers merely to avoid an explicit conversion.

## LLM selection

`modules/llm.py` owns model construction and the fast/reasoning model contexts.
Use the existing `use_fast_lm()` and `use_reasoning_lm()` boundaries rather
than globally reconfiguring DSPy inside an operation. A model-name change can
change latency, cost, supported structured output, and evaluation behavior.

## Interview flow

`modules/interview.py` uses stable question codes such as `S_01_00`,
`C_01_00`, retry codes, and `E_00_00`. Its legacy state mapping is an explicit
compatibility layer. When changing the flow, verify:

- first and terminal states;
- main, follow-up, and culture retry transitions;
- duplicate-question avoidance;
- compatibility of legacy numeric states;
- persisted question codes and outbound event fields.

## Embeddings and matching

Embedding changes affect stored vectors, pgvector dimensions, similarity
queries, and ranking. Confirm the producer and every consumer use the same
model and dimension. Define a backfill or compatibility plan before changing
an existing stored-vector representation.

Matching changes should keep intermediate skill, culture, hard-filter, and
final scores distinguishable. Test empty candidate sets, missing prerequisite
embeddings, ties, and stable ordering where relevant.

## Async and privacy

DSPy, sentence-transformers, and blocking database/client calls must not run
directly on the asyncio event loop. Use the established thread boundary when
the dependency has no async interface.

Candidate resumes, essays, interview answers, and model prompts are sensitive.
Do not add them to logs or exceptions. Prefer event IDs, applicant IDs, session
IDs, counts, model names, and timings.

## Validation

Separate two kinds of evidence:

1. Contract tests: types, ranges, fallback behavior, state transitions, and
   serialization.
2. Quality evaluation: representative examples and explicit scoring criteria.

A passing unit test establishes contract behavior, not improved model quality.
