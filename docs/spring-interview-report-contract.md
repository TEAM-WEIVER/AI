# 면접 평가 완료 메시지 변경 안내 — AI → Spring

작성일: 2026-11-11 · 대상 이벤트: `INTERVIEW_REPORT_COMPLETED`

**변경된 부분은 `data.evaluation` 내부 평가 계약과 Spring의 스킬핏 조회 응답이다.**
이벤트 이름·라우팅·봉투·최상위 `data` 필드는 유지한다. 기존 보고서도 재발행될 수 있어
Spring은 과거 6개 기준 형식과 신규 7개 기준 형식을 함께 읽어야 한다.

이 문서는 현재 로컬 구현 기준이다. AI 작업 브랜치는 `fix/WEI-10-evaluation-reliability`,
Spring 변경 브랜치는 `fix/#72-WEI-10-evaluation-scores`다. 커밋·운영 배포 완료를 뜻하지 않는다.

## 1. 이전과 달라진 점

| 항목 | 과거 보고서 | 신규 보고서 |
|---|---|---|
| 평가 방식 | 턴별 점수의 평균 | 원문 증거 기록 후 세션 전체를 기준별로 평가 |
| 형식 구분 | `method` 필드 없음 | `method: "evidence_then_session"` |
| 기준별 점수 | `average_score`, 소수 가능 | `score`, 정수 1~5 또는 `null` |
| 기준별 상태 | 없음 | `assessment_status` |
| 기준별 이유 | `rationales` 배열 | `rationale` 문자열 |
| 평가 기준 | 기존 6개 | 기존 6개 + `technical_accuracy` |
| 미관측 | 명시적 미관측 구분 없음 | 0점 대신 `null`과 미산출 사유 |
| 전체 점수 | `overall_score` 숫자 | 필드를 유지하되 항상 `null` |
| 근거 | 턴별 인용 등 | 보고서 내부 근거 ID·인용·위치·정정 관계 |

신규 점수를 `average_score`나 `scores_per_turn`으로 바꿔 전달하지 않는다.
새 점수는 질문별 점수의 평균이 아니다. 총점·가중치·지원자 순위 계산은 이번 계약에 없다.

## 2. 변경하지 않은 메시지 봉투와 전송 경로

| 항목 | 값·규칙 |
|---|---|
| 발행 방향 | AI → Spring |
| exchange | `domain.events` |
| routing key | `interview.report.completed` |
| Spring binding | `#.completed` |
| content type / 인코딩 | `application/json` / UTF-8 |
| delivery mode | persistent, `2` |
| `event_type` | `INTERVIEW_REPORT_COMPLETED` |
| `event_id` | 발행 시 새로 생성하는 메시지 ID |
| `correlation_id` | 이 결과를 요청한 `INTERVIEW_REPORT_REQUESTED.event_id` |
| `occurred_at` | 시간대가 포함된 ISO 8601, AI 발행은 UTC |
| `version` | **문자열 `"1.0"` 유지** |
| `data` | 아래 필드가 들어가는 객체 |

**평가 내부 형식 변경을 이유로 봉투 `version`을 `"2.0"`으로 바꾸면 안 된다.**
현재 Spring `EventEnvelopeValidator`는 `"1.0"`만 허용한다.
`evaluation.method`는 평가 결과의 구조를, `evaluation.evaluation_version`은
모델·프롬프트·채점 정책의 버전을 구분한다. 봉투 버전과 역할이 다르다.

## 3. 최상위 data — 필드명과 타입 유지

| 필드 | 타입 | 설명 |
|---|---|---|
| `applicant_id` | integer | 지원자 내부 ID |
| `interview_session_id` | string | Spring이 UUID로 읽는 면접 세션 ID |
| `applicant_name` | string | 지원자 이름 |
| `skill_tags` | string[] | 분석 결과의 기술 태그 |
| `user_provided_tags` | string[] | 지원자가 제시한 기술 태그 |
| `evaluation` | object | 변경된 평가 결과. 아래 4절 |
| `extracted_culturefit` | object | 기존 컬처핏 10개 가치 점수 |
| `culture_axis` | object | 기존 `x_axis`, `y_axis` 숫자 좌표 |

컬처핏 키는 `자기방향`, `자극`, `쾌락`, `성취`, `권력`, `안전`, `순응`, `전통`,
`호의`, `보편주의`다. 기술 평가 기준 점수와 합산하지 않는다.

## 4. 신규 evaluation

