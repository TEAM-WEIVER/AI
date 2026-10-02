# Weiver AI review checklist

Apply only categories touched by the change.

## Contracts and compatibility

- API, event, and database models remain in their respective layers.
- Required fields, enum values, routing keys, and serialized shapes remain
  compatible or include an explicit migration.
- Interview state/question codes and legacy mappings remain valid.
- Embedding model/dimension changes include stored-vector compatibility.

## Event reliability

- `EventType`, parser, binding, dispatcher, and response event agree.
- Database changes commit before a success event is published.
- Failures roll back before retry/reject; ack does not happen prematurely.
- Redelivery cannot duplicate durable state or external side effects.
- Correlation IDs and timezone-aware timestamps are correct.

## Async and resource safety

- Blocking inference, embeddings, or client calls do not run on the event loop.
- Tasks, RabbitMQ connections/channels, and DB sessions are closed or canceled.
- Concurrent work does not share a SQLAlchemy session unsafely.
- Retry/backoff is bounded and cancellation is not swallowed.

## LLM and data behavior

- Model output is validated before persistence or publication.
- Empty, malformed, out-of-range, and provider-failure paths are handled.
- Prompt/model changes do not claim quality improvements without evaluation.
- Matching scores, ordering, and no-result behavior remain coherent.

## Security and privacy

- No credentials, environment values, raw event bodies, resumes, essays,
  interview answers, or full prompts are newly logged or committed.
- Errors returned through HTTP/events do not expose internals or candidate
  content.
- Debug endpoints or schemas are not unintentionally exposed in production.

## Tests and operations

- Tests cover changed success, failure, compatibility, and redelivery paths.
- Tests assert behavior rather than implementation wording.
- Runtime/deployment documentation matches tracked files and CI commands.
- The change does not depend silently on ignored workstation-only files.
