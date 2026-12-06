# 단체장 경력과 지자체 혁신평가 (mayor-career-innovation)

기초자치단체장(시장·군수·구청장)의 경력 배경이 행정안전부 **지방자치단체 혁신평가** 결과와 어떤 관계가 있는지 보는 패널 분석입니다.
**분석 페이지**: https://lloydknam.github.io/mayor-career-innovation/

## 데이터 (2018~2025 평가연도 × 226곳 = 1,808 지자체-연도)

| 파일 | 내용 | 출처 |
|---|---|---|
| `data/raw/grades_YYYY.txt` | 연도별 최우수·우수(2018·19 장려 포함) 기초단체 명단 원문 | 행안부 혁신평가 결과 보도자료 첨부(정책브리핑·행안부 누리집) |
| `data/innovation_grades.csv` | 위 명단의 CSV (평가연도·시도·시군구·평가군·등급·원등급·출처) | `scripts/build_grades.py` |
| `data/raw/nec_winners_2002_2025.tsv` | 구·시·군의 장 당선인 1,493건(직업·학력·경력) | 중앙선관위 선거통계시스템 당선인명부 |
| `data/mayors.csv` | 2018.7~2026.6 임기 475건·인물 400명, 경력 분류·보조 변수 | `scripts/build_mayors.py` |
| `data/career_overrides.csv` | 자동 분류 수동 수정(근거 포함) | 직접 기록 |
| `data/vacancies.csv` | 권한대행(공석) 기간 20건 | 보도·선관위 재보궐 |
| `outputs/panel.csv` | 분석 패널 | `scripts/analyze.py` |

검증: 연도·평가군별 우수기관 수가 보도자료의 공식 선정 수와 모두 일치합니다(예: 2025년 시 19·군 21·구 17).

## 실행

```bash
pip install -r requirements.txt
python3 scripts/build_grades.py   # 혁신평가 명단 → CSV
python3 scripts/build_mayors.py   # 선관위 원자료 → 단체장 임기·경력
python3 scripts/analyze.py        # 패널·회귀·차트·docs/data.json
```

## 방법

- **결과변수**: 혁신평가는 점수 없이 평가군(시·군·구)별 상위 약 25%만 발표 → `우수이상`(1/0).
- **단체장 매칭**: 평가연도 t의 실적기간(전년 12.1~당해 11.30) 끝인 **t년 11월 30일 재임자**. 2018·2022년은 7.1 교체로 실적기간이 두 단체장에 걸쳐 민감도 분석에서 뺍니다.
- **모형**: 선형확률모형. M1 경력, M2 +재선·정당, M3 +지자체 고정효과(같은 지자체에서 단체장이 바뀐 변화로 식별). 모두 연도×평가군 고정효과(상대평가 구조), 지자체 군집 표준오차.
- **경력 분류**: `codebook/career_codebook.md`.

## 첫 결과 (2026-12, 1,788 관측치)

- 경력별 우수기관 선정률: 행정관료 26.8%, 정치인 26.2%, 지방직공무원 18.3%, 전문직 19.4%, 기타 14.3%.
- 연도×평가군 고정효과를 넣으면 행정관료와 정치인 출신 차이는 사실상 0(+0.2%p, p=0.96). 기타(기업인·조합장 등) 출신만 −13%p(p=0.03).
- 정당 계열 차이(보수계 −17%p)는 지자체 고정효과를 넣으면 사라짐 → 지역 구성의 영향일 가능성.
- 상관관계이며 인과 해석에는 추가 설계(접전선거 RD, 단체장 교체 이벤트 스터디 등)가 필요합니다.

---
LLOYD'S BALCONY LAB* — *아직 실험 중 · with claude · [GitHub(@lloydknam)](https://github.com/lloydknam)