| 필드 | 타입·값 | 의미 |
|---|---|---|
| `method` | `"evidence_then_session"` | 신규 평가 구조 식별자 |
| `evaluation_version` | string | 현재 `2026-11-11.2-evidence-boundaries-luna` |
| `input_sha256` | 64자리 hex string | 전사문·참고 문맥·질문 계획·평가 버전을 반영한 입력 fingerprint. PDF 파일 해시가 아님 |
| `turn_count` | integer ≥ 1 | 기술 면접 답변 턴 수. 컬처 턴 포함 전체 질문 수가 아님 |
| `status` | 완료 메시지는 `"complete"` | 평가 작업의 실행 완료 여부 |
| `overall_score` | `null` | 총점을 산출하지 않음 |
| `criteria_summary` | object | 아래 7개 키를 모두 포함한 기준별 최종 평가 |
| `blocks` | object[] | 질문 블록별 관찰 결과 |
| `evidence` | object[] | 원문 근거 원장 |
| `measurement_coverage` | object | 기준별 관찰 기회·근거 개수 |
| `coverage` | object | 평가 작업의 성공·실패 개수 |
| `assessment_error_type` | 완료 메시지는 `null` | 최종 평가 실행 오류 종류 |

### 4.1 criteria_summary의 7개 키

| 키 | 의미 | 현재 Spring 표시명 |
|---|---|---|
| `consistency` | 일관성 | 일관성 |
| `logic` | 논리성 | 논리성 |
| `adaptability` | 적응성 | 대처능력 |
| `problem_solving` | 문제 해결력 | 문제해결력 |
| `collaboration` | 협업 | 협업 및 팀워크 |
| `learning` | 학습·성장 | 성장가능성 |
| `technical_accuracy` | 기술 정답·개념 정확성 | 기술 정확성 |

`technical_accuracy`는 `problem_solving`을 대체하지 않는다.
JSON 객체 순서나 한국어 표시명을 데이터 식별자로 사용하지 않는다.
기술 질문·포트폴리오 질문의 답변에서 관찰한 근거를 합쳐 평가하며, 포트폴리오 전체의 점수를 매기지 않는다.

각 기준에 다음 필드가 들어간다.

| 필드 | 타입 | 의미 |
|---|---|---|
| `criterion` | string | 외부 객체 키와 동일한 기준 키 |
| `assessment_status` | enum | 아래 상태표 |
| `score` | integer 1~5 또는 `null` | `scored`인 경우에만 숫자 |
| `rationale` | string | 점수 또는 미산출 이유 |
| `evidence_ids` | string[] | 해당 기준의 주근거 ID |
| `context_evidence_ids` | string[] | 다른 기준 등에서 가져온 보조 문맥 ID |
| `measurement_scope` | string | 이번에 관찰한 주제·상황의 범위 |
| `limitations` | string[] | 이번 판단의 한계 |

### 4.2 상태와 null 규칙

| assessment_status | 의미 | score / Spring percentage |
|---|---|---|
| `scored` | 관찰한 수행을 기준에 대조해 수준 판단 가능 | 정수 1~5 / 20~100 |
| `not_observed` | 직접 기회도 구체 근거도 관찰되지 않음 | `null` / `null` |
| `insufficient_evidence` | 관찰 기록은 있으나 수준 판정 근거 부족 | `null` / `null` |
| `insufficient_input` | 답변 입력 누락 등으로 관찰 불가 | `null` / `null` |
| `reference_required` | 사실·버전 등의 판단에 추가 기준 확인 필요 | `null` / `null` |

`null`은 낮은 역량이나 실행 실패를 뜻하지 않는다. `0`, 빈 문자열, 중간 점수로 대체하지 않는다.
직접 기술 질문에 “모르겠습니다”라고 답한 수행과 녹취·입력 누락은 구분한다.
미산출 항목도 목록에는 남기고 점수 순위·우선순위 요약에서 제외한다.
수준이 확인되지 않은 항목으로 임의의 전체 평균을 만들지 않는다.

### 4.3 근거와 coverage

`evidence`의 각 항목에는 `id`, `turn_id`, `sequence`, `question_code`, `criterion`,
`quote`, `start`, `end`, `observation`, `episode`, `actor`, `scope`, `polarity`,
`relation`, `related`, `origin`, `status`, `related_evidence_ids`가 들어간다.

