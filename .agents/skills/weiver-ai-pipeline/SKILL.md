---
name: weiver-ai-pipeline
description: Modify Weiver AI DSPy, embedding, matching, interview, or evaluation behavior while preserving pipeline contracts.
---

# Weiver AI pipeline

Use this skill for changes under `signatures/` or `modules/`, and for service or
API changes whose behavior depends on LLM inference, embeddings, matching,
interview sequencing, or evaluation results.

Before editing, trace the affected path from its API or event input through the
Pydantic contract, module/signature, persistence, and returned API/event output.
Read [references/pipeline-contracts.md](references/pipeline-contracts.md) for the
project-specific boundaries and risk checks.

## Working rules

- Change the smallest layer that owns the behavior. Keep DSPy I/O declarations
  in `signatures/` and orchestration in `modules/`.
- Preserve existing Pydantic and event contracts unless coordinated contract
  evolution is explicitly in scope.
- Treat model output as untrusted structured input. Retain type, range, empty
  value, and fallback handling at the boundary where output is consumed.
- Keep synchronous inference and embedding work off the event loop.
- When an embedding model or dimension changes, account for stored vectors and
  pgvector column compatibility instead of treating it as a code-only edit.
- Preserve interview question-code compatibility unless the task explicitly
  includes a state migration.
- Add deterministic tests for orchestration and contracts. Describe prompt or
  model quality as unverified unless a representative evaluation was run.

Finish by running focused tests plus `python -m unittest discover -s tests`.
