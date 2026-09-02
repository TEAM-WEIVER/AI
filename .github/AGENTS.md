# Git Workflow

## Issue workflow

코드 변경 작업은 GitHub Issue 단위로 진행한다.

이슈생성은 issue_template.md를 보고 생성한다.

브랜치명은 이슈 번호를 포함한다.

예:
- `feat/137-promotion`
- `fix/142-spark-timeout`

## Commit

작업이 이슈를 해결하는 경우 마지막 커밋 메시지에 다음 형식을 포함한다.

`Closes #<issue-number>`

예:

`Closes #137`

## Finish workflow

작업이 완료되면 PR을 생성하지 않는다.

대신 프로젝트의 다음 스크립트를 실행한다.

```bash
./.github/scripts/finish-branch.sh