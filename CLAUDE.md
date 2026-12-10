# CLAUDE.md

이 레포의 공통 에이전트 규칙은 아래 두 파일이 원본이다. 내용을 여기로 복사하지 말고 원본을 수정한다.

@AGENTS.md
@.github/WORKFLOW.md

## Claude Code 작업 규칙 (Git / Linear)

작업 순서는 항상 다음을 따른다. 외부에 영향을 주는 단계(이슈 생성, push, PR, Linear 상태 변경)는
사용자가 요청했을 때만 실행한다.

1. **이슈**: 기존 Linear 이슈가 있으면 그 키(`WEI-숫자`)를 사용한다. 새 이슈가 필요하면
   직접 브랜치를 만들지 말고 스크립트를 쓴다. 제목에는 말머리(`[FEATURE]`, `[FIX]`, `[CHORE]`)를
   붙이고 브랜치 type과 맞춘다(규칙 표는 `.github/WORKFLOW.md`). 세 번째 인자로 영문 slug를 반드시 넘긴다.
   ```bash
   ./.github/scripts/start-linear-work.sh "[FEATURE] 한글 작업 제목" feat rabbitmq-integration-test
   ```
2. **브랜치**: `type/WEI-숫자-영문-slug` (type: feat, fix, chore, docs, test, infra).
   스크립트를 못 쓰는 경우에만 `main`에서 같은 형식으로 직접 만든다.
3. **커밋 메시지**: `type: WEI-숫자 한글 요약` 한 줄. 예:
   - `fix: WEI-13 지원자 분석 경력 null·수상·PDF 상태 계약 보완`
   - `feat: WEI-10 포트폴리오 분석 결과 저장`
   - `chore: WEI-10 docs 폴더 삭제 및 Git 추적 제외`
   요약은 한국어 명사형으로 끝내고 마침표를 붙이지 않는다. 필요하면 빈 줄 뒤에 본문을 쓴다.
4. **PR**: 커밋 후 working tree가 깨끗한 상태에서 스크립트로만 만든다. 제목은 커밋 형식과 맞춘다.
   ```bash
   PR_TITLE="fix: WEI-13 지원자 분석 계약 보완" \
   PR_SUMMARY="경력 null 처리와 수상 이력 필드를 추가했습니다." \
   ./.github/scripts/finish-branch.sh
   ```
   PR 본문은 `.github/PULL_REQUEST_TEMPLATE.md`에서 생성되므로 직접 본문을 쓰지 않는다.

## 브랜치 시작

사용자가 "WEI-숫자 진행해줘"처럼 이슈 키만 알려줘도 아래 절차를 따른다.

- 현재 브랜치가 `claude/`로 시작하면(worktree 자동 생성) 작업 전에
  `git branch -m type/WEI-숫자-영문-slug`로 이름을 바꾼다.
- 이슈 키는 사용자 메시지의 `WEI-숫자`를 쓴다. type이나 영문 slug를 알 수 없으면 사용자에게 묻는다.
- 이미 있는 이슈에는 `start-linear-work.sh`를 쓰지 않는다. worktree에서는 `git switch main`이 막힌다.
- 커밋은 항상 위 커밋 형식(`type: WEI-숫자 한글 요약`)을 따른다.

## 기여자 표기 금지

- 커밋, PR 제목·본문 어디에도 `Co-Authored-By`, `Generated with Claude Code`, Claude·Codex·GPT·Copilot
  서명을 넣지 않는다. 작성자는 로컬 git 사용자(ddcdi)로만 남긴다.
- `.githooks/commit-msg`가 이런 줄을 자동 제거한다. 훅을 우회하는 `--no-verify`를 쓰지 않는다.
- 새로 clone한 경우 한 번 실행: `git config core.hooksPath .githooks`

## 보안

`.env*`, `*.pem`, `*.db`, `mlruns/`, `logs/`, `tests/assets/`의 후보자 PDF는 읽거나 출력하거나 커밋하지 않는다.

`tests/` 바로 아래 `test_*.py`는 CI가 돌리는 단위 테스트라 커밋된다. 로컬 실험·벤치마크·후보자 자료·로컬 전용 테스트는
gitignore된 `tests/` 하위 폴더(`tests/local/`, `tests/benchmarks/` 등)에 둔다.
