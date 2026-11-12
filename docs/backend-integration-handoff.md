# Spring 개발자 전달용 최종 수정 목록

작성일: 2026-11-12

범위는 **지원자 분석 MQ 계약 전환(WEI-12)**과 **면접 평가 결과 수신·조회 변경(WEI-10)**이다.
WEI-12는 사용자가 제공한 계약을 기준으로 정리했다. PR 준비 중 AI main에 #16으로 병합되어
submission_version·전체 스냅샷 계약을 포함한다. 확인한 별도 Spring 체크아웃에는 아직 반영되지 않았다.
아래 작업이 이미 배포됐다는 의미가 아니며, 이번에는 문서만 작성했다.

## 1. 지원자 분석 요청을 제출 한 번으로 통합 — WEI-12

```text
프로필 제출
  → 제출 버전·요청 ID·제출 스냅샷 저장, REQUESTED
  → DB commit 후 applicant.analysis.requested 발행
  → AI 다운로드·추출·분석·저장
  → applicant.analysis.completed 수신
  → 현재 버전·요청 ID 확인
  → 결과 저장과 COMPLETED 전환을 같은 트랜잭션에서 처리
```

### 1-1. 제출 진입점과 발행 서비스

수정 대상: `ApplicantService.submitProfile`, `ApplicantAnalysisEventService`.
기존 스냅샷 조립 로직은 `ApplicantProfileEventService`에서 재사용·이관할 수 있다.

- 제출 경로에서 `applicant.profile.changed` 대신 `APPLICANT_ANALYSIS_REQUESTED`를 발행한다.
- 지원자 전체 프로필과 당시 포트폴리오 객체 메타데이터를 **제출 트랜잭션 안에서 고정**한다.
- 새 제출일 때만 submission_version을 증가시키고, 그 요청의 event_id와 스냅샷을 저장한다.
- 같은 트랜잭션에서 상태를 `REQUESTED`로 변경하고, commit 성공 후 발행한다.
- 지원자별 버전 발급·상태 판정은 행 잠금/조건부 갱신 등으로 원자적으로 처리한다.
  중복 클릭이나 동시 제출이 서로 다른 유효 요청을 만들지 않아야 한다.
- 전송 실패 복구·MQ 재전송에서는 저장한 동일 event_id·버전·스냅샷을 재사용한다.
  현재 프로필을 다시 읽어 payload를 바꾸거나 재전송을 새 제출로 세지 않는다.

### 1-2. 요청 DTO 교체

수정 대상: `ApplicantAnalysisRequestedData` 및 포트폴리오/파일 하위 DTO.

| 필드 | 타입 | 처리 |
|---|---|---|
| applicant_id | integer | 기존 지원자 ID |
| submission_version | integer ≥ 1 | 지원자별 단조 증가 제출 버전 |
| applicant_name | string | 제출 당시 이름 |
| educations | array | 기존 프로필 이벤트 항목 구조 유지 |
| experiences | array | 기존 프로필 이벤트 항목 구조 유지 |
| certifications | string[] | 제출 당시 자격증 목록 |
| essay | array | 기존 id·question·answer 구조 유지 |
| portfolio | object 또는 null | 제출 당시 포트폴리오 |
| portfolio.portfolio_id | integer | 포트폴리오 ID |
| portfolio.file | object 또는 null | PDF 없으면 null |
| portfolio.file.bucket | string | private S3 bucket |
| portfolio.file.key | string | 디코딩된 S3 객체 키 |
| portfolio.file.file_name | string | 원본 파일명 |
| portfolio.file.file_size | integer | byte 단위 크기 |
| portfolio.file.version_id | string 또는 null/생략 | 버전 관리 사용 시 실제 S3 객체 버전 ID |

전송 계약은 다음을 따른다.

- routing key: `applicant.analysis.requested`
- event type: `APPLICANT_ANALYSIS_REQUESTED`
- 공통 envelope/version=`"1.0"` 유지
- MQ 요청에서 기존 `file_key`와 Presigned URL을 사용하지 않는다.
- `key`를 다시 URL 인코딩하지 않는다. 저장된 URL에서 메타데이터를 구성하는 경우 디코딩을 중복 적용하지 않는다.
- `portfolio: null`과 `portfolio.file: null`을 지원한다. 둘 다 AI에서는 PDF 없음으로 처리한다.
- 학력·경력·자소서의 필드명/타입은 현재 `ApplicantProfileChangedData`의 wire 구조와 일치시킨다.

이 변경은 제출 API의 기존 서류 필수 여부나 완료 후 재제출 허용 조건을 새로 정하는 것은 아니다.
해당 제품 정책은 유지하면서, 허용된 새 제출과 동일 요청 재전송을 구분한다.

### 1-3. DB에 보존할 정보

