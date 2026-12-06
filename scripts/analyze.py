#!/usr/bin/env python3
"""단체장 경력 분류와 지자체 혁신평가 점수의 관계 분석.

입력
  data/mayors.csv      단체장 임기·경력 분류 (codebook/career_codebook.md 참고)
  data/innovation.csv  행정안전부 지방자치단체 혁신평가 결과 (연도·시군구별)

출력
  outputs/career_summary.csv, outputs/correlations.csv
  outputs/chart_career_score.png, outputs/chart_scatter.png
  docs/data.json (분석 페이지용)

실행: python3 scripts/analyze.py
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "outputs"
DOCS = ROOT / "docs"

CAREER_ORDER = ["행정관료", "지방직공무원", "정치인", "전문직", "기타"]
NUMERIC_VARS = ["행정경력년수", "지방의회경력년수"]
BINARY_VARS = ["국회경력여부", "재선여부"]
REF_DATE = "07-01"  # 평가연도 t: t년 7월 1일 기준 재임 단체장을 t년 단체장으로 본다

INNOV_COLS = ["평가연도", "시군구코드", "시군구", "종합점수"]


def read_csv(path: Path) -> pd.DataFrame:
    # 공공데이터포털 CSV는 cp949인 경우가 많아 인코딩을 자동으로 시도한다.
    for enc in ("utf-8-sig", "cp949"):
        try:
            return pd.read_csv(path, encoding=enc, dtype={"시군구코드": str})
        except UnicodeDecodeError:
            continue
    raise SystemExit(f"인코딩을 판별할 수 없습니다: {path}")


def check_columns(df: pd.DataFrame, required: list[str], name: str) -> None:
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise SystemExit(f"[{name}] 필수 열이 없습니다: {missing}")


def build_panel() -> pd.DataFrame:
    mayors = read_csv(DATA / "mayors.csv")
    innov = read_csv(DATA / "innovation.csv")
    check_columns(mayors, ["시군구코드", "성명", "임기시작", "임기종료", "경력분류"], "mayors.csv")
    check_columns(innov, INNOV_COLS, "innovation.csv")

    mayors["임기시작"] = pd.to_datetime(mayors["임기시작"])
    mayors["임기종료"] = pd.to_datetime(mayors["임기종료"])

    # 연도별로 기준일에 재임 중인 단체장을 붙인다.
    frames = []
    for year in sorted(innov["평가연도"].unique()):
        ref = pd.Timestamp(f"{year}-{REF_DATE}")
        m = mayors[(mayors["임기시작"] <= ref) & (mayors["임기종료"] >= ref)].copy()
        m["평가연도"] = year
        frames.append(m)
    panel_m = pd.concat(frames, ignore_index=True)

    panel = innov.merge(
        panel_m.drop(columns=[c for c in ["시군구"] if c in panel_m.columns]),
        on=["평가연도", "시군구코드"],
        how="left",
        validate="one_to_one",
    )
    unmatched = panel["경력분류"].isna().sum()
    if unmatched:
        print(f"[경고] 단체장 매칭 실패 {unmatched}건 (시군구코드·임기 확인 필요)")

    # 연도 효과 제거: 같은 해 평가 내 편차로 비교해야 연도별 점수 수준 차이가 섞이지 않는다.
    panel["점수_년내편차"] = panel["종합점수"] - panel.groupby("평가연도")["종합점수"].transform("mean")
    return panel.dropna(subset=["경력분류"])


def career_summary(panel: pd.DataFrame) -> pd.DataFrame:
    g = panel.groupby("경력분류")["점수_년내편차"]
    summary = pd.DataFrame({"n": g.count(), "평균편차": g.mean(), "표준편차": g.std()})
    summary["95%CI"] = 1.96 * summary["표준편차"] / np.sqrt(summary["n"])
    return summary.reindex([c for c in CAREER_ORDER if c in summary.index])


def correlations(panel: pd.DataFrame) -> pd.DataFrame:
    rows = []
    y = panel["점수_년내편차"]

    # 범주형: 범주 더미와 점수 편차의 점이연 상관(= 피어슨)
    for cat in CAREER_ORDER:
        if cat not in set(panel["경력분류"]):
            continue
        x = (panel["경력분류"] == cat).astype(float)
        r, p = stats.pearsonr(x, y)
        rows.append({"변수": f"경력={cat}", "유형": "더미", "r": r, "p": p, "n": len(panel)})

    # 연속형: 스피어만 순위상관
    for var in NUMERIC_VARS:
        if var in panel.columns and panel[var].nunique() > 1 and panel[var].notna().sum() > 10:
            sub = panel[[var, "점수_년내편차"]].dropna()
            rho, p = stats.spearmanr(sub[var], sub["점수_년내편차"])
            rows.append({"변수": var, "유형": "연속(Spearman)", "r": rho, "p": p, "n": len(sub)})

    # 이진: 점이연 상관
    for var in BINARY_VARS:
        if var in panel.columns and panel[var].nunique() > 1 and panel[var].notna().sum() > 10:
            sub = panel[[var, "점수_년내편차"]].dropna()
            r, p = stats.pearsonr(sub[var].astype(float), sub["점수_년내편차"])
            rows.append({"변수": var, "유형": "이진", "r": r, "p": p, "n": len(sub)})

    return pd.DataFrame(rows)


def plot_career(summary: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 5))
    x = np.arange(len(summary))
    ax.bar(x, summary["평균편차"], yerr=summary["95%CI"], capsize=4, color="#4C78A8")
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{i}\n(n={n})" for i, n in zip(summary.index, summary["n"])])
    ax.set_ylabel("혁신평가 종합점수 (해당 연도 평균 대비 편차)")
    ax.set_title("단체장 경력 분류별 혁신평가 점수 편차 (95% 신뢰구간)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_scatter(panel: pd.DataFrame, path: Path) -> None:
    if "행정경력년수" not in panel.columns:
        return
    sub = panel[["행정경력년수", "점수_년내편차"]].dropna()
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(sub["행정경력년수"], sub["점수_년내편차"], alpha=0.4, s=16, color="#F58518")
    if len(sub) > 2:
        slope, intercept = np.polyfit(sub["행정경력년수"], sub["점수_년내편차"], 1)
        xs = np.linspace(sub["행정경력년수"].min(), sub["행정경력년수"].max(), 50)
        ax.plot(xs, slope * xs + intercept, color="black", linewidth=1.2)
    ax.axhline(0, color="grey", linewidth=0.8)
    ax.set_xlabel("행정경력(년)")
    ax.set_ylabel("혁신평가 점수 편차")
    ax.set_title("행정경력과 혁신평가 점수 (연도 효과 제거)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def write_outputs(panel: pd.DataFrame, summary: pd.DataFrame, corr: pd.DataFrame) -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    summary.to_csv(OUT / "career_summary.csv", encoding="utf-8-sig")
    corr.to_csv(OUT / "correlations.csv", index=False, encoding="utf-8-sig")
    plot_career(summary, OUT / "chart_career_score.png")
    plot_scatter(panel, OUT / "chart_scatter.png")

    payload = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_obs": int(len(panel)),
        "years": sorted(int(y) for y in panel["평가연도"].unique()),
        "career": [
            {"category": k, "n": int(r["n"]), "mean_dev": round(float(r["평균편차"]), 3),
             "ci95": round(float(r["95%CI"]), 3)}
            for k, r in summary.iterrows()
        ],
        "correlations": [
            {"var": r["변수"], "type": r["유형"], "r": round(float(r["r"]), 3),
             "p": round(float(r["p"]), 4), "n": int(r["n"])}
            for _, r in corr.iterrows()
        ],
    }
    (DOCS / "data.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    panel = build_panel()
    summary = career_summary(panel)
    corr = correlations(panel)
    write_outputs(panel, summary, corr)
    print(summary.round(3).to_string())
    print(corr.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
