# 포트폴리오 사전 분석

## 범위와 실행 경로

`APPLICANT_ANALYSIS_REQUESTED` 한 번으로 프로필 저장·PDF 추출·프로젝트 분석을 수행한다. Spring 변경 계약은 [분석 MQ 계약](backend-applicant-analysis-contract.md), 면접 연결은 [포트폴리오 분석과 면접 연결](portfolio-storage.md)을 참고한다.

요청의 프로필 스냅샷·`submission_version`·`portfolio.file` → S3 다운로드 → PDFium/OCR150 추출 → `applicant_analysis_states`와 프로필·임베딩 저장·commit → hybrid_6 그룹핑 → 그룹당 LLM 1회 → 기술 키워드 추출 → 그룹·질문·완료 결과 저장·commit → `APPLICANT_ANALYSIS_COMPLETED` 발행 순서다.

프로필 동기화 요청·완료 이벤트는 이 흐름에서 사용하지 않는다. 요청에 프로필 전체와 제출 버전이 필요하며 기존 ID-only·`file_key` 요청은 거부한다. S3 키는 다시 디코딩하지 않고 `version_id`가 있으면 `GetObject.VersionId`로 전달한다.

`portfolio` 생략·null 또는 `file: null`은 `none`, 다운로드·파싱 실패는 `unavailable`로 저장한다. 두 경우 모두 프로필만 분석해 정상 완료하며 이전 PDF는 사용하지 않는다. 새 제출 버전은 현재 질문 풀을 만료시키지만 진행 중 면접 스냅샷은 보존한다. 재전달은 추출 상태·문서를 재사용하며, 완료 결과가 있으면 모델 호출 없이 같은 결과를 응답한다.

## 추출과 생성

- 파일 10 MiB·30페이지 상한과 PDF 매직바이트를 검증한다. 암호화 PDF는 거부한다.
- PDFium 파싱은 별도 프로세스·60초 제한이다. 페이지 자원을 순서대로 해제하고 임시 파일을 정리한다.
- 비공백 100자 미만 또는 치환/제어문자 비율 1% 이상인 페이지에 Tesseract `kor+eng`, 150 DPI, PSM 3을 적용한다. 깨짐 감소·텍스트 회복이 확인된 결과만 채택한다.
- NFC·줄끝 공백·제어문자, 반복 여백의 확실한 보조 정보만 정리한다. 좌표·문단이 연속인 긴 줄을 연결한다. LLM 텍스트 복원·요약은 하지 않는다.
- 표지·반복 제목·프로젝트 번호를 기준으로 최대 6페이지 계승한다. 식별한 프로젝트마다 질문 하나를 만들고, 프로젝트가 없으면 미소속 그룹 하나를 만든다.
- 원문 전체에 구간 ID를 붙여 LLM에 전달한다. 700자 구간은 인용 위치 식별 단위이며 전문을 생략하는 검색 청크가 아니다.
- 하나의 응답에서 고유명·설명형 제목 후보·질문·목적·근거 ID·귀속 상태를 받는다. 유효한 원문 이름을 우선 선택하고 없으면 근거가 있는 설명형 제목을 채택한다.
- 서버가 원문 인용·페이지·offset·페이지 해시를 복사한다. 질문의 140자 상한·ID 소속·귀속 상태를 검증한다. 질문 검증 실패 시 제목·근거를 보존한 대체 질문을 저장한다.
- 제목을 확정할 수 없거나 제공자 호출이 실패하면 예외를 전파해 재시도하며 기존 저장 내용을 유지한다. 문서 내부 지시는 따르지 않고 링크를 열지 않는다.

시작 질문과 나머지 운영 LLM 경로는 `openai/gpt-5.6-luna`를 사용하며 `OPENAI_API_KEY`가 필요하다. 모델은 공통 상수로 고정하며 과거 `PORTFOLIO_STARTER_MODEL` 환경변수는 사용하지 않는다. JSONAdapter를 사용하고 시작 질문의 SDK 재시도는 0이다. MQ 소비자 재시도는 별도다. 파싱·LLM·잠금 대기는 worker 경계에서 실행한다.

