#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(git -C "$SCRIPT_DIR" rev-parse --show-toplevel)"
cd "$REPO_ROOT"

BRANCH="${1:-$(git branch --show-current)}"
BASE_BRANCH="${BASE_BRANCH:-main}"
LINEAR_WORKSPACE_SLUG="${LINEAR_WORKSPACE_SLUG:-weiver}"
LINEAR_KEY_REGEX='WEI-[0-9]+'

if [ "$BRANCH" = "$BASE_BRANCH" ]; then
  echo "$BASE_BRANCH 에서는 실행할 수 없습니다."
  exit 1
fi

if ! git diff-index --quiet HEAD --; then
  echo "커밋하지 않은 변경사항이 있습니다."
  exit 1
fi

LINEAR_KEY="$(printf '%s\n' "$BRANCH" | grep -Eo "$LINEAR_KEY_REGEX" | head -n 1 || true)"

if [ -z "$LINEAR_KEY" ]; then
  echo "브랜치명에 Linear 이슈 키가 필요합니다. 예: feat/WEI-15-rabbitmq-integration-test"
  exit 1
fi

BRANCH_TYPE="${BRANCH%%/*}"
BRANCH_SLUG="${BRANCH#*/}"
BRANCH_SLUG="${BRANCH_SLUG#"$LINEAR_KEY"}"
BRANCH_SLUG="${BRANCH_SLUG#-}"
if [ "$BRANCH_TYPE" = "$BRANCH" ]; then
  BRANCH_TYPE="chore"
fi
# Commit-style title, e.g. "fix: WEI-13 applicant-analysis-contract". Override with PR_TITLE.
PR_TITLE="${PR_TITLE:-$BRANCH_TYPE: $LINEAR_KEY ${BRANCH_SLUG:-update}}"
PR_SUMMARY="${PR_SUMMARY:-${BRANCH#*/}}"

PR_TEMPLATE="$REPO_ROOT/.github/PULL_REQUEST_TEMPLATE.md"
if [ ! -f "$PR_TEMPLATE" ]; then
  echo "PR 템플릿을 찾을 수 없습니다: $PR_TEMPLATE"
  exit 1
fi

PR_BODY_FILE="$(mktemp "${TMPDIR:-/tmp}/weiver-pr-body.XXXXXX")"
trap 'rm -f -- "$PR_BODY_FILE"' EXIT

python3 - "$PR_TEMPLATE" "$PR_BODY_FILE" "$LINEAR_KEY" "$LINEAR_WORKSPACE_SLUG" "$PR_SUMMARY" <<'PY'
from pathlib import Path
import re
import sys

template, output, issue_key, workspace, summary = sys.argv[1:]
body = Path(template).read_text(encoding="utf-8")
body = re.sub(r"(?m)^- close WEI-[ \t]*$", lambda _: f"- close {issue_key}", body)
body = re.sub(
    r"(?m)^- Linear: https://linear\.app/[^/\s]+/issue/WEI-[ \t]*$",
    lambda _: f"- Linear: https://linear.app/{workspace}/issue/{issue_key}",
    body,
)
body = re.sub(r"(?m)^## Summary[ \t]*$", lambda m: f"{m.group()}\n\n- {summary}", body, count=1)
Path(output).write_text(body, encoding="utf-8")
PY

echo "작업 브랜치: $BRANCH"
echo "Linear Issue: $LINEAR_KEY"
echo "Linear URL: https://linear.app/$LINEAR_WORKSPACE_SLUG/issue/$LINEAR_KEY"

if [ -n "${LINEAR_API_KEY:-}" ]; then
  python3 .github/scripts/linear_issue.py validate --issue-key "$LINEAR_KEY"
else
  echo "LINEAR_API_KEY가 없어 로컬 Linear 검증은 건너뜁니다. GitHub Actions의 Linear PR Sync에서 검증됩니다."
fi

git push -u origin "$BRANCH"

if ! command -v gh >/dev/null 2>&1; then
  echo "GitHub CLI(gh)가 없어 PR을 자동 생성하지 못했습니다."
  echo "다음 명령으로 PR을 생성하세요:"
  echo "gh pr create --base \"$BASE_BRANCH\" --head \"$BRANCH\" --title \"$PR_TITLE\" --body \"<PR body>\""
  echo "PR 본문:"
  cat "$PR_BODY_FILE"
  exit 0
fi

if gh pr view "$BRANCH" >/dev/null 2>&1; then
  echo "이미 열린 PR이 있습니다."
  PR_URL="$(gh pr view "$BRANCH" --json url --jq .url)"
  echo "$PR_URL"
else
  PR_URL="$(gh pr create \
    --base "$BASE_BRANCH" \
    --head "$BRANCH" \
    --title "$PR_TITLE" \
    --body-file "$PR_BODY_FILE")"
  echo "$PR_URL"
fi

if [ -n "${LINEAR_API_KEY:-}" ]; then
  python3 .github/scripts/linear_issue.py attach-pr \
    --issue-key "$LINEAR_KEY" \
    --pr-url "$PR_URL" \
    --pr-title "$PR_TITLE"
  python3 .github/scripts/linear_issue.py transition \
    --issue-key "$LINEAR_KEY" \
    --state "${LINEAR_REVIEW_STATE:-In Review}"
fi

echo "완료: $BRANCH → PR 생성"