- `id`: `ev_0001`처럼 **해당 보고서 안에서만** 유효하다. 전역 DB ID가 아니다.
- `turn_id`: 기술 전사문에서 1부터 매긴 ID. `sequence`는 원본 질문 순번이다.
- `quote`: 해당 답변의 연속 원문 인용이다. 포트폴리오 전문이 아니다.
- `start`, `end`: 해당 답변 문자열의 **Python Unicode code point 기준**, 0부터 시작하고 끝은 제외한다.
  UTF-8 byte 위치나 Java/JavaScript UTF-16 인덱스와 혼용하지 않는다. 이모지가 있으면 특히 다를 수 있다.
- `actor`: `self`, `team`, `unclear`, `not_applicable`. 팀 성과를 본인 성과로 간주하지 않는다.
- `origin`: `turn_observation` 또는 `comparison_anchor`. 비교 앵커를 독립 수행 근거로 세지 않는다.
- `relation`: `add`, `compares`, `duplicate`, `clarifies`, `supersedes`, `retracts`.
- 근거 `status`: `active`, `duplicate`, `superseded`, `retracted`.
  `scored.evidence_ids`는 해당 기준의 활성 주근거를 참조한다.

`blocks[]`에는 `block_id`, `turn_ids`, `status`, `observations`, `error_type`이 있다.
관찰은 턴별 7개 `checks`로 구성되며, 질문 기회·신호·이유·근거를 기록한다.

`coverage.expected`는 **관찰 블록 수 + 최종 평가 작업 1개**다. 점수를 받은 기준 개수가 아니다.
완료 결과는 `succeeded == expected`, `failed == 0`이다. 예를 들어 3턴을 1블록으로 평가하면
`expected=2`일 수 있다. 점수가 있는 기준이 5개여도 나머지 2개가 유효한 미관측이면 실행은 완료다.

`measurement_coverage`의 각 기준에는 `reviewed_turns`, `direct_opportunities`,
`spontaneous_observations`, `weak_responses`, `active_evidence`, `distinct_episodes`,
`missing_inputs`가 있다. 이 개수들을 확신도 확률이나 별도 점수로 해석하지 않는다.

## 5. 메시지 내부 발췌 예시

다음은 `data.evaluation.criteria_summary`의 **두 항목만 발췌한 설명용 예시**다.
완료 메시지 전체 예시는 함께 제공한 `interview-report-completed.sample.json`을 사용한다.
실제 전송에는 7개 기준과 앞 절의 전체 필드가 포함된다.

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

발췌 예시의 인용 ID·문구는 설명용이다. 전체 예시는 실제 Luna 합성 답변 결과를
유지하고, 최상위 이름·지원자 ID·세션 ID·태그·컬처 값은 문서용 합성 값으로 채웠다.
실제 지원자 데이터가 아니며 LLM을 추가 호출하지 않았다.

## 6. Spring 수신·저장·조회 처리

```text
INTERVIEW_REPORT_COMPLETED
  → InterviewReportCompletedHandler
  → InterviewFlowService.handleReportCompleted
  → 세션·지원자 확인, 세션별 DetailAnalysisReport upsert
  → evaluation 전체를 skill_analysis JSONB에 보존
  → REPORT_COMPLETED

GET /api/job-postings/{jdId}/applicants/{applicantPublicId}/reports/skill-fit
  → MatchResultReportService
  → 형식 판독과 기준별 score·status 검증
  → SkillFitSummaryDTO.aiSkillAnalysis
```

기존 `InterviewReportCompletedData.evaluation`은 `Map<String, Object>`여서 최상위 DTO나
Spring DB 스키마를 바꿀 필요는 없다. **Map에 저장된다는 사실만으로 조회 호환이 되는 것은 아니다.**
과거 `average_score`만 읽는 Spring 조회 코드는 새 결과를 표시하지 못하므로 함께 수정해야 한다.

현재 수정한 조회 형식 판독은 다음과 같다.

| 저장된 형식 | 현재 조회 동작 |
|---|---|
| method 없음 + 정상 legacy 필드 | `average_score` 사용, 4.5 같은 소수 유지 |
| method=`evidence_then_session` | `score`·`assessment_status` 사용 |
| 알 수 없는 method 또는 명시적 `null` method | 잘못된 결과로 처리 |
| method 없이 신규 `score`·`assessment_status`가 섞임 | legacy로 대체하지 않고 오류 처리 |
| 신규 scored의 누락·0·범위 초과·소수·문자열 점수 | 잘못된 결과로 처리 |
| 신규 미산출 상태에 숫자 점수 포함 | 잘못된 결과로 처리 |

