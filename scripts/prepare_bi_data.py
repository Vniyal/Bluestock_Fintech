import re
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent.parent if "__file__" in globals() else Path.cwd()
CANDIDATES = [Path.cwd(), HERE, Path.home()]
BASE = next((b for b in CANDIDATES if (b / "data" / "processed").exists()), None)
if BASE is None:
    raise FileNotFoundError("Could not find data/processed in " + ", ".join(str(b) for b in CANDIDATES)
                            + ". Set BASE = Path('/path/to/folder/containing/data') at the top of this script.")
PROC = BASE / "data" / "processed"
OUT = BASE / "bi_data"
OUT.mkdir(exist_ok=True)
print("using data from:", PROC)


def rd(name):
    return pd.read_csv(PROC / name)


def find_date_col(df, keys=("date", "month", "period", "as_of", "quarter")):
    for k in keys:
        for c in df.columns:
            if c == k:
                return c
    for k in keys:
        for c in df.columns:
            if k in c:
                return c
    return None


def with_date(df, month_start=False):
    df = df.copy()
    c = find_date_col(df)
    if c is None:
        return df
    d = pd.to_datetime(df[c], errors="coerce", format="mixed")
    if d.notna().mean() > 0.8:
        df["date"] = d.dt.to_period("M").dt.to_timestamp() if month_start else d
    return df


def with_year(df):
    df = df.copy()
    ycol = next((c for c in df.columns if c == "year"), None)
    if ycol is not None and pd.api.types.is_numeric_dtype(df[ycol]):
        df["year"] = df[ycol].astype(int)
        if "date" not in df.columns:
            df["date"] = pd.to_datetime(df["year"].astype(str) + "-12-31")
    elif "date" in df.columns:
        df["year"] = df["date"].dt.year
    return df


def iso(df):
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
    return df


fund = rd("01_fund_master.csv")
nav = rd("02_nav_history.csv")
aum = rd("03_aum_by_fund_house.csv")
sip = rd("04_monthly_sip_inflows.csv")
cat = rd("05_category_inflows.csv")
folio = rd("06_industry_folio_count.csv")
perf = rd("07_scheme_performance.csv")
txn = rd("08_investor_transactions.csv")
hold = rd("09_portfolio_holdings.csv")
bench = rd("10_benchmark_indices.csv")

nav["date"] = pd.to_datetime(nav["date"])
txn = with_date(txn)
txn["month_start"] = txn["date"].dt.to_period("M").dt.to_timestamp()
aum = with_year(with_date(aum))
sip = with_date(sip, month_start=True)
cat = with_date(cat, month_start=True)
folio = with_date(folio)
bench = with_date(bench)

tables = {
    "dim_fund": fund,
    "fact_nav": nav,
    "fact_transactions": txn,
    "fact_performance": perf,
    "fact_aum": aum,
    "sip_inflows": sip,
    "category_inflows": cat,
    "industry_folio_count": folio,
    "portfolio_holdings": hold,
    "benchmark_indices": bench,
}

date_series = [t["date"].dropna() for t in tables.values() if "date" in t.columns]
lo, hi = min(s.min() for s in date_series), max(s.max() for s in date_series)
cal = pd.DataFrame({"date": pd.date_range(lo.to_period("Y").start_time, hi.to_period("Y").end_time.normalize(), freq="D")})
cal["year"] = cal["date"].dt.year
cal["quarter"] = cal["date"].dt.quarter
cal["month_num"] = cal["date"].dt.month
cal["month_name"] = cal["date"].dt.strftime("%b")
cal["month_start"] = cal["date"].dt.to_period("M").dt.to_timestamp()
cal["year_month"] = cal["date"].dt.strftime("%Y-%m")
cal["day_of_week"] = cal["date"].dt.day_of_week
cal["is_weekend"] = (cal["day_of_week"] >= 5).astype(int)
fy = np.where(cal["month_num"] >= 4, cal["year"] + 1, cal["year"])
cal["fiscal_year"] = ["FY" + str(y % 100).zfill(2) for y in fy]
tables["dim_date"] = cal

sc_path = BASE / "outputs" / "fund_scorecard.csv"
if sc_path.exists():
    tables["fund_scorecard"] = pd.read_csv(sc_path)
else:
    print("note: outputs/fund_scorecard.csv not found; run the Performance_Analytics notebook to add the scorecard table")

try:
    b_name = next(c for c in bench.columns if any(k in c for k in ["index", "name"]))
    b_val = next(c for c in bench.columns if any(k in c for k in ["close", "value", "price", "level"]))
    wide_b = bench.pivot_table(index="date", columns=b_name, values=b_val).sort_index()

    def pick(key):
        norm = {c: re.sub(r"[^a-z0-9]", "", str(c).lower()) for c in wide_b.columns}
        exact = [c for c, n in norm.items() if n == key]
        return exact[0] if exact else next(c for c, n in norm.items() if key in n)

    n50, n100 = pick("nifty50"), pick("nifty100")
    bm = wide_b[[n50, n100]].copy()
    bm.columns = ["nifty50_close", "nifty100_close"]

    monthly = bm.groupby(bm.index.to_period("M")).last()
    monthly.index = monthly.index.to_timestamp()
    monthly.index.name = "date"
    tables["benchmark_monthly"] = monthly.reset_index()

    px = nav[nav["is_filled"] == 0].pivot(index="date", columns="amfi_code", values="nav")
    joined = px.join(bm, how="inner").dropna(subset=["nifty50_close", "nifty100_close"])
    base = joined.apply(lambda c: c.dropna().iloc[0])
    reb = joined / base * 100
    long = reb[px.columns].reset_index().melt(id_vars="date", var_name="amfi_code", value_name="nav_rebased").dropna()
    long = long.merge(reb[["nifty50_close", "nifty100_close"]].rename(columns={"nifty50_close": "nifty50_rebased", "nifty100_close": "nifty100_rebased"}).reset_index(), on="date")
    tables["nav_vs_benchmark"] = long
    print(f"benchmarks used: {n50} | {n100}; rebased to 100 on {joined.index.min().date()}")
except (StopIteration, KeyError) as e:
    print("WARNING: benchmark tables skipped:", e, "| columns:", bench.columns.tolist())

print(f"\n{'table':24s}{'rows':>9s}  columns")
for name, df in tables.items():
    iso(df).to_csv(OUT / f"{name}.csv", index=False)
    print(f"{name:24s}{len(df):9d}  {df.columns.tolist()}")
print("\nwritten to", OUT.resolve())
