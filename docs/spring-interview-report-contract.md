# 면접 평가 완료 메시지 — AI → Spring

수정일: 2026-11-12 · 대상 이벤트: `INTERVIEW_REPORT_COMPLETED`

**평가 결과는 7개 기준의 증거 기반 단일 형식만 사용한다. `evaluation.method`는 없다.**
이벤트 봉투·라우팅·최상위 data 필드는 유지하며 `data.evaluation` 내부만 아래 계약을 사용한다.
구형 평균 점수 판독과 구·신형 분기를 제거한다.

AI 작업 브랜치는 `fix/WEI-10-evaluation-reliability`다. 별도 로컬 Spring 브랜치
`fix/#72-WEI-10-evaluation-scores`에는 이전의 형식 분기가 남아 있어 추가 수정이 필요하다.
이 문서는 Spring 배포가 완료됐다는 의미가 아니다.

## 1. Spring에서 수정할 부분

1. `MatchResultReportService`에서 method 분기와 average_score fallback을 제거한다.
   criteria_summary의 score·assessment_status·rationale만 읽는다.
2. 기술 정확성까지 7개 기준을 처리하고 미산출 score·percentage는 명시적 null로 반환한다.
   미산출 항목은 목록에 남기되 점수 순위·우선순위 요약에서 제외한다.
3. `InterviewFlowService.validateReportCompleted`에서 저장·세션 완료 전에 단일 형식의
   필수 필드, 완료 상태, 7개 기준, 점수/상태, coverage를 검증한다.
4. 구형 결과를 신규 결과로 임의 변환하지 않는다. 기존 세션의 구형 결과는 AI에 평가를
   다시 요청하여 신규 형식을 재수신한 뒤 조회한다. 이 재평가는 LLM 비용이 발생할 수 있다.
5. 프런트는 전체 평균 대신 기준별 점수와 미산출 이유를 표시한다. 이번 계약에는 총점이 없다.

기존 `InterviewReportCompletedData.evaluation`은 Map이고 저장 컬럼은 JSONB이므로
저장 공간을 재사용할 수 있다. 수신·조회 코드까지 자동으로 호환되는 것은 아니다.
이번 점수 계약 변경 자체에는 Spring 추가 DDL이 없다.

## 2. 메시지 봉투와 전송 경로

| 항목 | 값·규칙 |
|---|---|
| 발행 방향 | AI → Spring |
| exchange | `domain.events` |
| routing key | `interview.report.completed` |
| Spring binding | `#.completed` |
| content type / 인코딩 | `application/json` / UTF-8 |
| delivery mode | persistent, `2` |
| event_type | `INTERVIEW_REPORT_COMPLETED` |
| event_id | 발행 시 새로 생성하는 메시지 ID |
| correlation_id | 이 결과를 요청한 INTERVIEW_REPORT_REQUESTED.event_id |
| occurred_at | 시간대가 포함된 ISO 8601, AI 발행은 UTC |
| version | 문자열 `"1.0"` 유지 |

봉투 version은 공통 이벤트 계약이다. evaluation_version은 모델·프롬프트·채점 정책 및
checkpoint 식별에 쓰는 메타데이터다. 결과를 다른 구조로 분기하는 용도로 사용하지 않는다.

## 3. 최상위 data

| 필드 | 타입 | 설명 |
|---|---|---|
| applicant_id | integer | 지원자 내부 ID |
| interview_session_id | string | Spring이 UUID로 읽는 면접 세션 ID |
| applicant_name | string | 지원자 이름 |
| skill_tags | string[] | 분석 결과의 기술 태그 |
| user_provided_tags | string[] | 지원자가 제시한 기술 태그 |
| evaluation | object | 아래 단일 평가 결과 |
| extracted_culturefit | object | 기존 컬처핏 10개 가치 점수 |
| culture_axis | object | 기존 x_axis, y_axis 숫자 좌표 |

컬처핏 키는 자기방향·자극·쾌락·성취·권력·안전·순응·전통·호의·보편주의다.
기술 평가 기준 점수와 합산하지 않는다.

