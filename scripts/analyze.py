#!/usr/bin/env python3
"""단체장 경력 분류와 행정안전부 지방자치단체 혁신평가 등급의 관계 분석.

혁신평가는 전체 점수를 공개하지 않고, 평가군(광역·시·군·구)별 상대평가로
최우수·우수기관 명단만 발표한다. 따라서 결과변수는 등급(최우수=2, 우수=1, 미선정=0)과
우수 이상 선정 여부(1/0)를 쓴다.

입력
  data/mayors.csv             기초단체장 임기·경력 분류 (codebook/career_codebook.md)
  data/innovation_grades.csv  연도별 최우수·우수기관 명단 (미선정 기관은 넣지 않는다)

출력
  outputs/career_summary.csv, outputs/correlations.csv, outputs/panel.csv
  outputs/chart_career_rate.png, outputs/chart_admin_years.png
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
from matplotlib import font_manager  # noqa: E402
from scipy import stats  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "outputs"
DOCS = ROOT / "docs"

CAREER_ORDER = ["행정관료", "지방직공무원", "정치인", "전문직", "기타"]
GRADE_SCORE = {"최우수": 2, "우수": 1}
NUMERIC_VARS = ["행정경력년수", "지방의회경력년수"]
BINARY_VARS = ["국회경력여부", "재선여부"]
REF_DATE = "07-01"  # 평가연도 t: t년 7월 1일 기준 재임 단체장을 t년 단체장으로 본다
ADMIN_BINS = [-0.1, 0, 10, 20, 30, 60]
ADMIN_LABELS = ["0년", "1–10년", "11–20년", "21–30년", "31년+"]


def set_korean_font() -> None:
    for name in ("NanumGothic", "Noto Sans CJK KR", "Noto Sans KR", "AppleGothic", "Malgun Gothic"):
        if any(name in f.name for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False


def read_csv(path: Path) -> pd.DataFrame:
    # 공공데이터포털·엑셀 저장 CSV는 cp949인 경우가 많아 두 인코딩을 차례로 시도한다.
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


def eval_group(sigungu: str) -> str:
    """기초단체 평가군: 이름 끝 글자로 시·군·구를 가른다 (자치구만 기초 '구')."""
    return {"시": "시", "군": "군", "구": "구"}.get(str(sigungu).strip()[-1], "기타")


def build_panel() -> pd.DataFrame:
    mayors = read_csv(DATA / "mayors.csv")
    grades = read_csv(DATA / "innovation_grades.csv")
    check_columns(mayors, ["시도", "시군구", "성명", "임기시작", "임기종료", "경력분류"], "mayors.csv")
    check_columns(grades, ["평가연도", "시도", "시군구", "등급"], "innovation_grades.csv")

    bad = set(grades["등급"]) - set(GRADE_SCORE)
    if bad:
        raise SystemExit(f"[innovation_grades.csv] 등급은 최우수/우수만 허용됩니다: {bad}")
    dup = grades.duplicated(["평가연도", "시도", "시군구"])
    if dup.any():
        raise SystemExit(f"[innovation_grades.csv] 중복 행:\n{grades[dup]}")

    mayors["임기시작"] = pd.to_datetime(mayors["임기시작"])
    mayors["임기종료"] = pd.to_datetime(mayors["임기종료"])
    years = sorted(grades["평가연도"].unique())

    # 연도별로 기준일에 재임 중인 단체장을 모은다 → 226개 기초단체 × 연도 패널
    frames = []
    for year in years:
        ref = pd.Timestamp(f"{year}-{REF_DATE}")
        m = mayors[(mayors["임기시작"] <= ref) & (mayors["임기종료"] >= ref)].copy()
        m["평가연도"] = year
        frames.append(m)
    panel = pd.concat(frames, ignore_index=True)
    dup_m = panel.duplicated(["평가연도", "시도", "시군구"])
    if dup_m.any():
        raise SystemExit(f"[mayors.csv] 같은 날 재임자가 둘인 경우:\n{panel[dup_m]}")

    panel = panel.merge(grades[["평가연도", "시도", "시군구", "등급"]],
                        on=["평가연도", "시도", "시군구"], how="left", validate="one_to_one")

    # 명단에 있는데 단체장 패널에 없는 기관 = 이름 불일치(개칭·오타) 가능성
    keys = set(map(tuple, panel[["평가연도", "시도", "시군구"]].values))
    orphan = grades[[(r.평가연도, r.시도, r.시군구) not in keys for r in grades.itertuples()]]
    if len(orphan):
        print(f"[경고] 단체장 데이터와 맞지 않는 수상기관 {len(orphan)}건 (명칭 확인):")
        print(orphan.to_string(index=False))

    panel["등급"] = panel["등급"].fillna("미선정")
    panel["등급점수"] = panel["등급"].map(GRADE_SCORE).fillna(0).astype(int)
    panel["우수이상"] = (panel["등급점수"] >= 1).astype(int)
    panel["평가군"] = panel["시군구"].map(eval_group)

    # 상대평가라 연도·평가군마다 선정 비율이 다르다 → 연도×평가군 평균을 빼서 비교한다.
    cell = panel.groupby(["평가연도", "평가군"])
    panel["우수이상_편차"] = panel["우수이상"] - cell["우수이상"].transform("mean")
    panel["등급점수_편차"] = panel["등급점수"] - cell["등급점수"].transform("mean")
    return panel


def wilson_ci(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    half = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return (centre - half, centre + half)


def career_summary(panel: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for cat in CAREER_ORDER:
        sub = panel[panel["경력분류"] == cat]
        if sub.empty:
            continue
        k, n = int(sub["우수이상"].sum()), len(sub)
        lo, hi = wilson_ci(k, n)
        rows.append({
            "경력분류": cat, "관측치": n, "단체장수": sub["성명"].nunique(), "우수이상": k,
            "선정률": k / n, "CI하한": lo, "CI상한": hi,
            "선정률_조정편차": sub["우수이상_편차"].mean(),
            "최우수": int((sub["등급"] == "최우수").sum()),
        })
    return pd.DataFrame(rows).set_index("경력분류")


def correlations(panel: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for target in ("우수이상_편차", "등급점수_편차"):
        y = panel[target]
        for cat in CAREER_ORDER:
            x = (panel["경력분류"] == cat).astype(float)
            if x.nunique() < 2:
                continue
            r, p = stats.pearsonr(x, y)
            rows.append({"결과변수": target, "변수": f"경력={cat}", "방법": "점이연(더미)", "r": r, "p": p, "n": len(y)})
        for var in NUMERIC_VARS:
            if var in panel.columns:
                sub = panel[[var, target]].dropna()
                if sub[var].nunique() > 1 and len(sub) > 10:
                    rho, p = stats.spearmanr(sub[var], sub[target])
                    rows.append({"결과변수": target, "변수": var, "방법": "스피어만", "r": rho, "p": p, "n": len(sub)})
        for var in BINARY_VARS:
            if var in panel.columns:
                sub = panel[[var, target]].dropna()
                if sub[var].nunique() > 1 and len(sub) > 10:
                    r, p = stats.pearsonr(sub[var].astype(float), sub[target])
                    rows.append({"결과변수": target, "변수": var, "방법": "점이연(이진)", "r": r, "p": p, "n": len(sub)})
    return pd.DataFrame(rows)


def plot_career(summary: pd.DataFrame, overall: float, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 5))
    x = np.arange(len(summary))
    rate = summary["선정률"] * 100
    err = np.vstack([rate - summary["CI하한"] * 100, summary["CI상한"] * 100 - rate])
    ax.bar(x, rate, yerr=err, capsize=4, color="#4C78A8")
    ax.axhline(overall * 100, color="#E45756", linestyle="--", linewidth=1, label=f"전체 평균 {overall*100:.1f}%")
    ax.set_xticks(x)
    ax.set_xticklabels([f"{c}\n(n={n})" for c, n in zip(summary.index, summary["관측치"])])
    ax.set_ylabel("혁신평가 우수 이상 선정률 (%)")
    ax.set_title("단체장 경력별 혁신평가 우수기관 선정률 (95% 신뢰구간)")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def admin_bins(panel: pd.DataFrame) -> pd.DataFrame:
    if "행정경력년수" not in panel.columns or panel["행정경력년수"].notna().sum() == 0:
        return pd.DataFrame()
    b = pd.cut(panel["행정경력년수"], ADMIN_BINS, labels=ADMIN_LABELS)
    g = panel.groupby(b, observed=False)["우수이상"]
    return pd.DataFrame({"n": g.count(), "선정률": g.mean()})


def plot_admin(bins: pd.DataFrame, path: Path) -> None:
    if bins.empty:
        return
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.bar(range(len(bins)), bins["선정률"] * 100, color="#F58518")
    ax.set_xticks(range(len(bins)))
    ax.set_xticklabels([f"{i}\n(n={n})" for i, n in zip(bins.index, bins["n"])])
    ax.set_ylabel("우수 이상 선정률 (%)")
    ax.set_title("단체장 행정경력 구간별 혁신평가 우수기관 선정률")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def write_outputs(panel, summary, corr, bins) -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    overall = panel["우수이상"].mean()
    panel.to_csv(OUT / "panel.csv", index=False, encoding="utf-8-sig")
    summary.to_csv(OUT / "career_summary.csv", encoding="utf-8-sig")
    corr.to_csv(OUT / "correlations.csv", index=False, encoding="utf-8-sig")
    plot_career(summary, overall, OUT / "chart_career_rate.png")
    plot_admin(bins, OUT / "chart_admin_years.png")

    payload = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_obs": int(len(panel)),
        "n_mayors": int(panel["성명"].nunique()),
        "years": [int(y) for y in sorted(panel["평가연도"].unique())],
        "overall_rate": round(float(overall), 4),
        "career": [
            {"category": c, "n": int(r["관측치"]), "mayors": int(r["단체장수"]), "selected": int(r["우수이상"]),
             "top": int(r["최우수"]), "rate": round(float(r["선정률"]), 4),
             "ci_lo": round(float(r["CI하한"]), 4), "ci_hi": round(float(r["CI상한"]), 4),
             "adj_dev": round(float(r["선정률_조정편차"]), 4)}
            for c, r in summary.iterrows()
        ],
        "admin_bins": [
            {"bin": str(i), "n": int(r["n"]), "rate": None if pd.isna(r["선정률"]) else round(float(r["선정률"]), 4)}
            for i, r in bins.iterrows()
        ],
        "correlations": [
            {"target": r["결과변수"], "var": r["변수"], "method": r["방법"], "r": round(float(r["r"]), 3),
             "p": round(float(r["p"]), 4), "n": int(r["n"])}
            for _, r in corr.iterrows()
        ],
    }
    (DOCS / "data.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    set_korean_font()
    panel = build_panel()
    summary = career_summary(panel)
    corr = correlations(panel)
    bins = admin_bins(panel)
    write_outputs(panel, summary, corr, bins)
    print(summary.round(3).to_string())
    print(corr[corr["결과변수"] == "우수이상_편차"].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
