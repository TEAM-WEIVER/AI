#!/usr/bin/env bash
set -euo pipefail

TITLE="${1:-}"
TYPE="${2:-feat}"
SLUG="${3:-${LINEAR_BRANCH_SLUG:-}}"
BASE_BRANCH="${BASE_BRANCH:-main}"
LINEAR_TEAM_NAME="${LINEAR_TEAM_NAME:-Weiver}"

if [ -z "$TITLE" ]; then
  echo "사용법: ./.github/scripts/start-linear-work.sh \"작업 제목\" [feat|fix|chore|docs|test|infra] [english-branch-slug]"
  exit 1
fi

if ! git diff-index --quiet HEAD --; then
  echo "커밋하지 않은 변경사항이 있습니다. 작업 시작 전에 정리해주세요."
  exit 1
fi

ISSUE_JSON="$(python3 .github/scripts/linear_issue.py create \
  --team "$LINEAR_TEAM_NAME" \
  --title "$TITLE" \
  --description "${LINEAR_DESCRIPTION:-}" \
  --priority "${LINEAR_PRIORITY:-3}" \
  --type "$TYPE" \
  --slug "$SLUG" \
  --json)"

if [ -z "$SLUG" ] && ! printf '%s' "$TITLE" | grep -q '[A-Za-z0-9]'; then
  echo "경고: 제목에 영문/숫자가 없어 브랜치 slug가 'task'가 됩니다. 세 번째 인자로 영문 slug를 넘겨주세요." >&2
fi

LINEAR_KEY="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["identifier"])' <<< "$ISSUE_JSON")"
LINEAR_URL="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["url"])' <<< "$ISSUE_JSON")"
BRANCH_NAME="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["branchName"])' <<< "$ISSUE_JSON")"

git switch "$BASE_BRANCH"
git pull --ff-only origin "$BASE_BRANCH"
git switch -c "$BRANCH_NAME"

echo "Linear Issue: $LINEAR_KEY"
echo "Linear URL: $LINEAR_URL"
echo "작업 브랜치: $BRANCH_NAME"