## 4. evaluation

| 필드 | 타입·값 | 의미 |
|---|---|---|
| evaluation_version | string | 현재 `2026-11-12.1-evidence-boundaries-luna` |
| input_sha256 | 64자리 hex string | 전사문·참고 문맥·질문 계획·평가 버전을 반영한 입력 fingerprint |
| turn_count | integer ≥ 1 | 기술 면접 답변 턴 수. 컬처 턴 제외 |
| status | 완료 메시지는 `"complete"` | 평가 작업의 실행 완료 여부 |
| overall_score | null | 총점을 산출하지 않음 |
| criteria_summary | object | 아래 7개 기준을 모두 포함한 최종 평가 |
| blocks | object[] | 질문 블록별 관찰 결과 |
| evidence | object[] | 원문 근거 원장 |
| measurement_coverage | object | 기준별 관찰 기회·근거 개수 |
| coverage | object | 평가 작업의 성공·실패 개수 |
| assessment_error_type | 완료 메시지는 null | 최종 평가 실행 오류 종류 |

method, average_score, scores_per_turn은 사용하지 않는다. 점수는 질문별 평균이 아니다.
가중치·총점·지원자 순위 계산은 이번 계약에 없다.

### 4.1 criteria_summary

| 키 | 의미 | Spring 표시명 |
|---|---|---|
| consistency | 일관성 | 일관성 |
| logic | 논리성 | 논리성 |
| adaptability | 적응성 | 대처능력 |
| problem_solving | 문제 해결력 | 문제해결력 |
| collaboration | 협업 | 협업 및 팀워크 |
| learning | 학습·성장 | 성장가능성 |
| technical_accuracy | 기술 정답·개념 정확성 | 기술 정확성 |

technical_accuracy는 problem_solving을 대체하지 않는다. 기술·포트폴리오 질문의
답변에서 관찰한 근거를 합쳐 평가하며 포트폴리오 전체의 점수를 매기지 않는다.

각 기준에는 다음 필드가 들어간다.

| 필드 | 타입 | 의미 |
|---|---|---|
| criterion | string | 외부 객체 키와 동일한 기준 키 |
| assessment_status | enum | 아래 상태표 |
| score | integer 1~5 또는 null | scored인 경우에만 숫자 |
| rationale | string | 점수 또는 미산출 이유 |
| evidence_ids | string[] | 해당 기준의 주근거 ID |
| context_evidence_ids | string[] | 다른 기준 등에서 가져온 보조 문맥 ID |
| measurement_scope | string | 이번에 관찰한 주제·상황의 범위 |
| limitations | string[] | 판단의 한계 |

### 4.2 상태와 null

| assessment_status | 의미 | score / Spring percentage |
|---|---|---|
| scored | 관찰한 수행을 기준에 대조해 수준 판단 가능 | 정수 1~5 / 20~100 |
| not_observed | 직접 기회도 구체 근거도 관찰되지 않음 | null / null |
| insufficient_evidence | 관찰 기록은 있으나 수준 판정 근거 부족 | null / null |
| insufficient_input | 답변 입력 누락 등으로 관찰 불가 | null / null |
| reference_required | 사실·버전 등의 판단에 추가 기준 확인 필요 | null / null |

null은 낮은 역량이나 실행 실패를 뜻하지 않는다. 0·빈 문자열·중간 점수로 대체하지 않는다.
직접 기술 질문에 “모르겠습니다”라고 답한 수행과 녹취·입력 누락은 구분한다.

### 4.3 근거와 coverage

각 evidence 항목에는 id, turn_id, sequence, question_code, criterion, quote, start, end,
observation, episode, actor, scope, polarity, relation, related, origin, status,
related_evidence_ids가 들어간다.

