#!/usr/bin/env bash
set -euo pipefail

BRANCH="${1:-$(git branch --show-current)}"
BASE_BRANCH="${BASE_BRANCH:-main}"
LINEAR_KEY_REGEX='WEV-[0-9]+'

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
  echo "브랜치명에 Linear 이슈 키가 필요합니다. 예: feat/WEV-15-rabbitmq-integration-test"
  exit 1
fi

echo "작업 브랜치: $BRANCH"
echo "Linear Issue: $LINEAR_KEY"

git push -u origin "$BRANCH"

if ! command -v gh >/dev/null 2>&1; then
  echo "GitHub CLI(gh)가 없어 PR을 자동 생성하지 못했습니다."
  echo "다음 명령으로 PR을 생성하세요:"
  echo "gh pr create --base \"$BASE_BRANCH\" --head \"$BRANCH\" --title \"$LINEAR_KEY ${BRANCH#*/}\" --body \"Closes $LINEAR_KEY\""
  exit 0
fi

if gh pr view "$BRANCH" >/dev/null 2>&1; then
  echo "이미 열린 PR이 있습니다."
  gh pr view "$BRANCH" --json url --jq .url
else
  gh pr create \
    --base "$BASE_BRANCH" \
    --head "$BRANCH" \
    --title "$LINEAR_KEY ${BRANCH#*/}" \
    --body "Closes $LINEAR_KEY"
fi

echo "완료: $BRANCH → PR 생성"
