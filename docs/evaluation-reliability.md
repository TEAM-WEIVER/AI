# 면접 평가 결과와 재시도 (WEI-10)

현재 평가 정책은 [증거 기반 평가](evidence-based-evaluation.md)를 따른다.
블록별 원문 근거를 기록하고 종료 후 7개 기준을 종합 평가하며, 미관측 기준은 null이다.
턴별 점수 배열과 구형 6개 기준 결과의 호환 판독은 제거했다.
`method` 필드 없이 단일 형식만 저장·발행하며, 결과를 일괄 재평가하지 않는다.

## 배포 순서

아래는 AI DB의 선행 변경 절차다. 신규 평가 메시지를 발행하기 전에는
단일 7기준 결과를 읽는 Spring과 null을 표시하는 프런트엔드를 먼저 준비한다.
현재 계약과 전체 적용 순서는 [Spring 메시지 계약](spring-interview-report-contract.md)을 따른다.

1. `20261102_portfolio_interview_context.sql`까지 적용된 AI DB를 백업한다.
2. `db/migrations/20261106_evaluation_reliability.sql`을 적용한다.
3. 이 변경을 포함한 AI worker를 시작한다.

새 nullable JSONB 컬럼은 `interview_transcripts.culture_result`,
`interview_transcripts.evaluation_progress`, `interview_reports.culture_result`다.
마이그레이션은 재실행할 수 있고 기존 행은 NULL을 유지한다. 코드 롤백 시
컬럼을 즉시 삭제할 필요는 없다. NULL 문화 결과는 해당 세션 답변으로 보충한다.
신규 형식의 정상 보고서는 그대로 재사용한다. 구형 결과가 있는 세션에 다시 평가 요청이 오면
저장된 답변으로 재평가해 같은 보고서 행을 갱신한다. 과거 `method` 포함 결과도 재사용하지 않는다.

## 실패와 재시도

- 각 결과는 점수 범위·유한성·비어 있지 않은 근거를 검증한다.
  새 정책에서는 유효한 미관측·근거 부족도 성공 결과이며, 실패한 블록/최종 평가만 재시도한다.
- 일부 실패는 `partial`, 전부 실패는 `failed`이며 `overall_score`는 NULL이다.
  `blocks`에는 블록 ID·턴 ID·관찰·상태·오류 종류를 저장한다. 성공한 원문 근거에는
  턴 ID·원래 sequence·질문 코드·인용 위치를 함께 남긴다.
- 불완전한 결과는 보고서 완료로 저장하거나 발행하지 않는다. 입력 SHA-256,
  성공/실패 결과와 키워드를 transcript의 checkpoint에 먼저 commit한 뒤
  일시적 실패를 반환한다. 기존 consumer의 최대 3회 재시도 후 DLQ 흐름을 쓴다.
- 동일 입력의 성공 항목만 재사용한다. 답변·프로젝트·고정 지원서·평가 버전이
  달라지면 checkpoint를 재사용하지 않는다. 새 정책은 질문별 평가 계획도 포함한다. 모델·프롬프트·채점 정책 변경 시
  `modules/evaluation_state.py`의 `EVALUATION_VERSION`도 갱신한다.
- 기술 평가가 끝나고 구 세션의 문화 분석만 실패해도 기술 checkpoint를 보존한다.
  프로세스가 평가 도중 commit 전에 종료되면 그 실행의 미저장 작업은 재호출될 수 있다.
- REST `/worker/evaluate_interview`는 불완전한 평가에 HTTP 503을 반환한다.
  REST 경로에는 세션 checkpoint가 없으므로 요청 간 부분 결과를 재사용하지 않는다.

## 세션과 동시 처리

문화 평가 원본은 transcript와 report에 세션별로 저장한다. 사용자 최신 문화
임베딩은 매칭용이며 과거 면접 보고서에 사용하지 않는다. 동일 transcript의
재전송은 기존 문화/임베딩 계산을 반복하지 않는다.

평가 후 입력 확인부터 저장까지, transcript 수정의 최종 쓰기도 같은 행 잠금으로
직렬화한다. 잠금은 `run_db_task`로 event loop 밖에서 획득하고 5초 대기 제한을
적용한다. 외부 모델 호출 중에는 행 잠금을 보유하지 않는다. 평가 도중 답변이
바뀌면 결과를 버리고 재시도한다. 보고서가 저장된 세션은 평가 형식과 무관하게 동일 답변 재전송만
허용하고 답변 변경을 거부한다. 새 답변으로 면접하려면 새 세션을 사용한다.

완료 결과는 DB commit 후 발행한다. 발행만 실패하면 저장된 결과를 다시 발행한다.
기존 이벤트 이름과 최상위 필드는 유지하며 evaluation 내부는 단일 7기준 계약을 사용한다.
서버의 `Map<String, Object>` 저장 공간은 재사용할 수 있으나 수신·조회 코드 수정은 필요하다.
구형 결과의 `average_score` fallback과 `method` 분기는 두지 않는다.

## 검증 범위

로컬 회귀·재현 스크립트와 HTML 보고서는 기존 방침에 따라 ignored `tests/` 아래
보관한다. 이번 검증은 실제 DSPy prompt formatter, 격리 PostgreSQL 16.14,
합성 답변과 fake provider를 사용한다. 유료 모델 품질이나 운영 PostgreSQL 18의
배포 결과를 보장하는 검증은 아니다. 실제 RabbitMQ/서버 전체 연동 재실행은 별도다.