위 표는 **조회 시 검증**이다. 현재 Spring 수신·저장 경로가 아래 조건을 전부 검사한다는 뜻은 아니다.

### 조회 응답 — 메시지와 필드명이 다르다

```json
{
  "name": "협업 및 팀워크",
  "percentage": null,
  "score": null,
  "assessmentStatus": "not_observed",
  "rationale": "구체적인 협업 행동을 관찰하지 못했다."
}
```

RabbitMQ는 `assessment_status`, HTTP 조회 DTO는 `assessmentStatus`다.
HTTP 항목에는 `name`, `percentage`, `score`, `assessmentStatus`, `rationale`가 있다.
Spring은 전역 NON_NULL 직렬화 설정이 있더라도 이 항목의 `null` 필드를 유지하도록 처리했다.
단, `evidence_ids`, `measurement_scope`, `limitations` 등은 이 요약 DTO에 노출하지 않는다.

숫자가 있는 경우 `percentage = round(score / 5 × 100)`이다. 4점은 80%다.
**이 값은 기준별 점수의 환산값이며 채용 적합 확률이나 전체 `matchingRate`가 아니다.**
현재 요약 문구의 “일치합니다”는 오해할 여지가 있어 “평가 결과”로 바꾸는 개선을 권장한다.

과거 보고서에는 기술 정확성이 없을 수 있다. 이를 새 7번째 0점으로 채우거나 과거 점수를
몰래 재평가하지 않는다. 신규 보고서는 미관측 항목까지 7개를 유지한다.

## 7. 완료·재전송과 실패의 의미

AI는 신규 평가를 완료 검증한 뒤 DB에 commit하고 완료 이벤트를 발행한다.
블록/최종 평가가 `partial`·`failed`이면 checkpoint를 남기며 **완료 이벤트를 발행하지 않는다**.
유효한 `not_observed` 등은 실행 오류가 아니므로 이를 이유로 평가를 재시도하지 않는다.

이미 완료된 보고서는 재사용할 수 있고, 과거 정상 보고서가 과거 형식 그대로 재발행될 수 있다.
같은 세션 결과의 재발행에도 새 `event_id`가 생길 수 있다. 업무 기준은 `interview_session_id`이며
`applicant_id`가 세션 소유자와 일치해야 한다. Spring은 같은 세션 행을 갱신한다.
`event_id`가 다르다는 이유로 별도 면접 보고서를 만들지 않는다.

commit 후 발행 구조는 outbox의 원자적 전달 보장과 같지 않다. 요청 재처리에 따른 재발행 경로를
유지하며, 새 outbox·재시도 횟수·DLQ 재처리 정책은 이 문서에서 도입하지 않는다.

## 8. 재검토 결과와 추가 개선 사항

아래는 **권고안**이며 이번 문서화 작업에서 production 동작을 추가 변경하지 않았다.

| 우선순위 | 현재 확인한 사항 | 개선 방향 |
|---|---|---|
| 배포 전 권고 | Spring 저장 시 evaluation은 null 여부만 검사한다. partial·빈 기준도 저장 후 세션 완료로 바뀔 수 있음 | 저장·세션 완료 전 method별 필수 필드, 신규 status=complete, 7개 키, 점수/상태, coverage를 검증. 신규 미관측 7개 모두는 허용 |
| 배포 전 확인 | 신규 조회는 알 수 없는 method를 거절하지만 AI의 legacy 완료 판독은 method가 다르면 legacy 검사로 진행 | 양쪽의 형식 판독을 일치시키고 unknown method가 완성된 legacy 모양을 가진 경우의 계약 테스트 추가 |
| 배포 전 확인 | 새 Spring 코드와 프런트가 배포되어 있어야 7개 기준과 null을 표시 가능 | 기존/신규 혼재를 지원하는 Spring·프런트를 먼저 준비하고 AI 신규 발행을 전환 |
| 표시 개선 | percentage와 matchingRate가 함께 있고 요약 문구가 “일치”라고 표현 | “기준별 평가 점수”로 표시. null은 “미관측/판정 보류”와 사유 표시, 0점 막대·레이더로 치환하지 않음 |
| 후속 계약 개선 | HTTP 요약 항목은 한국어 name만 있고 안정적인 criterion 키가 없음 | 클라이언트 식별이 필요하면 criterion 추가를 별도 합의. 현재 메시지에는 이미 기준 키가 있음 |
| 후속 표시 개선 | 요약 DTO는 measurement_scope·limitations를 생략 | 관찰 범위를 보여줘야 하는 화면이라면 해당 필드 추가를 별도 합의 |
| 운영 확인 | blocks와 evidence에 인용·관찰 정보가 중복되어 메시지가 커질 수 있음 | 실제 턴 수별 UTF-8 크기와 운영 브로커 상한 확인. 크기/ID만 계측하고 원문 로그는 남기지 않음 |

