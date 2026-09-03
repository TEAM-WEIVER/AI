# Git Workflow

## Issue workflow

코드 변경 작업은 Linear Issue 단위로 진행한다.

Linear 팀은 `Weiver`, 이슈 키는 `WEI-숫자` 형식을 사용한다.
GitHub Issue는 외부 리포트나 Linear 이전 작업을 임시 기록할 때만 사용한다.

브랜치명은 Linear 이슈 키를 포함한다.

예:
- `feat/WEI-15-rabbitmq-integration-test`
- `fix/WEI-16-spark-ai-event-timeout`

새 작업을 시작할 때 Linear 이슈가 없으면 먼저 생성한다.

```bash
LINEAR_API_KEY=... ./.github/scripts/start-linear-work.sh "RabbitMQ 통합 테스트" feat
```

## Commit

커밋 메시지나 PR 본문에는 Linear 이슈 키를 포함한다.

예:

`WEI-15 Add RabbitMQ integration test`

## Finish workflow

작업이 완료되면 PR을 생성한다.

프로젝트의 다음 스크립트는 현재 브랜치를 push하고 GitHub PR을 생성한다.

```bash
./.github/scripts/finish-branch.sh
```

PR 제목, 본문, 브랜치명 중 하나에는 반드시 `WEI-숫자`가 있어야 한다.
GitHub Actions는 PR마다 Linear 이슈 키, 실제 Linear 이슈 존재 여부, unit test를 확인한다.

## Merge workflow

PR review와 CI가 끝난 뒤 GitHub에서 merge한다.
`Linear PR Sync` workflow가 PR 생성/수정 시 Linear 이슈를 `In Review`로 이동하고, PR merge 시 Linear 이슈를 완료 처리한다.

## Required secrets

GitHub repository secret에 다음 값을 등록한다.

- `LINEAR_API_KEY`: Linear API key. `Weiver` 팀 이슈 read/write 권한이 필요하다.

로컬에서 스크립트로 Linear까지 동기화하려면 같은 값을 환경변수로 설정한다.
