from pathlib import Path

import numpy as np
import pandas as pd

PROC = Path("data/processed")
RF = 0.065
TD = 252
RISK_MAP = {}


def load_fund_table():
    nav = pd.read_csv(PROC / "02_nav_history.csv", parse_dates=["date"])
    funds = pd.read_csv(PROC / "01_fund_master.csv")
    perf = pd.read_csv(PROC / "07_scheme_performance.csv")

    if "risk_grade" in perf.columns:
        grade = perf[["amfi_code", "risk_grade"]]
    else:
        col = next(c for c in funds.columns if "risk" in c)
        grade = funds[["amfi_code", col]].rename(columns={col: "risk_grade"})

    t = nav[nav["is_filled"] == 0].sort_values(["amfi_code", "date"]).copy()
    t["r"] = t["nav"] / t.groupby("amfi_code")["nav"].shift(1) - 1
    stats = t.dropna(subset=["r"]).groupby("amfi_code")["r"].agg(["mean", "std"])
    stats["sharpe_ratio"] = (stats["mean"] - RF / TD) / stats["std"] * np.sqrt(TD)
    stats["ann_volatility"] = stats["std"] * np.sqrt(TD)

    keep = [c for c in ["amfi_code", "scheme_name", "fund_house", "category"] if c in funds.columns]
    return (funds[keep].merge(grade, on="amfi_code", how="left")
            .merge(stats[["sharpe_ratio", "ann_volatility"]].reset_index(), on="amfi_code", how="left"))


def recommend(risk_appetite, top_n=3):
    table = load_fund_table()
    key = str(risk_appetite).strip().lower()
    wanted = [g.lower() for g in RISK_MAP.get(key, [key])]
    match = table[table["risk_grade"].astype(str).str.strip().str.lower().isin(wanted)]
    if match.empty:
        grades = sorted(table["risk_grade"].dropna().astype(str).unique())
        raise ValueError(f"No funds with risk_grade {wanted}. Available grades: {grades}. Edit RISK_MAP at the top of recommender.py.")
    out = match.sort_values("sharpe_ratio", ascending=False).head(top_n).reset_index(drop=True)
    out.index = out.index + 1
    out.index.name = "rank"
    return out.round({"sharpe_ratio": 3, "ann_volatility": 4})


if __name__ == "__main__":
    choice = input("Risk appetite (Low / Moderate / High): ")
    print(recommend(choice).to_string())
