# 포트폴리오 분석과 면접 연결

## 운영 처리 경로

`APPLICANT_ANALYSIS_REQUESTED.data.file_key` → S3 다운로드 → PDFium 추출 → 필요한 페이지 OCR 150 → 최소 전처리 → `hybrid_6` 프로젝트 그룹핑 → 그룹당 LLM 1회 → 그룹·시작 질문 저장 순서다.

- PDF는 10 MiB·30페이지 상한과 매직바이트를 검증한다. 파싱은 별도 프로세스·60초 제한이다.
- PDFium 결과의 비공백 글자 수가 100자 미만이거나 치환/비정상 제어문자 비율이 1% 이상이면 OCR 후보로 삼는다.
- OCR은 Tesseract CLI `kor+eng`, 150 DPI, PSM 3이다. 페이지별 실행과 문서 전체 300초 예산을 적용한다.
- OCR을 무조건 채택하지 않는다. 깨짐 감소나 텍스트 회복이 확인될 때 선택한다.
- NFC·줄끝 공백·제어문자를 정리한다. 반복 여백의 확실한 페이지 번호·저작권 등만 제거하고, 좌표·문단 연속성이 확인된 긴 줄만 연결한다.
- 요약·LLM 텍스트 복원·읽기 보조본 중복 입력은 사용하지 않는다. 100 DPI 검수 이미지와 비교 지표도 운영에서 만들지 않는다.
- 추출·OCR·LLM은 워커 스레드/프로세스 경계에서 수행한다. 페이지 자원과 임시 파일은 처리 후 해제한다.

그룹핑은 표지·반복 제목·프로젝트 번호를 기준으로 최대 6페이지까지 계승한다. 프로젝트를 찾지 못한 문서는 미소속 그룹 하나로 처리한다. 혼재 페이지에는 귀속 주의를 남긴다.

## 제목·시작 질문

`DirectStarterQuestionPipeline`이 프로젝트 전문 전체를 근거 ID별로 나누어 한 번에 보낸다. 700자 구간은 근거 위치를 식별하기 위한 단위이며 전문을 생략하는 요약/검색 청크가 아니다.

하나의 응답에서 고유명·설명형 제목 후보·질문·목적·근거 ID·귀속 상태를 받는다. 유효한 원문 고유명을 우선 채택하고 없으면 근거가 있는 설명형 제목을 사용한다. 임시 번호 제목은 쓰지 않는다.

실제 인용·페이지·문자 위치·페이지 해시는 서버가 원문에서 복사한다. 모델 출력은 형식·140자 상한·근거 소속·귀속 조합을 검증한다. 질문 검증에 실패해도 유효한 제목·근거를 유지한 대체 질문을 저장한다. 제목을 확정할 수 없거나 제공자 호출이 실패하면 오류를 전파해 기존 저장 내용을 유지한다.

어필 포인트 추출·선별이나 별도 제목 호출은 없다. 기본 모델은 `openai/gpt-5.6-luna`이며 `PORTFOLIO_STARTER_MODEL`로 시작 질문 경로만 지정할 수 있다. 최초부터 JSONAdapter를 사용하고 SDK 재시도는 0이다. MQ 이벤트 재시도는 별도다.

## 저장과 PDF 교체

새 포트폴리오 테이블은 두 개다.

| 테이블 | 주요 필드 |
| --- | --- |
| `portfolio_groups` | `id`, `applicant_id` FK, `group_type`, `title`, `content`, `source_pages` 정수 배열, `file_key`, 이벤트 ID·발생 시각 |
| `portfolio_starter_questions` | `id`, `group_id` FK·UNIQUE·CASCADE, `question`, `purpose`, `selection_reason`, `evidence` |

기존 테스트 DB와의 호환을 위해 `appeal_points` 컬럼은 예약 필드로 유지하며 빈 배열만 저장한다. 이 컬럼을 읽거나 어필 내용을 생성하는 운영 로직은 없다. 기존 컬럼·데이터를 삭제하지 않는다.

같은 이벤트는 저장된 ID를 재사용한다. 같은 S3 키의 새 이벤트는 재분석하고, 과거 이벤트는 새 PDF를 덮어쓰지 않는다. 다른 이벤트의 시각이 같으면 교체를 거부한다. `file_key`가 없는 요청은 기존 PDF를 삭제하지 않는다.

다운로드·파싱·시작 질문 생성 중에는 지원자 행 잠금을 잡지 않는다. 결과 준비 후 잠금을 획득해 최신 이벤트를 재검사하고 하나의 savepoint에서 그룹·질문을 교체한다. 실패 시 rollback하며 호출자가 commit한 뒤 완료 이벤트를 발행한다. 동시 워커의 중복 LLM 호출까지 제거하는 구조는 아니다.

## 면접 선택·꼬리질문·평가

내부 API는 `PORTFOLIO_WORKER_API_KEY` 설정과 `X-Worker-Key` 헤더가 필요하다.

- `GET /worker/portfolio/{applicant_id}/questions`: 현재 시작 질문 목록.
- `POST /worker/portfolio/interviews/select`: 지원자·세션 UUID와 개수 또는 질문 ID 목록을 받는다. 지정 순서를 유지하며 생략 시 최대 3개다.

선택 수 초과·중복·타 지원자 질문·시작 후 선택 변경은 거부한다. API 응답의 `bank_id: null`, `project_id == group_id`, `target_technology: null` 등 기존 응답 필드는 유지한다. 실제 조회·저장은 새 두 테이블을 사용한다.

선택 순간 기존 `interview_sessions.portfolio_context` JSONB에 질문·프로젝트 전문·근거·페이지 배열·프로필을 복사한다. 교체되는 그룹에 대한 FK가 없어 PDF 교체 후에도 진행 중인 면접의 문맥을 보존한다.

기술 주질문은 저장한 질문을 사용한다. 꼬리질문·개별 답변 평가는 해당 질문의 선택 프로젝트 전문만 명시적으로 프롬프트에 전달한다. 전체 포트폴리오 평가는 하지 않는다. 실제 질문/보고서에는 참조 snapshot을 저장한다. 기존 질문 코드·면접 상태·포트폴리오 없는 세션의 동작은 유지한다.

## 적용·검증

`db/migrations/20261026_portfolio_groups.sql`을 새 워커 시작 전에 적용한다. `create_all()`은 기존 테이블 변경을 대신하지 않는다. 마이그레이션은 두 테이블·면접 snapshot 컬럼을 준비하고 재실행할 수 있다. 다섯 테이블 시제품 구조를 발견하면 자동 이관하지 않고 중단한다.

기존에 추적 중인 기본 면접 테스트는 원본을 유지한다. 새 포트폴리오 테스트와 로컬 확장본은 `tests/local/`, 실험 구현은 `tests/portfolio_lab/`, 비교 스크립트와 결과는 `tests/benchmarks/`, `tests/benchmark-output/`에 보관한다. `tests/` 전체에 Git/Docker ignore를 적용해 추가 테스트·개인 PDF·조사 결과는 커밋하지 않는다.

로컬 전체 검증: `python -m pip install -r tests/local/requirements.txt` 후 `python -m unittest discover -s tests/local`. 기존 CI의 기본 검증 명령은 `python -m unittest discover -s tests`이다. 로컬 테스트는 합성 입력·fake를 사용하므로 외부 LLM·S3·RabbitMQ 없이 실행한다. 인용 위치 일치는 의미 정확도·실제 개인 기여를 증명하지 않는다.
