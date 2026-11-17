# TEAM-WEIVER GitHub / Linear Workflow

## 원칙

Linear는 작업 지휘판, GitHub는 코드와 PR 원장으로 사용한다.

- Linear Team: `Weiver`
- Linear Issue Key: `WEI-숫자`
- GitHub branch: `type/WEI-숫자-작업-slug`
- GitHub PR: 백엔드 레포의 PR 템플릿 구조를 따른다.

## Linear 이슈 제목 규칙

제목 앞에 말머리를 붙이고, 말머리와 브랜치 type을 맞춘다.

| 말머리 | 브랜치 type | 용도 |
|---|---|---|
| `[FEATURE]` | `feat` | 새 기능, 기능 개선 |
| `[FIX]` | `fix` | 버그 수정 |
| `[CHORE]` | `chore`, `docs`, `test`, `infra` | 유지보수, 설정, 문서, 테스트, 인프라 |

- 예: `[FEATURE] 포트폴리오 PDF 분석 및 면접 연동`, `[FIX] AI DLQ 바인딩을 AI 수신 패턴으로 제한`
- 말머리 뒤에는 한글 한 줄 요약을 쓴다. 이슈 키(`WEI-숫자`)는 제목에 넣지 않는다.
- Linear 라벨(Feature, Bug, Improvement)은 선택이며 말머리를 대체하지 않는다.

## 작업 시작

Linear 이슈가 이미 있으면 해당 이슈 키로 브랜치를 만든다.

```bash
git switch main
git pull --ff-only origin main
git switch -c feat/WEI-15-rabbitmq-integration-test
```

Linear 이슈부터 새로 만들려면 다음 스크립트를 사용한다.

```bash
LINEAR_API_KEY=... ./.github/scripts/start-linear-work.sh "RabbitMQ 통합 테스트" feat
```

## PR 생성

작업 완료 후 커밋하고 다음 스크립트를 실행한다.

```bash
./.github/scripts/finish-branch.sh
```

스크립트는 다음을 처리한다.

- 브랜치명에서 `WEI-숫자` 추출
- `LINEAR_API_KEY`가 있으면 실제 Linear 이슈 존재 여부 검증
- 브랜치 push
- GitHub PR 생성
- `LINEAR_API_KEY`가 있으면 Linear 이슈에 PR 링크 첨부
- `LINEAR_API_KEY`가 있으면 Linear 이슈를 `In Review`로 이동

PR 본문은 `.github/PULL_REQUEST_TEMPLATE.md`에서 읽는다. 브랜치의 이슈 키·Linear 링크와
`Summary`의 작업 요약만 자동으로 채우고 나머지 섹션·체크리스트·P-n 규칙은 그대로 유지한다.
양식을 변경할 때는 템플릿 파일만 수정한다. 이미 열린 PR의 본문은 덮어쓰지 않는다.

## GitHub Actions

PR이 열리면 다음 체크가 실행된다.

- `Weiver AI Pull Request Checks`: `WEI-숫자` 포함 여부와 unit test 확인
- `Linear PR Sync`: 실제 Linear 이슈 존재 여부 확인, PR 링크 첨부, `In Review` 이동

PR이 merge되면 `Linear PR Sync`가 Linear 이슈를 `Done` 상태로 이동해 완료 처리한다.

## 팀 공유 규칙

- GitHub Issue는 기본 작업 관리에 사용하지 않는다.
- PR 제목, 본문, 브랜치명 중 하나에는 반드시 실제 Linear 이슈 키를 넣는다.
- 존재하지 않는 이슈 키를 테스트용으로 쓰지 않는다.
- PR 본문 `Related Issue`에는 Linear 링크를 남긴다.
- 리뷰 코멘트는 P-n룰을 사용한다.
