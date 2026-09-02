#!/usr/bin/env bash
set -e

BRANCH="${1:-$(git branch --show-current)}"

if [ "$BRANCH" = "main" ]; then
  echo "main에서는 실행할 수 없습니다."
  exit 1
fi

if ! git diff-index --quiet HEAD --; then
  echo "커밋하지 않은 변경사항이 있습니다."
  exit 1
fi

echo "작업 브랜치: $BRANCH"

git push origin "$BRANCH"

git switch main
git pull --ff-only origin main
git merge "$BRANCH"
git push origin main

git branch -d "$BRANCH"

if git ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
  git push origin --delete "$BRANCH"
fi

echo "완료: $BRANCH → main"