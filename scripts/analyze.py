#!/usr/bin/env python3
"""단체장 경력과 행정안전부 지방자치단체 혁신평가 결과의 관계 분석.

혁신평가는 점수를 공개하지 않고 평가군(시·군·구)별 상위 약 25%를 우수(최우수 포함) 기관으로만 발표한다.
결과변수: 우수이상(1/0), 등급점수(최우수 2, 우수 1, 미선정 0).

입력
  data/mayors.csv             scripts/build_mayors.py 결과 (임기·경력 분류)
  data/innovation_grades.csv  scripts/build_grades.py 결과 (연도별 우수기관 명단)
  data/vacancies.csv          단체장 공석(권한대행) 기간
출력
  outputs/panel.csv, outputs/career_summary.csv, outputs/regressions.csv, outputs/*.png
  docs/data.json (분석 페이지용 전체 데이터)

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
import statsmodels.formula.api as smf  # noqa: E402
from matplotlib import font_manager  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"

CAREER_ORDER = ["행정관료", "지방직공무원", "정치인", "전문직", "기타"]
GRADE_SCORE = {"최우수": 2, "우수": 1}
REF_MMDD = "11-30"          # 평가 실적기간(전년 12.1~당해 11.30)의 끝 → 그 날 재임 단체장을 해당 연도 단체장으로 본다
TRANSITION_YEARS = {2018, 2022}  # 7.1 단체장 교체로 실적기간이 두 단체장에 걸친 해
SIDO_FIX = {("대구", "군위군"): "경북"}  # 2023.7 대구 편입 → 분석은 경북 기준으로 통일
YEARS = list(range(2018, 2026))


def set_korean_font() -> None:
    for name in ("NanumGothic", "Noto Sans CJK KR", "Noto Sans KR", "AppleGothic", "Malgun Gothic"):
        if any(name in f.name for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False


def read_csv(path: Path) -> pd.DataFrame:
    for enc in ("utf-8-sig", "cp949"):
        try:
            return pd.read_csv(path, encoding=enc, dtype=str).fillna("")
        except UnicodeDecodeError:
            continue
    raise SystemExit(f"인코딩을 판별할 수 없습니다: {path}")


def party_bloc(p: str) -> str:
    if "민주" in p:
        return "민주계"
    if any(k in p for k in ("국민의힘", "자유한국당", "미래통합당", "새누리당", "한나라당")):
        return "보수계"
    if "무소속" in p:
        return "무소속"
    return "기타정당"


def eval_group(sg: str) -> str:
    return {"시": "시", "군": "군", "구": "구"}.get(sg.strip()[-1], "기타")


def build_panel() -> pd.DataFrame:
    mayors = read_csv(DATA / "mayors.csv")
    grades = read_csv(DATA / "innovation_grades.csv")
    vac = read_csv(DATA / "vacancies.csv")
    for df in (mayors, grades, vac):
        df["시도"] = [SIDO_FIX.get((s, g), s) for s, g in zip(df["시도"], df["시군구"])]
    grades["평가연도"] = grades["평가연도"].astype(int)
    mayors["임기시작"] = pd.to_datetime(mayors["임기시작"])
    mayors["임기종료"] = pd.to_datetime(mayors["임기종료"])
    vac["공석시작"] = pd.to_datetime(vac["공석시작"])
    vac["공석종료"] = pd.to_datetime(vac["공석종료"])

    units = mayors[["시도", "시군구"]].drop_duplicates()
    rows = []
    for year in YEARS:
        ref = pd.Timestamp(f"{year}-{REF_MMDD}")
        on = mayors[(mayors["임기시작"] <= ref) & (mayors["임기종료"] >= ref)]
        on = on.set_index(["시도", "시군구"])
        if on.index.duplicated().any():
            raise SystemExit(f"{year}: 같은 날 재임자 중복 {on.index[on.index.duplicated()].tolist()}")
        v = vac[(vac["공석시작"] <= ref) & (vac["공석종료"] >= ref)]
        vmap = {(r.시도, r.시군구): r.확실성 for r in v.itertuples()}
        for u in units.itertuples(index=False):
            key = (u.시도, u.시군구)
            m = on.loc[key] if key in on.index else None
            rows.append({
                "평가연도": year, "시도": u.시도, "시군구": u.시군구, "평가군": eval_group(u.시군구),
                "공석": vmap.get(key, ""),
                **({k: m[k] for k in ["성명", "정당", "경력분류", "분류근거", "재선여부", "선수", "국회경력여부",
                                     "지방의회경력여부", "공무원경력여부", "청와대경력여부", "선거구분", "분류방식"]}
                   if m is not None else {}),
            })
    panel = pd.DataFrame(rows)

    g = grades.set_index(["평가연도", "시도", "시군구"])
    keys = list(zip(panel["평가연도"], panel["시도"], panel["시군구"]))
    panel["등급"] = [g.loc[k, "등급"] if k in g.index else "미선정" for k in keys]
    panel["원등급"] = [g.loc[k, "원등급"] if k in g.index else "미선정" for k in keys]
    orphan = set(g.index) - set(keys)
    if orphan:
        raise SystemExit(f"단체장 데이터와 맞지 않는 수상기관: {sorted(orphan)}")

    panel["등급점수"] = panel["등급"].map(GRADE_SCORE).fillna(0).astype(int)
    panel["우수이상"] = (panel["등급점수"] >= 1).astype(int)
    panel["정당계열"] = panel["정당"].fillna("").map(party_bloc)
    for c in ["재선여부", "선수", "국회경력여부", "지방의회경력여부", "공무원경력여부", "청와대경력여부"]:
        panel[c] = pd.to_numeric(panel[c], errors="coerce")
    panel["전환연도"] = panel["평가연도"].isin(TRANSITION_YEARS).astype(int)
    panel["분석포함"] = ((panel["공석"] == "") & panel["경력분류"].isin(CAREER_ORDER)).astype(int)
    cell = panel.groupby(["평가연도", "평가군"])
    panel["우수이상_편차"] = panel["우수이상"] - cell["우수이상"].transform("mean")
    return panel


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    d = 1 + z**2 / n
    c = (p + z**2 / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / d
    return (c - h, c + h)


def career_summary(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for cat in CAREER_ORDER:
        s = df[df["경력분류"] == cat]
        k, n = int(s["우수이상"].sum()), len(s)
        lo, hi = wilson(k, n)
        rows.append({"경력분류": cat, "관측치": n, "지자체수": s[["시도", "시군구"]].drop_duplicates().shape[0],
                     "단체장수": s["성명"].nunique(), "우수이상": k, "최우수": int((s["등급"] == "최우수").sum()),
                     "선정률": k / n if n else np.nan, "CI하한": lo, "CI상한": hi,
                     "조정편차": s["우수이상_편차"].mean()})
    return pd.DataFrame(rows).set_index("경력분류")


def within_fit(sd: pd.DataFrame, formula: str):
    """지자체 FE + 연도×평가군 FE를 교대 차감(alternating projections)으로 흡수한 뒤 OLS.
    식별은 같은 지자체 안에서 단체장(경력)이 바뀐 변화에서 나온다."""
    import patsy
    y, X = patsy.dmatrices(formula, sd, return_type="dataframe")
    X = X.drop(columns="Intercept")
    Z = pd.concat([y, X], axis=1)
    units, cells = sd.loc[Z.index, "unit"], sd.loc[Z.index, "cell"]
    for _ in range(200):
        prev = Z.copy()
        Z = Z - Z.groupby(units).transform("mean")
        Z = Z - Z.groupby(cells).transform("mean")
        if np.abs(Z - prev).to_numpy().max() < 1e-10:
            break
    Z = Z.loc[:, Z.abs().sum() > 1e-9]  # 지자체 안에서 변화가 없는 변수 제거
    import statsmodels.api as sm
    return sm.OLS(Z.iloc[:, 0], Z.iloc[:, 1:]).fit(cov_type="cluster", cov_kwds={"groups": units})


def regressions(df: pd.DataFrame) -> pd.DataFrame:
    """선형확률모형. 평가연도×평가군 고정효과(상대평가 구조 반영), 지자체 군집 표준오차. 기준범주: 정치인."""
    d = df.copy()
    d["cell"] = d["평가연도"].astype(str) + "_" + d["평가군"]
    d["unit"] = d["시도"] + "_" + d["시군구"]
    d["career"] = pd.Categorical(d["경력분류"], categories=["정치인", "행정관료", "지방직공무원", "전문직", "기타"])
    d["party"] = pd.Categorical(d["정당계열"], categories=["민주계", "보수계", "무소속", "기타정당"])
    specs = {
        "M1 경력": ("우수이상 ~ C(career) + C(cell)", False),
        "M2 +재선·정당": ("우수이상 ~ C(career) + 재선여부 + C(party) + C(cell)", False),
        "M3 +지자체FE": ("우수이상 ~ C(career) + 재선여부 + C(party)", True),
    }
    samples = {"전체": d, "전환연도 제외": d[d["전환연도"] == 0]}
    out = []
    for sname, sd in samples.items():
        for mname, (f, twoway) in specs.items():
            if twoway:
                fit = within_fit(sd, f)
            else:
                fit = smf.ols(f, data=sd).fit(cov_type="cluster", cov_kwds={"groups": sd["unit"]})
            ci = fit.conf_int()
            for term in fit.params.index:
                if term.startswith(("C(career)", "C(party)")) or term == "재선여부":
                    label = (term.replace("C(career)[T.", "경력:").replace("C(party)[T.", "정당:").rstrip("]"))
                    out.append({"표본": sname, "모형": mname, "변수": label, "계수": fit.params[term],
                                "CI하한": ci.loc[term, 0], "CI상한": ci.loc[term, 1], "p": fit.pvalues[term],
                                "n": int(fit.nobs), "R2": fit.rsquared})
    return pd.DataFrame(out)


def plot_career(summary: pd.DataFrame, overall: float, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 5))
    x = np.arange(len(summary))
    rate = summary["선정률"] * 100
    err = np.vstack([rate - summary["CI하한"] * 100, summary["CI상한"] * 100 - rate])
    ax.bar(x, rate, yerr=err, capsize=4, color="#4C78A8")
    ax.axhline(overall * 100, color="#E45756", linestyle="--", linewidth=1, label=f"전체 {overall*100:.1f}%")
    ax.set_xticks(x)
    ax.set_xticklabels([f"{c}\n(n={n})" for c, n in zip(summary.index, summary["관측치"])])
    ax.set_ylabel("우수 이상 선정률 (%)")
    ax.set_title("단체장 경력별 혁신평가 우수기관 선정률 (2018~2025, 95% CI)")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    set_korean_font()
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    panel = build_panel()
    panel.to_csv(OUT / "panel.csv", index=False, encoding="utf-8-sig")
    a = panel[panel["분석포함"] == 1]
    summary = career_summary(a)
    reg = regressions(a)
    summary.to_csv(OUT / "career_summary.csv", encoding="utf-8-sig")
    reg.to_csv(OUT / "regressions.csv", index=False, encoding="utf-8-sig")
    plot_career(summary, a["우수이상"].mean(), OUT / "chart_career_rate.png")

    by_year = (a.groupby(["평가연도", "경력분류"])["우수이상"].agg(["sum", "count"]).reset_index())
    flags = []
    for f in ["국회경력여부", "지방의회경력여부", "공무원경력여부", "청와대경력여부", "재선여부"]:
        for v in (0, 1):
            s = a[a[f] == v]
            flags.append({"flag": f, "v": v, "n": len(s), "k": int(s["우수이상"].sum())})
    party = a.groupby("정당계열")["우수이상"].agg(["sum", "count"]).reset_index()
    group = a.groupby(["평가군", "경력분류"])["우수이상"].agg(["sum", "count"]).reset_index()

    cols = ["평가연도", "시도", "시군구", "평가군", "성명", "정당", "정당계열", "경력분류", "분류근거", "재선여부",
            "선수", "국회경력여부", "지방의회경력여부", "공무원경력여부", "청와대경력여부", "등급", "원등급", "공석", "분석포함"]
    payload = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "years": YEARS, "careers": CAREER_ORDER, "ref": REF_MMDD,
        "n_obs": int(len(a)), "n_units": int(a[["시도", "시군구"]].drop_duplicates().shape[0]),
        "n_mayors": int(a[["성명", "시군구"]].drop_duplicates().shape[0]),
        "overall_rate": round(float(a["우수이상"].mean()), 4),
        "excluded": int((panel["분석포함"] == 0).sum()),
        "career": [{"category": c, "n": int(r["관측치"]), "units": int(r["지자체수"]), "mayors": int(r["단체장수"]),
                    "selected": int(r["우수이상"]), "top": int(r["최우수"]), "rate": round(float(r["선정률"]), 4),
                    "ci_lo": round(float(r["CI하한"]), 4), "ci_hi": round(float(r["CI상한"]), 4),
                    "adj": round(float(r["조정편차"]), 4)} for c, r in summary.iterrows()],
        "by_year": by_year.rename(columns={"평가연도": "y", "경력분류": "c", "sum": "k", "count": "n"}).to_dict("records"),
        "by_group": group.rename(columns={"평가군": "g", "경력분류": "c", "sum": "k", "count": "n"}).to_dict("records"),
        "party": party.rename(columns={"정당계열": "p", "sum": "k", "count": "n"}).to_dict("records"),
        "flags": flags,
        "regressions": [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}
                        for r in reg.to_dict("records")],
        "columns": cols,
        "rows": panel[cols].fillna("").astype(str).values.tolist(),
    }
    (DOCS / "data.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"패널 {len(panel)}행, 분석 {len(a)}행 (제외 {payload['excluded']})")
    print(summary.round(3).to_string())
    print(reg[(reg["표본"] == "전체")].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
