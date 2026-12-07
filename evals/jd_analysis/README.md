# JD 분석 평가 세트 (WEI-16 ①)

`POSTING_JD_ANALYSIS_COMPLETED`의 JD 구조화 결과를 정답 라벨과 비교한다.

- `cases/`: 가상 회사로 만든 합성 JD 16건(커밋됨). 실제 공고에서 자주 보이는 함정을 하나 이상 담는다.
- `private/`: 사용자가 사람인·잡코리아 등에서 붙여넣은 실제 공고(git 무시). 형식은 `cases/`와 같다.
  실제 공고 원문은 저작권과 개인정보 문제로 커밋하지 않는다.

## 실행

```bash
python -m evals.jd_analysis.run --predictions preds.json --private
```

`preds.json`은 `{케이스 id: POSTING_JD_ANALYSIS_COMPLETED.data}`이다. 요건마다 원문 구간 `quote`를
함께 넣으면 매칭이 정확해진다. `quote` 없이 의역·번역된 `text`만 있으면 매칭이 불안정하다.

## 지표

| 지표 | 뜻 |
|---|---|
| `jd_status`, `insufficient_clean` | 본문 부족 판정과, 부족한 공고에서 요건을 지어내지 않았는지 |
| `job`, `role`, `experience_type`, `experience_years` | 정확 일치. 개발 외 직군의 `role`은 유사도 0.5 이상 |
| `requirements_required` / `_preferred` | 요건 단위 정밀도·재현율. 종류(필수/우대)가 틀리면 놓침 1 + 오탐 1 |
| `requirement_kind_accuracy` | 짝지어진 요건 중 필수/우대를 맞힌 비율 |
| `responsibility_leak_rate` | 예측 요건 중 주요업무 문장을 요건으로 옮긴 비율(알려진 주요 오류) |
| `tech_stack`, `tech_required`, `tech_level_accuracy` | 기술명 집합 정밀도·재현율, 필수 기술만의 정밀도·재현율, 수준 일치율 |
| `culture_in_jd` | JD 안의 인재상·일하는 방식을 찾았는지(기업 사이트 수집은 별도) |

## 라벨링 규칙

- `requirements[].text`는 JD 원문 구간을 거의 그대로 옮긴다. 검증기가 원문에 근거가 있는지 확인한다.
- "우대", "있으면 좋아요", "더 반가워요"는 위치와 상관없이 `PREFERRED`다. 자격요건 섹션 안에 있어도 마찬가지다.
- 주요업무 문장은 요건이 아니다. 주요업무에만 나온 기술은 `tech_stack`의 `MENTIONED`다.
- 자격요건 안의 경력 연수·학력·전공 줄("관련 경력 3년 이상", "학사 이상")도 `REQUIRED` 요건이다.
  경력 연수는 `experience_level`에도 반영한다. "학력 무관"처럼 제한이 없는 줄은 요건이 아니다.
- 요건으로 볼지 애매한 줄은 `ignorable`에 넣어 맞혀도 틀려도 점수에 반영하지 않는다.
- `tech_stack` 수준: `REQUIRED`는 자격요건 문장에 나온 기술, `PREFERRED`는 우대사항에만 나온 기술,
  `MENTIONED`는 주요업무·기술 태그·회사가 쓰는 스택 목록에만 나온 기술이다(자격요건 섹션 안의 스택 목록 포함).
  도메인 지식(블록체인, 금융 등)은 기술이 아니다.
- `culture_in_jd`: 인재상·핵심가치·일하는 방식·조직문화를 따로 설명하는 묶음(제목이 있거나 여러 줄)이 있으면 `true`.
  포지션·팀 소개 속 한 문장, 복지 항목 한 줄, 컬처핏 면접 안내만 있으면 `false`.
- `experience_level.type`: 신입 대상이거나 "신입 가능"이면 `ENTRY`, 경력 필수면 `EXPERIENCED`,
  "경력무관" 또는 "신입/경력"이면 `ANY`, 언급이 없으면 `UNKNOWN`.
- 기술명은 `models/skill_graph.py`의 스킬 그래프로 정규화해 비교한다. 별칭이 없어 틀리면 그래프에 별칭을 추가한다.
- 메뉴·복리후생·급여·전형절차·접수기간은 무시한다. 상세요강이 이미지뿐이거나 요건이 없으면 `INSUFFICIENT`.
