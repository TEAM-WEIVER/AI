---
name: review-weiver-ai
description: Review Weiver AI changes for correctness, event reliability, async safety, privacy, and missing tests without editing code.
---

# Review Weiver AI changes

Perform a read-only, evidence-based review. Do not edit files unless the user
explicitly asks for fixes after receiving the findings.

## Scope

1. Inspect `git status`, staged and unstaged diffs, and relevant untracked
   files. For a branch or pull-request review, compare against the stated base.
2. Read each changed file and only the direct contracts, callers, consumers,
   persistence models, and tests needed to validate the change.
3. Read [references/review-checklist.md](references/review-checklist.md) and
   apply only the sections relevant to the diff.
4. Run safe, focused checks when they can confirm or refute a finding. Do not
   require live external services merely to complete a code review.

## Output

Lead with actionable findings ordered by severity. Each finding must include:

- severity (`P0` critical through `P3` minor);
- a precise file and line;
- the concrete failure mode and triggering conditions;
- why existing tests or guards do not prevent it;
- a concise fix direction when useful.

Do not report preferences as defects. Avoid repeating the same root cause in
multiple findings. If no actionable findings remain, say so and list material
areas that were not verified, such as live RabbitMQ, PostgreSQL, or model
quality behavior.