- id는 ev_0001처럼 해당 보고서 안에서만 유효하다. 전역 DB ID가 아니다.
- turn_id는 기술 전사문에서 1부터 매긴 ID, sequence는 원본 질문 순번이다.
- quote는 해당 답변의 연속 원문 인용이며 포트폴리오 전문이 아니다.
- start/end는 답변 문자열의 Python Unicode code point 기준이다. 0부터 시작하고 끝은 제외한다.
  UTF-8 byte 위치나 Java/JavaScript UTF-16 인덱스와 혼용하지 않는다.
- actor는 self/team/unclear/not_applicable이다. 팀 성과를 본인 성과로 간주하지 않는다.
- origin은 turn_observation/comparison_anchor다. 비교 앵커를 독립 수행 근거로 세지 않는다.
- relation은 add/compares/duplicate/clarifies/supersedes/retracts다.
- 근거 status는 active/duplicate/superseded/retracted다.

blocks에는 block_id, turn_ids, status, observations, error_type이 있다.
관찰은 턴별 7개 checks로 구성되며 질문 기회·신호·이유·근거를 기록한다.
coverage.expected는 관찰 블록 수 + 최종 평가 1개다. 점수를 받은 기준 수가 아니다.
완료 결과는 succeeded=expected, failed=0이다. 7개 모두 미관측이어도 실행은 완료일 수 있다.

measurement_coverage에는 기준별 reviewed_turns, direct_opportunities,
spontaneous_observations, weak_responses, active_evidence, distinct_episodes,
missing_inputs가 있다. 이 수치를 확신도 확률이나 별도 점수로 해석하지 않는다.

## 5. 기준 항목 발췌 예시

아래는 criteria_summary 중 두 항목만 발췌한 합성 예시다.
실제 완료 결과에는 7개 기준과 4절의 전체 필드가 포함된다.

```json
{
  "technical_accuracy": {
    "criterion": "technical_accuracy",
    "assessment_status": "scored",
    "score": 4,
    "rationale": "cache-aside의 핵심 동작과 최신성 보장 한계를 설명했다.",
    "evidence_ids": ["ev_0007"],
    "context_evidence_ids": [],
    "measurement_scope": "캐시 동작과 최신성 조건에 관한 답변",
    "limitations": ["구체적인 검증 절차는 추가 확인이 필요하다."]
  },
  "collaboration": {
    "criterion": "collaboration",
    "assessment_status": "not_observed",
    "score": null,
    "rationale": "구체적인 협업 행동을 관찰하지 못했다.",
    "evidence_ids": [],
    "context_evidence_ids": [],
    "measurement_scope": "이번 기술 면접의 답변",
    "limitations": ["이번 면접만으로 협업 역량을 판단할 수 없다."]
  }
}
```

## 6. Spring 저장과 HTTP 조회

수신은 InterviewReportCompletedHandler → InterviewFlowService → 세션별
DetailAnalysisReport.skill_analysis JSONB upsert → REPORT_COMPLETED 순서다.
반드시 검증을 저장·세션 완료보다 먼저 수행한다. 검증 항목은 다음과 같다.

- status=complete, overall_score=null, assessment_error_type=null.
- 필수 단일 구조·7개 기준과 criterion/객체 키 일치.
- scored이면 정수 1~5, 나머지 허용 상태이면 score=null.
- coverage.failed=0, succeeded=expected. expected는 블록 수+1.
- 구형 평균 점수 구조와 method 포함 결과는 완료 결과로 수용하지 않는다.

GET /api/job-postings/{jdId}/applicants/{applicantPublicId}/reports/skill-fit의 항목은 다음과 같다.

```json
{
  "name": "협업 및 팀워크",
  "percentage": null,
  "score": null,
  "assessmentStatus": "not_observed",
  "rationale": "구체적인 협업 행동을 관찰하지 못했다."
}
```

MQ는 assessment_status, HTTP DTO는 assessmentStatus다. 전역 NON_NULL 직렬화 설정이
있어도 score·percentage의 명시적 null은 유지한다. 요약 DTO에 원문 원장을 자동 확장하지 않는다.
숫자가 있으면 percentage=round(score/5×100)이다. 채용 적합 확률이나 matchingRate가 아니다.
요약 문구는 “기준별 평가 결과”로 표시한다. 미산출을 0점 막대·레이더로 바꾸지 않는다.

