#!/usr/bin/env python3
"""data/raw/grades_YYYY.txt(행안부 보도자료 명단 원문) → data/innovation_grades.csv.

원문 파일 형식
  # 주석(출처 등)
  최우수: 시도 시군구, ...   (기초만)
  광역: ...                   (분석에서 제외, 기록용)
  시: 시도 시군구, ...
  군: ...
  구: ...

광역은 기록만 하고 CSV에는 기초(시·군·구)만 담는다.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "innovation_grades.csv"

# 원문 평가군별 선정 수(보도자료 기준). 검증용.
OFFICIAL = {
    2018: {"시": 19, "군": 21, "구": 18},
    2019: {"시": 19, "군": 21, "구": 18},
    2020: {"시": 19, "군": 21, "구": 18},
    2021: {"시": 19, "군": 21, "구": 16},
    2022: {"시": 19, "군": 21, "구": 17},
    2023: {"시": 19, "군": 21, "구": 17},
    2024: {"시": 19, "군": 21, "구": 17},
    2025: {"시": 19, "군": 21, "구": 17},
}


def parse(path: Path) -> list[dict]:
    year = int(re.search(r"(\d{4})", path.stem).group(1))
    src = ""
    top: set[tuple[str, str]] = set()
    orig_good: set[tuple[str, str]] | None = None  # 3단계(최우수/우수/장려) 연도에만 존재
    groups: dict[str, list[tuple[str, str]]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            m = re.search(r"newsId=(\d+)", line)
            u = re.search(r"(https://\S+)", line)
            if u and not src:
                src = u.group(1)
            elif m and not src:
                src = f"https://www.korea.kr/briefing/pressReleaseView.do?newsId={m.group(1)}"
            continue
        head, _, body = line.partition(":")
        if head == "광역":
            continue
        items = [x.strip() for x in body.split(",") if x.strip()]
        pairs = []
        for it in items:
            parts = it.split()
            if len(parts) != 2:
                raise SystemExit(f"{path.name}: '{it}' 는 '시도 시군구' 형식이 아닙니다")
            pairs.append((parts[0], parts[1]))
        if head == "최우수":
            top = set(pairs)
        elif head == "원등급_우수":
            orig_good = set(pairs)
        elif head in ("시", "군", "구"):
            groups[head] = pairs

    rows = []
    for grp, pairs in groups.items():
        exp = (OFFICIAL.get(year) or {}).get(grp)
        if exp is not None and exp != len(pairs):
            raise SystemExit(f"{year} {grp}: 공식 {exp}곳인데 {len(pairs)}곳 입력")
        if len(set(pairs)) != len(pairs):
            raise SystemExit(f"{year} {grp}: 중복 기관")
        for sd, sg in pairs:
            if (sd, sg) in top:
                grade = orig = "최우수"
            else:
                grade = "우수"
                orig = "우수" if orig_good is None or (sd, sg) in orig_good else "장려"
            rows.append({"평가연도": year, "시도": sd, "시군구": sg, "평가군": grp,
                         "등급": grade, "원등급": orig, "출처": src})
    missing_top = top - {(r["시도"], r["시군구"]) for r in rows}
    if missing_top:
        raise SystemExit(f"{year}: 최우수 기관이 명단에 없음 {missing_top}")
    return rows


def main() -> None:
    rows = []
    for p in sorted(RAW.glob("grades_*.txt")):
        rows.extend(parse(p))
    with OUT.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["평가연도", "시도", "시군구", "평가군", "등급", "원등급", "출처"])
        w.writeheader()
        w.writerows(rows)
    by_year: dict[int, int] = {}
    for r in rows:
        by_year[r["평가연도"]] = by_year.get(r["평가연도"], 0) + 1
    print("연도별 기초 우수기관 수:", dict(sorted(by_year.items())))


if __name__ == "__main__":
    main()
