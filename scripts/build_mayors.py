#!/usr/bin/env python3
"""선관위 당선인 원자료 → data/mayors.csv (2018~2026 기초단체장 임기·경력 분류).

입력: data/raw/nec_winners_2002_2025.tsv  (info.nec.go.kr 당선인명부, 2002~2025 동시지방선거·재보궐)
출력: data/mayors.csv

분류는 codebook/career_codebook.md의 규칙을 코드로 옮긴 것이다.
- 근거 텍스트: 해당 임기 당선 시점까지 그 사람이 낸 모든 당선 기록의 직업·경력(선관위 2줄 경력)
- 자기 지자체장 재임 사실((현)OO시장 등)은 지우고 판단한다
- 판정 우선순위: 국회의원 > 행정관료 > 지방직공무원 > 정치인(지방의원·보좌진·청와대·정당) > 전문직 > 기타
- 선관위 경력은 2줄뿐이라 자동 분류는 1차안이다. 수정은 data/career_overrides.csv에 적는다.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "nec_winners_2002_2025.tsv"
OVR = ROOT / "data" / "career_overrides.csv"
OUT = ROOT / "data" / "mayors.csv"

TERM_END = date(2026, 6, 30)
RENAME = {("인천", "남구"): "미추홀구"}  # 2018-07-01 개칭

R_NA = re.compile(r"국회의원|제\s*\d+(\s*[,·]\s*\d+)*\s*대\s*국회")
R_NA_STAFF = re.compile(r"국회[^()]*?(보좌관|비서관|비서|보좌)|의원\s*(보좌관|비서관)|보좌관")
R_BH = re.compile(r"청와대|대통령실|대통령비서실|인수위")
R_LOCAL_COUNCIL = re.compile(r"(도|시|군|구)\s*의회\s*(의원|의장|부의장)|(도|시|군|구)의회|의회\s*의원|도의원|시의원|군의원|구의원|광역의원|기초의원")
R_PARTY = re.compile(r"(당|도당|시당)\s*[^()]{0,12}(위원장|대변인|최고위원|사무총장|사무부총장|사무처장|부위원장|특보|고문)|"
                     r"당협|당원협의회|지역위원회|지역위원장|정책위|영입인재|선대위|선대본부|선거대책|선거대책본부|후보|"
                     r"정무부지사|정무부시장|정무특보|정무수석|노무현재단|대통령직속[^()]{0,20}위원")
PROVINCE = (r"(서울특별시|부산광역시|대구광역시|인천광역시|광주광역시|대전광역시|울산광역시|세종특별자치시|"
            r"경기도|강원도|강원특별자치도|충청북도|충청남도|전라북도|전북특별자치도|전라남도|경상북도|경상남도|제주특별자치도|"
            r"(서울|부산|대구|인천|광주|대전|울산)시청|(경기|강원|충북|충남|전북|전남|경북|경남|제주)도청?)")
MINISTRY = (r"(행정안전부|행정자치부|안전행정부|기획재정부|재정경제부|기획예산처|국토교통부|국토해양부|건설교통부|"
            r"산업통상자원부|지식경제부|산업자원부|농림축산식품부|농림수산식품부|농림부|해양수산부|환경부|보건복지부|"
            r"교육부|교육과학기술부|교육인적자원부|미래창조과학부|과학기술정보통신부|문화체육관광부|문화관광부|외교부|외교통상부|"
            r"통일부|법무부|국방부|여성가족부|고용노동부|노동부|중소벤처기업부|국무조정실|국무총리실|감사원|국가정보원|"
            r"법제처|국가보훈처|인사혁신처|행정중심복합도시건설청|[가-힣·]*지방국토관리청|[가-힣·]*(?<![시군구])청)")
R_SENIOR = re.compile(
    r"(?<!정무)(?<!경제)부시장|(?<!정무)부지사|부구청장|부군수|행정부시장|경제부시장|"
    r"차관|관리관|이사관|서기관|고위공무원|행정고시|행정고등고시|행시|기술고시|국회법제실장|의회사무처장|"
    r"대사(?!관\s*\()|공사참사관|(?<![구])청장|지방경찰청장|경찰서장|소방서장|세무서장|"
    rf"{MINISTRY}\s*[^()\s,]{{0,14}}(국장|실장|본부장|단장|정책관|기획관|담당관|대변인|감사관|차장|국무차장)|"
    rf"{PROVINCE}\s*[^()\s,]{{0,12}}\s?[^()\s,]{{0,8}}(국장|실장|본부장|단장|감사관|대변인)|"
    r"[1-3]급\s*공무원")
R_LOCAL_CIVIL = re.compile(
    r"지방공무원|읍장|면장|동장|공무원\s*\(?\s*\d+\s*년|(시|군|구)청\s*행정공무원|"
    r"[가-힣]{1,4}(시|군|(?<!연)구)(청)?\s*[^()\s,]{0,10}(국장|과장|실장|사업소장)")
R_PROF = re.compile(r"(?<!겸임)(?<!초빙)(?<!특임)(?<!객원)(?<!외래)교수|변호사|판사|검사|의사|한의사|치과|약사|회계사|세무사|법무사|"
                    r"변리사|감정평가사|건축사|기술사|연구원|연구위원|연구소장|박사\)?\s*연구|의료원장|병원장")


R_POLITICAL_APPT = re.compile(r"정무부지사|정무부시장|정무특보|정무수석|정무보좌|정무비서")


def clean(text: str) -> str:
    # 정무직(정무부시장 등)은 관료 신호에서 빼기 위해 표식을 바꿔 둔다
    return R_POLITICAL_APPT.sub(lambda m: "〔" + m.group(0) + "〕", text or "")


def classify(texts: list[str]) -> tuple[str, str, dict]:
    t = " ".join(clean(x) for x in texts)
    flags = {
        "국회경력여부": int(bool(R_NA.search(t) or R_NA_STAFF.search(t))),
        "지방의회경력여부": int(bool(R_LOCAL_COUNCIL.search(t))),
        "공무원경력여부": int(bool(R_SENIOR.search(t) or R_LOCAL_CIVIL.search(t))),
        "청와대경력여부": int(bool(R_BH.search(t))),
    }
    for label, rx in (("정치인", R_NA), ("행정관료", R_SENIOR), ("지방직공무원", R_LOCAL_CIVIL)):
        m = rx.search(t)
        if m:
            return label, m.group(0).strip(), flags
    for rx in (R_LOCAL_COUNCIL, R_NA_STAFF, R_BH, R_PARTY):
        m = rx.search(t)
        if m:
            return "정치인", m.group(0).strip(), flags
    m = R_PROF.search(t)
    if m:
        return "전문직", m.group(0).strip(), flags
    return "기타", "", flags


def main() -> None:
    d = pd.read_csv(RAW, sep="\t", dtype=str).fillna("")
    d["성명"] = d["성명"].str.replace(r"\s*\(.*$", "", regex=True).str.strip()
    d["생년월일"] = d["생년월일"].str.replace(r"[^0-9]", "", regex=True).str[:8]
    d["선거구"] = [RENAME.get((s, g), g) if dt >= "20180613" else g for s, g, dt in zip(d["시도"], d["선거구"], d["선거일"])]
    d["pid"] = d["성명"] + "|" + d["생년월일"]
    d = d.sort_values("선거일")

    # 2018-06-13 이후 당선으로 시작되는 임기만 (민선7기·8기 + 재보궐)
    ten = d[d["선거일"] >= "20180613"].copy()
    ten["임기시작"] = [
        date(int(x[:4]), 7, 1) if k == "동시지방선거" else date(int(x[:4]), int(x[4:6]), int(x[6:])) + timedelta(days=1)
        for x, k in zip(ten["선거일"], ten["구분"])
    ]
    ten = ten.sort_values(["시도", "선거구", "임기시작"])
    ten["임기종료"] = ten.groupby(["시도", "선거구"])["임기시작"].shift(-1).apply(
        lambda x: x - timedelta(days=1) if pd.notna(x) else TERM_END)

    rows = []
    for _, r in ten.iterrows():
        hist = d[(d["pid"] == r["pid"]) & (d["선거일"] <= r["선거일"])]
        texts = (hist["직업"] + " " + hist["경력"]).tolist()
        label, evidence, flags = classify(texts)
        prev_same = hist[(hist["선거일"] < r["선거일"]) & (hist["시도"] == r["시도"]) & (hist["선거구"] == r["선거구"])]
        first = hist.iloc[0]
        rows.append({
            "시도": r["시도"], "시군구": r["선거구"], "성명": r["성명"], "생년월일": r["생년월일"],
            "정당": r["정당"], "선거구분": r["구분"], "선거일": r["선거일"],
            "임기시작": r["임기시작"].isoformat(), "임기종료": r["임기종료"].isoformat(),
            "경력분류": label, "분류근거": evidence,
            "재선여부": int(len(prev_same) > 0), "선수": len(prev_same) + 1,
            **flags,
            "첫당선선거일": first["선거일"], "첫당선직업": first["직업"], "첫당선경력": first["경력"],
            "최근직업": r["직업"], "최근경력": r["경력"], "학력": r["학력"],
            "분류방식": "자동",
        })
    out = pd.DataFrame(rows)

    if OVR.exists():
        ov = pd.read_csv(OVR, dtype=str).fillna("")
        for _, o in ov.iterrows():
            m = (out["성명"] == o["성명"]) & (out["시군구"] == o["시군구"]) & (out["시도"] == o["시도"])
            if not m.any():
                print(f"[경고] override 대상 없음: {o['시도']} {o['시군구']} {o['성명']}")
            out.loc[m, "경력분류"] = o["경력분류"]
            out.loc[m, "분류근거"] = o.get("근거", "") or out.loc[m, "분류근거"]
            out.loc[m, "분류방식"] = "수정"

    out.to_csv(OUT, index=False, encoding="utf-8-sig")
    print(f"임기 {len(out)}건, 인물 {out[['성명', '생년월일']].drop_duplicates().shape[0]}명")
    print(out.drop_duplicates(["성명", "생년월일", "경력분류"])["경력분류"].value_counts().to_string())


if __name__ == "__main__":
    main()