## 7. 재전송과 기존 데이터 전환

AI는 평가 완료 검증 → DB commit → 완료 이벤트 발행 순서를 유지한다.
partial/failed는 checkpoint를 남기며 완료 이벤트를 발행하지 않는다.
유효한 미관측은 실행 오류가 아니며 재시도 사유가 아니다.

이미 완료된 단일 형식 보고서는 그대로 재발행한다. event_id가 달라질 수 있으므로
업무 식별자는 interview_session_id이며 applicant_id가 세션 소유자와 일치해야 한다.
같은 세션의 논리적 결과는 같은 행에 upsert한다.

구형 6기준 보고서와 과거 method 포함 보고서는 완료 캐시로 재사용하지 않는다.
이 세션에 INTERVIEW_REPORT_REQUESTED가 다시 오면 저장된 전사문을 재평가하고 같은 AI
보고서 행을 갱신한 후 Spring에 발행한다. 저장된 원문은 변경하지 않으며 PDF를 재분석하지 않는다.
전사문·프로필 등의 필수 입력이 없으면 정상 완료로 위장하지 않고 기존 실패/재시도 흐름을 따른다.

기존 구형 보고서를 일괄 삭제하거나 자동 재평가하는 작업은 추가하지 않았다.
Spring에 구형 JSONB가 남아 있으면 신규 형식 재수신 전까지 점수 조회 대상으로 사용하지 않는다.
과거 필드에 새 이름만 붙여 변환하면 관찰 근거와 7개 기준을 복원할 수 없으므로 허용하지 않는다.

commit 후 발행은 outbox의 원자적 전달 보장과 다르다. 요청 재처리로 재발행하며,
재시도 횟수·DLQ·새 실패 이벤트는 이번 변경에서 추가하지 않는다.

## 8. 적용 순서와 검증 범위

1. Spring 수신·조회와 프런트를 단일 7기준·null 계약으로 수정한다.
2. 기존 결과 중 신규 형식으로 다시 만들 대상과 재요청 순서를 정한다.
3. AI worker 시작 전에 20261106_evaluation_reliability.sql의 JSONB 3개 컬럼을 적용한다.
4. 새 계약의 AI를 배포하고 격리 환경에서 MQ→Spring DB→HTTP를 확인한다.
5. 기존 세션의 재요청은 유료 재평가일 수 있으므로 자동 전체 재발행으로 전환하지 않는다.

AI의 결정적 회귀 테스트는 method 없는 생성·검증·HTTP·MQ 발행, 구형 결과 거부·재생성,
성공 결과 재사용과 재시도, 미관측 null을 확인한다. 이번 계약 정리에서 모델·루브릭·프롬프트는
변경하지 않으며 유료 LLM 호출·운영 배포·일괄 데이터 변경도 하지 않는다.

이전 Java 21 테스트와 PostgreSQL JSONB 검증은 당시 method 분기가 있는 소비자 구현의 기록이다.
현재 단일 계약으로 Spring을 다시 수정한 뒤 재검증해야 한다. 운영 MQ 왕복·전체 외부 HTTP·
프런트 표시·EC2 배포는 이번 AI 변경만으로 검증되지 않는다.

## 9. 코드 근거

AI: models/assessment.py, models/schemas.py, modules/evaluation_state.py,
modules/evidence.py, mq/handlers/dispatcher.py, models/event_queue.py, mq/producer.py.

Spring 수정 대상: InterviewFlowService, MatchResultReportService,
CompetencyDetailDTO, SkillFitSummaryDTO. 새 단일 계약의 Spring 변경은 이 AI PR에 포함하지 않는다.

평가 원리와 점수 경계는 [증거 기반 평가](evidence-based-evaluation.md),
[점수 경계와 출처](evaluation-score-boundaries.md)를 참고한다.