현재 Applicant에는 상태·요청 시각은 있지만 제출 버전·현재 분석 요청 ID·제출 스냅샷이 없다.
다음 **정보를 영속화**해야 한다. 정확한 테이블·컬럼명은 구현 시 정한다.

| 정보 | 필요한 이유 |
|---|---|
| 현재 submission_version | 오래된 결과 차단, 새 제출 버전 발급 |
| 현재 분석 요청 event_id | 완료 envelope.correlation_id 검증 |
| 요청 스냅샷/재발행할 envelope | 같은 버전·같은 데이터의 재전송 보장 |
| 요청 상태·시각 | 분석 완료까지 REQUESTED 유지, 대기·지연 판정 |

Applicant에 필요한 필드를 추가하거나 요청 기록을 따로 둘 수 있다. 새 outbox 설계는 이번 계약의 필수 조건이 아니다.
기존 `profileSyncStatus`, 요청/완료 시각은 재사용 가능하다. 다만 의미를 **지원자 분석 전체의 진행 상태**로 맞춰야 한다.

이 부분은 상태 필드 재사용만으로 끝나지 않는다. 버전·요청 ID·스냅샷을 담을 저장 공간이 필요하다.
반면 아래 면접 점수 조회 변경 자체에는 별도 DDL이 필요하지 않다.

### 1-4. 동기화 완료를 통한 후속 요청 제거

수정 대상: `ApplicantProfileSyncCompletedHandler` 및 제출 경로의 프로필 동기화 발행 호출부.

- `ApplicantProfileSyncCompletedHandler`에서 후속 분석 요청 발행을 제거한다.
- **새 제출은 분석 완료 전까지 이 핸들러에 의해 COMPLETED로 바뀌면 안 된다.**
- 큐에 남은 과거 `APPLICANT_PROFILE_SYNC_COMPLETED`가 새 WEI-12 요청 상태를 변경하거나 PDF 잠금을 풀지 않도록 분리·가드한다.
- 제출 흐름에서는 동기화 요청/완료 이벤트를 사용하지 않는다.
  다른 기존 사용처가 있는지 확인하지 않고 공용 이벤트 enum·핸들러 전체를 삭제할 필요는 없다.

현재 핸들러는 후속 발행 전에 `markProfileSyncCompleted`를 호출한다.
따라서 후속 발행 한 줄만 제거하면 새 분석이 끝나기 전에 상태가 완료되는 문제가 남는다.

### 1-5. 분석 완료 DTO와 저장 서비스

수정 대상: `ApplicantAnalysisCompletedData`, `ApplicantAnalysisCompletedHandler`, 결과를 저장하는 application service.
핸들러에서 envelope.correlation_id와 data를 함께 서비스로 넘기고, 트랜잭션은 서비스에 둔다.

- 완료 DTO에 필수 submission_version을 추가한다.
- 기존 applicant_id·skill_tags·job·role 결과 필드를 유지한다.
- 기존 Spring DTO의 선택적 culturefit_style/culturefit_tags 처리도 유지한다.
  새 최소 계약에서 이 컬처 필드의 수신이 필수라는 뜻은 아니다.
- 완료의 routing key는 `applicant.analysis.completed`, event type은 `APPLICANT_ANALYSIS_COMPLETED`다.
- 한 트랜잭션 안에서 현재 버전·현재 요청 ID를 읽어 검증하고 결과 저장과 상태 완료를 수행한다.
  새 제출과 완료 처리가 경합해도 검증 직후 요청이 바뀌는 틈이 없도록 같은 지원자 단위로 직렬화한다.

적용 조건:

```text
data.applicant_id == 대상 지원자
data.submission_version == 현재 요청 submission_version
envelope.correlation_id == 저장한 현재 분석 요청 event_id
```

조건을 만족한 경우에만 기술 리포트 등 기존 결과를 upsert하고 `COMPLETED`로 바꾼다.
과거 버전 응답은 결과·상태·완료 시각·지연 지표를 바꾸지 않고 무시한다.
같은 완료 이벤트의 재수신도 중복 부작용이나 지연 지표 중복 기록이 없어야 한다.
완료 event_id가 달라도 동일 submission_version·correlation_id의 논리적 완료 재발행이면 같은 완료로 다룬다.
그 외 불일치 응답도 현재 결과에 적용하지 않으며 오류 처리는 기존 예외 정책을 따른다.

### 1-6. PDF 객체 보존과 교체 차단

수정 대상: `PortfolioService`, S3 업로드 결과/메타데이터를 관리하는 경로.

