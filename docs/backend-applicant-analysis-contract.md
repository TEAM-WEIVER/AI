# 지원자 분석 MQ 계약 변경 — WEI-12

프로필 제출 시 분석 요청 한 번으로 처리한다.

`Spring → applicant.analysis.requested → AI(다운로드·추출·분석·저장) → applicant.analysis.completed → Spring`

## Spring 수정

1. `ApplicantService.submitProfile`에서 `applicant.profile.changed` 대신 분석 요청을 **DB commit 후** 발행한다.
2. `ApplicantAnalysisRequestedData`에 제출 시점의 프로필 전체와 아래 `submission_version`, `portfolio`를 담는다. 분석 시 Spring의 최신 데이터를 다시 조회하지 않는다.
3. `ApplicantProfileSyncCompletedHandler`의 후속 분석 발행을 제거한다. 이 흐름에서 동기화 요청·완료 이벤트는 사용하지 않는다.
4. `ApplicantAnalysisCompletedData`에 `submission_version`을 추가한다. 완료 핸들러는 현재 요청의 버전과 `correlation_id`를 확인한 뒤 결과 저장·완료 상태 반영을 한 트랜잭션에서 처리한다. 과거 버전 응답은 무시한다.
5. 제출 시 `REQUESTED`, 분석 완료 시 `COMPLETED`로 전환한다. 기존 상태 필드를 재사용해도 되며, PDF 교체 차단은 **분석 완료까지** 유지한다.

## 요청

Routing key: `applicant.analysis.requested` / event type: `APPLICANT_ANALYSIS_REQUESTED`

공통 envelope는 유지하고 `data`를 다음으로 바꾼다. 학력·경력·자소서 항목 구조는 기존 프로필 이벤트와 같다.

```json
{
  "applicant_id": 3,
  "submission_version": 1,
  "applicant_name": "예시 지원자",
  "educations": [],
  "experiences": [],
  "certifications": [],
  "essay": [
    {"id": 1, "question": "프로젝트 경험", "answer": "예시 답변"}
  ],
  "portfolio": {
    "portfolio_id": 12,
    "file": {
      "bucket": "<private bucket>",
      "key": "portfolios/example.pdf",
      "file_name": "포트폴리오.pdf",
      "file_size": 2481934,
      "version_id": null
    }
  }
}
```

- `submission_version`: 지원자별 1 이상 단조 증가 정수. 새 제출 때만 증가시키며 재전송은 **동일 버전·동일 데이터**를 유지한다. 같은 버전의 입력 변경은 거부한다.
- `event_id`: 동일 메시지 재전송에는 같은 값을 유지하고, 현재 요청 ID와 제출 버전을 Spring에 저장한다.
- `key`: 디코딩된 값을 그대로 전달한다. Presigned URL과 기존 `file_key`는 사용하지 않는다.
- `version_id`: S3 버전 관리 사용 시 실제 객체 버전 ID를 전달한다. 미사용이면 null/생략하고, 객체 키를 덮어쓰지 않으며 처리 중 삭제하지 않는다.
- `portfolio: null` 또는 `file: null`은 PDF 없음으로 처리한다.

## 완료

Routing key: `applicant.analysis.completed` / event type: `APPLICANT_ANALYSIS_COMPLETED`

`correlation_id`는 요청 `event_id`이며 `data`는 아래와 같다. 기존 결과 필드는 유지한다.

```json
{
  "applicant_id": 3,
  "submission_version": 1,
  "skill_tags": ["Python"],
  "job": "DEVELOPER",
  "role": "BACKEND"
}
```

## 오류·전환

- 파일 없음·다운로드·PDF 추출 실패는 포트폴리오 없이 분석하고 정상 완료한다.
- DB·LLM·완료 이벤트 발행 실패는 기존 총 3회 시도 후 DLQ 정책을 유지한다. 새 실패 이벤트·재시도 규칙은 추가하지 않는다.
- Spring과 AI를 새 계약으로 함께 전환한다. 기존 `applicant_id`만 있는 분석 메시지는 새 모델에서 거부되므로, 미처리 요청은 프로필 스냅샷을 포함해 재발행한다.
- AI의 추출본 저장·프로젝트별 분석·중복 처리·완료 결과 재사용은 내부 구현으로 처리한다.
