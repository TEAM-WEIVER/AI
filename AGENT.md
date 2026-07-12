# AGENT.md

## Project Overview

AI Agent 채용/매칭 파이프라인 시스템 (프로젝트명: **weiver-ai**).
DSPy 기반 LLM 시그니처로 후보자 필터링·평가·인터뷰를 처리하고,
FastAPI REST API + RabbitMQ 메시지 큐로 비동기 워커를 운영한다.
PostgreSQL + pgvector로 임베딩 기반 유사도 검색을 지원한다.

> **로컬 개발은 Docker Compose로만 실행한다. venv는 사용하지 않는다.**

---

## Tech Stack

| Layer       | Library / Tool                          |
|-------------|------------------------------------------|
| API         | FastAPI, uvicorn (port 8002)             |
| LLM         | DSPy, LiteLLM, LangChain                |
| MQ          | RabbitMQ (aio-pika) (port 5672)         |
| DB          | PostgreSQL 16 + pgvector (port 5432)    |
| Embeddings  | sentence-transformers                    |
| Experiment  | MLflow                                   |
| Cloud       | boto3 (AWS S3 등)                        |
| Runtime     | Python 3.12, asyncio                     |
| Infra       | Docker Compose                           |

---

## Docker 환경

### 서비스 구성 (`docker-compose.local.yaml`)

| 서비스           | 컨테이너 이름                  | 포트                          | 설명                        |
|------------------|-------------------------------|-------------------------------|-----------------------------|
| `local-rabbitmq` | local-rabbitmq-container      | 5672 (MQ), 15672 (대시보드)   | RabbitMQ 메시지 브로커       |
| `weiver-ai`      | weiver-ai-local-container     | 8002                          | FastAPI AI 서버             |
| `db`             | postgres-db                   | 5432                          | PostgreSQL 16 + pgvector    |

- 네트워크: `weiver-local-net` (bridge, 외부 격리)
- 환경변수: `.env.local` 파일 로드
- 볼륨: `.:/app` (코드 핫리로드), `./logs:/app/logs` (로그 확인용)

### 로컬 실행 명령

```bash
# 전체 스택 실행
docker compose up --build

# 백그라운드 실행
docker compose up -d --build

# 로그 확인
docker compose logs -f weiver-ai

# 종료
docker compose down

# DB 초기화 포함 종료
docker compose down -v
```

### 컨테이너 내부 접속

```bash
# FastAPI 컨테이너
docker exec -it weiver-ai-local-container bash

# DB 접속
docker exec -it postgres-db psql -U postgres -d postgres

# RabbitMQ 대시보드
open http://localhost:15672   # guest / guest
```

### 컨테이너 내 서비스 호스트명

컨테이너끼리는 서비스 이름으로 통신한다. `.env.local`에 아래처럼 설정한다:

```env
# DB (컨테이너 내부에서는 localhost가 아닌 서비스명 사용)
DATABASE_URL=postgresql+psycopg2://postgres:postgres@db:5432/postgres

# RabbitMQ
RABBITMQ_URL=amqp://guest:guest@local-rabbitmq:5672/

# LLM
OPENAI_API_KEY=sk-...
LITELLM_MODEL=gpt-4o

# AWS
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_DEFAULT_REGION=ap-northeast-2
```

---

## Project Structure

```
.
├── AGENT.md
├── Dockerfile.local             # 로컬 개발용 Dockerfile
├── docker-compose.yml           # 로컬 전체 스택 정의
├── .env.local                   # 로컬 환경변수 (git 제외)
├── requirements.txt
│
├── database.py                  # DB 세션 / 엔진 초기화
├── dependency.py                # FastAPI 의존성 주입 (DB, Auth 등)
│
├── api/                         # FastAPI 라우터
│   ├── company.py               # 회사/공고 관련 엔드포인트
│   ├── simulate.py              # 파이프라인 시뮬레이션
│   ├── worker.py                # 워커 제어 API
│   └── debug.py                 # 디버그용 엔드포인트
│
├── models/                      # Pydantic / SQLAlchemy 모델
│   ├── schemas.py               # 요청/응답 스키마 (Pydantic)
│   ├── database.py              # ORM 테이블 정의 (SQLAlchemy)
│   ├── skill_graph.py           # 스킬 그래프 모델
│   ├── extract.py               # 추출 결과 모델
│   ├── evaluation.py            # 평가 결과 모델
│   ├── event_queue.py           # 이벤트 큐 모델
│   ├── hardfilter.py            # 하드필터 결과 모델
│   └── debug_schemas.py         # 디버그용 스키마
│
├── signatures/                  # DSPy Signature 정의
│   ├── hardfilter.py            # 1차 필터링 (조건 기반)
│   ├── softmatch.py             # 2차 소프트 매칭 (유사도)
│   ├── interview.py             # 인터뷰 생성/평가
│   └── evaluation.py            # 최종 평가 시그니처
│
├── mq/                          # RabbitMQ 메시지 큐
│   ├── connection.py            # 커넥션 풀 관리
│   ├── queue.py                 # 큐 선언/바인딩
│   ├── producer.py              # 메시지 발행
│   ├── consumer.py              # 메시지 소비 (비동기)
│   └── handlers/
│       └── dispatcher.py        # 메시지 타입별 핸들러 라우팅
│
└── logs/                        # 로그 (컨테이너 볼륨 마운트)
```

---

## Pipeline Flow

```
[API 요청] → producer.py → [RabbitMQ: local-rabbitmq]
                                ↓
                          dispatcher.py
                         ↙     ↓      ↘
              hardfilter  softmatch  interview
              (DSPy sig)  (DSPy sig) (DSPy sig)
                                ↓
                          evaluation.py
                                ↓
                    [PostgreSQL + pgvector: db]
```

---

## Key Conventions

### DSPy Signatures (`signatures/`)
- 각 시그니처는 `dspy.Signature` 상속
- `hardfilter`: 지원 조건 미달 여부를 Boolean으로 판단
- `softmatch`: 임베딩 유사도 + LLM으로 soft 점수 산출
- `interview`: 직군별 인터뷰 질문 생성 및 답변 평가
- `evaluation`: 전체 후보자 종합 점수 산출

### 모델 분리 원칙
- `models/schemas.py` → API 요청/응답 (Pydantic)
- `models/database.py` → DB 테이블 (SQLAlchemy ORM)
- 두 모델을 혼용하지 않는다

### 비동기 처리
- `mq/consumer.py`는 `asyncio` + `aio-pika` 기반
- DB 세션은 `dependency.py`의 `get_db()`로 주입
- 워커 내부에서 직접 세션 생성 금지

### 벡터 검색
- pgvector 컬럼 타입: `Vector()` (모델 차원에 맞게 조정)
- 임베딩 생성: `sentence-transformers` 사용
- 유사도: cosine distance (`<=>` 연산자)

---

## Known Issues / Notes

- `.env.local`은 반드시 `.gitignore`에 포함
- `models/debug_schemas.py`는 개발 전용, 프로덕션 라우터에서 제외
- DSPy 모듈 컴파일 결과(`*.json`)는 `mlflow`로 버전 관리 권장
- pgvector 인덱스는 데이터 적재 후 `CREATE INDEX CONCURRENTLY` 실행
- `weiver-ai` 컨테이너는 `on-failure`만 재시작 → 에러 로그를 `./logs`에서 확인