- 상태가 `REQUESTED`인 동안 제출 스냅샷의 PDF 교체·삭제를 막는다. 정상 분석 완료까지 유지한다.
- 현재 `PortfolioService.updatePortfolio`는 새 PDF 저장 후 이전 S3 파일을 삭제하므로 이 경로에 가드가 필요하다.
- 검사 직후 제출이 시작되는 경합도 고려한다. 최종 DB 확정 단계까지 제출·PDF 교체의 상태 검증을 일관되게 처리한다.
- 새 파일 업로드 시 고유 객체 키를 사용하고 제출된 객체 키를 덮어쓰지 않는다.
- S3 버전 관리 사용 시 upload 결과 등의 실제 version_id를 확보하여 스냅샷에 보존한다.
  미사용이면 null/생략을 허용한다.
- 버전 관리 여부와 별개로 처리 중인 객체를 삭제하지 않는다.
- S3 외부 I/O를 긴 DB 트랜잭션 안에 넣는 방식으로 잠금을 구현하지 않는다.

현재 S3 업로드가 반환하는 URL을 MQ에 그대로 넣지 말고, bucket·key·파일 메타데이터를 구성한다.
기존 DB file_key 컬럼의 이름 변경이나 삭제까지 이 계약의 필수 조건은 아니다.

### 1-7. 제출 상태 API·면접 시작·기존 지표

수정 대상: `ApplicantService.getSubmissionStatus`, `ApplicantSubmissionStatusResponseDTO`, 면접 시작 가능 여부 검사 경로.

- `REQUESTED`는 프로필 제출부터 분석 전체가 끝날 때까지 유지한다.
- `COMPLETED`는 동기화만 끝났다는 뜻이 아니라 **현재 제출 분석의 결과 저장 완료**를 뜻한다.
- analysisCompleted를 과거 기술 리포트에 job·role이 있는지만으로 true로 만들지 않는다.
  현재 요청의 상태·버전에 맞춰 판단하고, 면접 시작 서버 검사에도 같은 기준을 적용한다.
- 상태 조회 DTO·Swagger의 “동기화 완료와 분석 완료는 다름” 문구를 새 의미에 맞게 수정한다.
- 기존 대기/지연 계측의 종료 지점도 유효한 최신 분석 완료 이벤트로 이동한다.
  오래된 응답·중복 수신은 완료 지표를 다시 기록하지 않는다.

### 1-8. 실패와 전환

- 파일 없음·다운로드·PDF 추출 실패는 AI가 포트폴리오 없이 분석하여 정상 완료할 수 있다.
  Spring은 완료 이벤트에 없는 PDF 성공 여부를 가정해 오류로 바꾸지 않는다.
- DB·LLM·완료 발행 실패는 기존 AI 총 3회 시도 후 DLQ 정책을 유지한다.
  새 실패 이벤트·추가 재시도/타임아웃 정책을 도입하지 않는다.
- 새 실패 완료 이벤트가 없으므로 AI DLQ 진입만으로 Spring이 자동 FAILED 통지를 받는 구조는 아니다.
  REQUESTED 상태의 복구는 기존 운영 처리와 구분해 공유하고, 이 문서에서 새 자동 전환을 약속하지 않는다.
- Spring·AI를 새 계약으로 함께 전환한다. **AI main은 새 제출 스냅샷·submission_version 계약을 사용한다.**
- 전환 대상 미처리 요청은 프로필 스냅샷을 포함해 재발행한다.
  기존 id-only 메시지를 새 모델이 처리할 것이라고 가정하지 않는다.
- 구 id-only 요청의 **계약 전환**과 이미 저장된 WEI-12 요청의 **동일 내용 재전송**은 구분한다.
  구 event_id를 유지한 채 payload만 다른 내용으로 바꾸는 방식은 동일 메시지 재전송이 아니다.
  구요청의 스냅샷 확보와 새 계약 요청 식별자 생성/대응 방식은 전환 계획에서 별도로 합의한다.
- 이미 생성한 WEI-12 요청의 DLQ 재처리는 동일 event_id·submission_version·snapshot을 재사용한다.

## 2. 면접 평가 결과 수신·조회 — WEI-10

평가 변경은 WEI-12와 별도다. **7개 기준의 단일 형식만 사용하며 method 필드와 구형 판독을 제거한다.**
이전 로컬 Spring 변경에는 구·신형 분기가 있어 아래 기준으로 추가 수정해야 한다.

| 수정 대상 | 수정 내용 | 확인한 로컬 상태 |
|---|---|---|
| MatchResultReportService | method 분기·average_score fallback 제거, score·assessment_status만 판독, technical_accuracy 매핑, 미산출 null·요약 제외 | 단일 형식으로 추가 수정 필요 |
| CompetencyDetailDTO | score·assessmentStatus·rationale, score·percentage의 명시적 null 유지 | 기존 로컬 변경 유지, 새 계약 재검증 필요 |
| SkillFitSummaryDTO | 신규 응답 의미와 nullable 항목에 맞춰 명세 갱신 | 로컬 반영, 커밋·배포 전 |
| InterviewFlowService.validateReportCompleted | 저장·세션 완료 전 신규 평가의 완료 상태·7기준·점수/상태·coverage 검증 | 추가 구현 필요 |