전체 합성 예시는 기술 답변 3턴, 7기준이며 실제 producer 직렬화 크기는
**29,865 bytes, 약 29.17 KiB**였다. 운영 최대 크기를 검증한 수치는 아니다.
용량을 줄이려고 `blocks`·`evidence`를 임의로 생략하면 현재 완료 검증/재사용 구조와 달라지므로
축약 전송은 별도 계약으로 설계해야 한다.

메시지에는 지원자 이름과 답변 인용이 포함된다. 요약 API 응답에는 원문 원장을 그대로 확장하지 않고,
공유·로그·모니터링에는 실제 지원자 payload를 복사하지 않는다. 제공 예제는 합성 데이터다.

## 9. 권장 적용 순서와 검증 범위

1. Spring 수신 방어 보강 여부를 결정하고, 구·신규 조회 및 null 표시가 가능한 소비자를 먼저 준비한다.
2. 프런트는 신규 7개·기존 6개 혼재, 미산출 null, 점수와 매칭률 구분을 확인한다.
3. AI의 선행 DB 변경이 필요한 환경이면 `20261106_evaluation_reliability.sql` 적용 여부를 확인한다.
   이번 Spring 점수 조회 변경 자체의 신규 DDL은 없다.
4. AI 신규 발행을 전환하고 격리된 환경에서 실제 MQ→Spring DB→HTTP 조회를 확인한다.
5. 롤백이 필요해도 Spring의 구·신규 판독은 유지한다. 이미 저장된 신규 JSONB는 AI만 롤백해도 없어지지 않는다.

완료한 검증:

- 앞선 Java 21 관련 테스트 83개, CI 범위 597개 통과. contextLoads는 저장소 지침에 따라 제외.
- 실제 PostgreSQL 15 JSONB 저장 후 재조회하여 7개 기준·기술 정확성 4점·협업/학습 null 보존 확인.
- 이번 공유 예제는 실제 Pydantic 모델·완료 검사·producer 직렬화·이벤트 파서로 검증.
  브로커 경계는 대체했으며 추가 LLM 호출 없음.

미검증/미실행: 운영 MQ 왕복, 운영 PostgreSQL·외부 HTTP 전체 연결, EC2 배포,
프런트 실제 표시, 배포 전 권고로 남긴 Spring 수신 검증 강화.

## 10. 코드 근거

AI 저장소:

- `models/event_queue.py`: EventEnvelope, InterviewReportCompletedData/Event.
- `models/assessment.py`: EvidenceReport, CriterionAssessment, EvidenceRecord.
- `modules/evaluation_state.py`: EVALUATION_VERSION, is_complete_evaluation, require_complete_evaluation.
- `modules/evidence.py`: 원문 인용 위치·상태 검증, measurement_coverage.
- `mq/handlers/dispatcher.py`: handle_interview_report, commit 후 발행 및 기존 보고서 재사용.
- `mq/producer.py`: 실제 JSON 직렬화와 persistent 발행.

Spring 저장소 `TEAM-WEIVER/WEIVER-SERVER`:

- `global/event/validation/EventEnvelopeValidator.java`: 봉투 version=1.0 검증.
- `global/event/config/RabbitTopologyConfig.java`: Spring 완료 이벤트 binding.
- `interview/event/dto/InterviewReportCompletedData.java`: snake_case payload → Java record.
- `interview/service/InterviewFlowService.java`: 수신 검증, JSONB upsert, 세션 완료 전환.
- `matching/service/MatchResultReportService.java`: 구·신규 조회 판독 및 미산출 요약 제외.
- `analysis/dto/response/CompetencyDetailDTO.java`: 원점수·상태·이유 및 명시적 null 응답.

평가 원리·점수 경계는 [증거 기반 평가](evidence-based-evaluation.md),
[점수 경계와 출처](evaluation-score-boundaries.md)를 참고한다.