## 저장·교체·이벤트

| 테이블 | 주요 필드 |
| --- | --- |
| applicant_analysis_states | applicant_id PK/FK, 제출 버전·요청 이벤트 ID·입력 해시, pdf/none/unavailable 상태, 파일 정보·추출 문서, 완료 결과 |
| portfolio_groups | UUID, applicant_id FK, project/unassigned, 제목, 전문, source_pages 정수 배열, file_key, 요청 이벤트 ID·시각 |
| portfolio_starter_questions | UUID, group_id FK·UNIQUE·CASCADE, 질문, 목적, 선택 근거, 원문 인용 |

기존 로컬 DB와의 호환을 위해 appeal_points 예약 컬럼을 빈 배열로 유지한다. 어필 추출·선별 경로는 없다. 인용의 위치 무결성이 실제 서비스명·개인 기여·내용의 진실성을 증명하지는 않는다.

추출·임베딩 계산 후 지원자 행을 잠그고 제출 버전·입력 해시를 재검사해 중간 결과를 commit한다. 과거 버전은 ACK만 하고 무시하며, 같은 버전의 입력 변경은 거부한다. 프로젝트 생성 후에도 버전을 재검사하고 결과를 저장한다. DB commit 후 응답 발행 실패 시 완료 결과를 재사용한다. 동시 요청의 중복 외부 호출까지 제거하지는 않는다.

## 적용과 검증

새 워커 시작 전에 `db/migrations/20261026_portfolio_groups.sql`을 적용한다. 기존 부모 테이블은 user_essays다. create_all은 기존 테이블 변환을 대신하지 않는다. 이 migration은 두 분석 테이블만 만들고 면접 테이블을 변경하지 않는다. 면접 연결에는 별도의 `20261102_portfolio_interview_context.sql`도 순서대로 적용한다. 과거 시제품 형태를 발견하면 자동 이관 없이 중단한다.

WEI-12 워커 전에는 `db/migrations/20261112_applicant_analysis_state.sql`도 적용한다. 운영 DB migration과 배포는 별도 실행 작업이다. Spring과 AI를 새 요청 계약으로 함께 전환해야 한다.

운영 이미지는 Tesseract kor/eng·PDFium·Pillow·psutil이 필요하며 오래된 컨테이너의 소스 마운트만으로 새 의존성이 설치되지는 않는다. S3는 boto3 기본 자격 증명 체인을 사용한다. 운영 Compose의 `LOCAL_S3_ACCESS_KEY`, `LOCAL_S3_SECRET_KEY`, `LOCAL_S3_REGION` 공급 변수를 설정하고 이미지를 재생성한다. Compose 치환은 셸 또는 `--env-file`에서 공급하며 서비스의 `env_file`만으로 다른 파일의 변수가 치환되지는 않는다. 값·원문·S3 주소는 로그에 남기지 않는다.

별도 재시도·DLQ 규칙은 추가하지 않는다. 문서 오류는 위 정책대로 저장해 완료하고, DB·완료 이벤트 발행 등 다른 실패는 기존 공통 소비자의 총 3회 시도 후 DLQ 동작을 유지한다.

`python -m pip install -r requirements-test.txt` 후 `python -m unittest discover -s tests`를 실행한다. `test_applicant_analysis.py`는 합성 회귀 테스트다. `test_applicant_analysis_mq.py`는 별도 테스트 브로커의 `WEIVER_TEST_RABBITMQ_URL`이 있을 때 실제 발행·소비·응답·재전달·재시도·DLQ를 검사한다. DB는 SQLite, S3·LLM은 fake를 사용한다. 운영 AWS·PostgreSQL·LLM 품질은 별도 검증한다.