저장 전 신규 평가 검증:

- method 필드 없이 status=complete인 단일 결과 구조.
- 기술 정확성을 포함한 7개 기준과 criterion/객체 키 일치.
- scored이면 정수 1~5, 나머지 허용된 미산출 상태이면 score=null.
- coverage.failed=0, succeeded=expected, assessment_error_type=null.
- 구형 average_score·scores_per_turn 결과와 method 포함 결과를 정상 완료로 저장하지 않는다.

기술 정확성은 문제 해결력을 대체하지 않는다. 전체 점수는 새로 합산하지 않으며
신규 overall_score는 null이다. RabbitMQ는 assessment_status, HTTP DTO는 assessmentStatus다.
기존 구형 결과는 AI에 평가 요청을 다시 보내 신규 형식을 재수신한 뒤 조회한다.
AI는 해당 요청에서 기존 전사문으로 같은 세션 보고서를 갱신하며 자동 일괄 재평가는 수행하지 않는다.
자세한 필드·예제·판독 규칙은 [면접 평가 메시지 계약](spring-interview-report-contract.md)을 따른다.

## 3. 백엔드 인수 조건

아래는 이번 문서의 검증 요구사항이며 새 계약에 대해 실행·통과했다는 뜻이 아니다.

1. 제출 1회에 분석 요청 1개가 commit 후 발행되고, 동기화 이벤트는 이 경로에서 발행되지 않는다.
2. 요청 DTO의 실제 JSON이 학력/경력/자소서 및 포트폴리오 전체 스냅샷 계약과 일치한다.
3. 제출 후 프로필이 바뀌어도 동일 요청 재전송의 payload·event_id·버전은 유지된다.
4. 같은 버전의 입력 변경을 거부하고 동시 제출이 버전을 중복 발급하지 않는다.
5. 최신 버전·correlation_id가 맞는 응답만 결과/상태에 반영된다.
6. 과거 버전·다른 요청 ID의 응답이 최신 결과를 덮어쓰지 않으며 완료 재수신도 중복 부작용이 없다.
7. 과거 동기화 완료 이벤트가 새 분석을 완료 처리하거나 잠금을 해제하지 않는다.
8. REQUESTED 중 PDF 교체/삭제가 차단되고, 동시 제출·교체에서도 제출 객체가 보존된다.
9. PDF 없는 요청·AI PDF 실패 fallback의 정상 완료를 수용한다.
10. 과거 리포트가 남아 있어도 최신 분석 REQUESTED 동안 analysisCompleted/면접 시작이 열리지 않는다.
11. 면접 평가의 단일 7기준 형식·명시적 null·구형 결과 거부와 같은 세션의 신규 결과 재수신을 검증한다.

프로젝트별 전문·추출본·OCR·프로젝트별 스타터 질문 저장, 중복 분석/완료 결과 재사용은 AI 내부 구현 범위다.
Spring에 해당 처리 로직을 별도로 구현할 필요는 없다.

## 4. 코드 대조 기준

현재 Spring 체크아웃: `tests/workspaces/WEIVER-SERVER`, 기준 커밋 `b817b869`와 로컬 평가 조회 변경.

| 현재 코드 | 바꿔야 하는 이유 |
|---|---|
| applicant/service/ApplicantService.java:148 | submitProfile이 아직 publishProfileChanged를 호출 |
| analysis/event/ApplicantAnalysisEventService.java:20 | 현재 id-only 분석 요청을 발행 |
| analysis/event/dto/ApplicantAnalysisRequestedData.java:5 | 스냅샷·submission_version·portfolio가 없음 |
| analysis/event/dto/ApplicantAnalysisCompletedData.java:7 | submission_version이 없음 |
| applicant/domain/Applicant.java:77 | 상태는 있지만 현재 제출 버전·요청 ID·스냅샷 정보가 없음 |
| applicant/event/handler/ApplicantProfileSyncCompletedHandler.java:61 | 동기화 완료에 상태 완료 및 분석 후속 발행 |
| analysis/event/handler/ApplicantAnalysisCompletedHandler.java:43 | 버전/correlation 검증 없이 지원자 기준으로 리포트 저장 |
| applicant/service/ApplicantService.java:131 | analysisCompleted가 과거 리포트 존재만으로 true가 될 수 있음 |
| portfolio/service/PortfolioService.java:60 | PDF 교체 후 기존 객체 삭제, 분석 진행 상태 가드 없음 |

이 문서는 새 DB 테이블명·컬럼명·락 구현·자동 재처리 정책을 확정하지 않는다.
현재 요청의 버전/ID/스냅샷 보존과 최신 결과만 반영한다는 동작을 기준으로 구현한다.
