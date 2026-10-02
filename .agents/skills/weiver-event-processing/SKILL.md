---
name: weiver-event-processing
description: Change Weiver RabbitMQ event contracts, routing, consumers, dispatch, retries, or handlers safely.
---

# Weiver event processing

Use this skill for changes to `models/event_queue.py`, `mq/`, or application
code that publishes or consumes Weiver domain events.

Read [references/event-contracts.md](references/event-contracts.md) before
editing. Trace both sides of every affected event: schema, routing key, binding,
parser/dispatcher, handler, persistence, response event, and tests.

## Working rules

- Preserve the shared event envelope and existing event values unless a
  coordinated cross-service migration is explicitly part of the task.
- Prefer additive payload evolution. New required fields need producer and
  consumer coordination or a compatible default/version strategy.
- Keep routing keys, queue bindings, `EventType`, parser unions, dispatcher
  branches, and handler response types synchronized.
- Commit successful database work before publishing its completion event.
  Roll back before retrying or rejecting a failed delivery.
- Design handlers for redelivery. Use stable business/event identifiers and
  avoid duplicate rows, questions, or side effects.
- Do not log raw message bodies or candidate content. Log the safe context
  produced from envelope and identifier fields.
- Retain durable queues/exchanges, persistent messages, publisher confirms,
  explicit ack/reject behavior, bounded retries, and DLQ routing unless the
  task deliberately changes the reliability model.

Add focused parsing/dispatch/handler tests, then run the full unit test command.
