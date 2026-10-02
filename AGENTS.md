# AGENTS.md

## Project

`weiver-ai` is the AI service for the Weiver recruiting platform. It exposes
FastAPI endpoints, consumes and publishes RabbitMQ domain events, runs DSPy
pipelines for matching and interviews, and stores relational/vector data in
PostgreSQL with pgvector.

Python 3.12 is the target runtime. Production entrypoint: `main:app` on port
8000. Local Docker development uses port 8002 when the ignored local Compose
files are present.

## Sources of truth

- Prefer the current code and tracked CI configuration over prose that has
  drifted.
- Do not assume ignored workstation files such as `.env.local`,
  `docker-compose.local.yaml`, or `Dockerfile.local` exist in every checkout.
- Never expose or commit `.env*`, `*.pem`, `*.db`, `mlruns/`, `logs/`, `venv/`,
  API keys, credentials, or candidate data.
- `models/debug_sehemas.py` is a legacy misspelling used by imports. Do not
  rename it without updating every caller as a separately scoped migration.

## Repository map

- `api/`: FastAPI transport and dependency boundaries.
- `models/schemas.py`: API Pydantic contracts.
- `models/event_queue.py`: RabbitMQ envelope and payload contracts.
- `models/database.py`: SQLAlchemy persistence models.
- `signatures/`: DSPy input/output declarations.
- `modules/`: LLM, embedding, matching, interview, and evaluation logic.
- `services/`: persistence-oriented application helpers.
- `mq/`: RabbitMQ topology, producer, consumer, and event dispatch.
- `tests/`: `unittest` test suite used by CI.

## Task-specific skills

Reusable project skills follow the Agent Skills `SKILL.md` format under
`.agents/skills/`. Agents with skill discovery should load only the relevant
skill. Other agents should read the listed entrypoint when its trigger matches.

- `weiver-ai-pipeline`: DSPy signatures/modules, model selection, embeddings,
  matching, interview flow, or evaluation behavior.
- `weiver-event-processing`: event payloads, routing keys, RabbitMQ topology,
  consumer retry/ack behavior, dispatch, or event handlers.
- `review-weiver-ai`: user-requested reviews. Also use an independent read-only
  review pass for material changes spanning event contracts, persistence,
  security, or LLM behavior when such a pass is available.

## Implementation invariants

- Keep API Pydantic models, event Pydantic models, and SQLAlchemy models in
  their existing layers; do not interchange them for convenience.
- Keep FastAPI routers thin. Put reusable pipeline logic in `modules/` and
  event orchestration in `mq/handlers/dispatcher.py`.
- Preserve published API and event fields unless the task explicitly includes
  a coordinated contract change. Prefer additive, backward-compatible changes.
- Do not block the asyncio event loop with model inference, embedding work, or
  other synchronous heavy calls. Use the established `asyncio.to_thread`
  boundary where appropriate.
- Keep database transactions explicit. Roll back failed work and close every
  session created by a worker.
- Do not claim an LLM/prompt change improves quality without a reproducible
  evaluation or test. Separate contract correctness from model-quality claims.
- Log identifiers and event metadata, not raw resumes, essays, interview
  answers, event bodies, secrets, or credentials.

## Verification

Run the narrowest relevant checks first, then the tracked CI test command:

```bash
python -m unittest discover -s tests
```

If the local Compose files exist, the service can be checked in Docker:

```bash
docker compose -f docker-compose.local.yaml up -d --build
docker compose -f docker-compose.local.yaml exec weiver-ai \
  python -m unittest discover -s tests
```

Do not require unavailable external LLM, RabbitMQ, PostgreSQL, or AWS services
for a unit test when a focused fake or stub can verify the behavior.

## Git and delivery

- Work from a Linear issue using a branch containing `WEI-<number>`; use
  `feat`, `fix`, `chore`, `docs`, `test`, or `infra` according to the change.
- Include the Linear key in the branch, commit, or PR metadata. PR CI enforces
  the reference and runs the unit tests.
- Do not push, create a PR, deploy, or change Linear status unless the user has
  requested that external action.
- Before handoff, inspect `git status` and the diff, report tests actually run,
  and call out any unverified integration behavior.
