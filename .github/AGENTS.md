# Git Workflow

## Issue workflow

코드 변경 작업은 Linear Issue 단위로 진행한다.

Linear 팀은 `WEIVER`, 이슈 키는 `WEV-숫자` 형식을 사용한다.
GitHub Issue는 외부 리포트나 Linear 이전 작업을 임시 기록할 때만 사용한다.

브랜치명은 Linear 이슈 키를 포함한다.

예:
- `feat/WEV-15-rabbitmq-integration-test`
- `fix/WEV-16-spark-ai-event-timeout`

## Commit

커밋 메시지나 PR 본문에는 Linear 이슈 키를 포함한다.

예:

`WEV-15 Add RabbitMQ integration test`

## Finish workflow

작업이 완료되면 PR을 생성한다.

프로젝트의 다음 스크립트는 현재 브랜치를 push하고 GitHub PR을 생성한다.

```bash
./.github/scripts/finish-branch.sh
```

PR 제목, 본문, 브랜치명 중 하나에는 반드시 `WEV-숫자`가 있어야 한다.
GitHub Actions는 PR마다 Linear 이슈 키와 unit test를 확인한다.

## Merge workflow

PR review와 CI가 끝난 뒤 GitHub에서 merge한다.
Linear GitHub Integration이 연결되어 있으면 PR 상태와 merge 상태가 Linear 이슈에 자동 반영된다.
