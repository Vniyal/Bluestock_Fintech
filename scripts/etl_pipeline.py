"""ETL pipeline for the Bluestock mutual fund capstone.

Extract: data/raw/*.csv
Transform: clean, standardise, validate (rejected rows are saved, never silently dropped)
Load: SQLite star schema (sql/schema.sql) at data/db/bluestock_mf.db
Verify: row counts and foreign keys. Exit code is 1 if anything failed.

Run from any folder: python scripts/etl_pipeline.py
"""
import re
import sys
import traceback
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text


def find_root():
    here = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
    for p in (here, here.parent, Path.cwd()):
        if (p / "data" / "raw").is_dir():
            return p
    sys.exit("data/raw not found. Put the raw CSVs in <project>/data/raw and run again.")


ROOT = find_root()
RAW, PROC, REJ = ROOT / "data" / "raw", ROOT / "data" / "processed", ROOT / "data" / "rejected"
DB_PATH = ROOT / "data" / "db" / "bluestock_mf.db"
REPORTS = ROOT / "reports"
SCHEMA = next((p for p in (ROOT / "sql" / "schema.sql", ROOT / "schema.sql") if p.is_file()), ROOT / "sql" / "schema.sql")

SOURCES = {
    "fund_master": "01_fund_master.csv",
    "nav_history": "02_nav_history.csv",
    "aum_by_fund_house": "03_aum_by_fund_house.csv",
    "monthly_sip_inflows": "04_monthly_sip_inflows.csv",
    "category_inflows": "05_category_inflows.csv",
    "industry_folio_count": "06_industry_folio_count.csv",
    "scheme_performance": "07_scheme_performance.csv",
    "investor_transactions": "08_investor_transactions.csv",
    "portfolio_holdings": "09_portfolio_holdings.csv",
    "benchmark_indices": "10_benchmark_indices.csv",
}
TABLES = {
    "fund_master": "dim_fund",
    "nav_history": "fact_nav",
    "investor_transactions": "fact_transactions",
    "scheme_performance": "fact_performance",
    "aum_by_fund_house": "fact_aum",
    "monthly_sip_inflows": "sip_inflows",
    "category_inflows": "category_inflows",
    "industry_folio_count": "industry_folio_count",
    "portfolio_holdings": "portfolio_holdings",
    "benchmark_indices": "benchmark_indices",
}
LOAD_ORDER = ["fund_master", "nav_history", "investor_transactions", "scheme_performance", "aum_by_fund_house",
              "monthly_sip_inflows", "category_inflows", "industry_folio_count", "portfolio_holdings",
              "benchmark_indices"]

VALID_KYC = {"Verified", "Pending", "Rejected"}
ER_MIN, ER_MAX = 0.1, 2.5
Z_THRESHOLD = 3.0
TYPE_MAP = {
    "sip": "SIP", "systematicinvestmentplan": "SIP",
    "lumpsum": "Lumpsum", "lumpsump": "Lumpsum", "onetime": "Lumpsum", "buy": "Lumpsum",
    "purchase": "Lumpsum",
    "redemption": "Redemption", "redeem": "Redemption", "sell": "Redemption", "withdrawal": "Redemption",
}

LOG, ERRORS = [], []


def log(msg):
    print(msg)
    LOG.append(msg)


def fail(msg):
    print("ERROR: " + msg)
    LOG.append("ERROR: " + msg)
    ERRORS.append(msg)


def find_raw(fn):
    for folder in (RAW, ROOT):
        hits = [p for p in folder.glob(f"*{fn}") if "(1)" not in p.name]
        if hits:
            return max(hits, key=lambda p: p.stat().st_mtime)
    raise FileNotFoundError(f"No file ending in '{fn}' found in {RAW}")


def snake(c):
    return re.sub(r"_+", "_", re.sub(r"[^0-9a-zA-Z]+", "_", str(c).strip().lower())).strip("_")


def prep(df):
    df = df.copy()
    df.columns = [snake(c) for c in df.columns]
    for c in [c for c in df.columns if pd.api.types.is_string_dtype(df[c]) or df[c].dtype == object]:
        df[c] = df[c].astype("string").str.strip().replace({"": pd.NA, "nan": pd.NA, "None": pd.NA, "NULL": pd.NA})
    return df


def pick(df, *cands, required=True, table=""):
    for c in cands:
        if c in df.columns:
            return c
    if required:
        raise KeyError(f"[{table}] none of {cands} found. Columns are: {list(df.columns)}")
    return None


def parse_dates(s):
    s = s.astype("string").str.strip()
    out = pd.to_datetime(s, format="%Y-%m-%d", errors="coerce")
    rest = out.isna() & s.notna()
    if rest.any():
        out[rest] = pd.to_datetime(s[rest], dayfirst=True, errors="coerce", format="mixed")
    return out


def to_num(s):
    s = s.astype("string").str.replace(r"[,\u20b9%\s]|Rs\.?", "", regex=True)
    return pd.to_numeric(s, errors="coerce")


def save_rejects(name, df, reason):
    if len(df):
        REJ.mkdir(parents=True, exist_ok=True)
        df.assign(reject_reason=reason).to_csv(REJ / f"{name}_{reason}.csv", index=False)
        log(f"  [{name}] rejected {len(df)} rows: {reason}")


def clean_nav(raw):
    df = prep(raw)
    code = pick(df, "amfi_code", "scheme_code", "code", table="nav")
    dcol = pick(df, "date", "nav_date", table="nav")
    ncol = pick(df, "nav", "net_asset_value", table="nav")
    df = df.rename(columns={code: "amfi_code", dcol: "date", ncol: "nav"})[["amfi_code", "date", "nav"]]
    log(f"[nav_history] source rows: {len(raw)}")

    df["amfi_code"] = pd.to_numeric(df["amfi_code"], errors="coerce").astype("Int64")
    df["date"] = parse_dates(df["date"])
    df["nav"] = to_num(df["nav"])

    bad = df["amfi_code"].isna() | df["date"].isna()
    save_rejects("nav_history", raw[bad.values], "bad_code_or_date")
    df = df[~bad]

    bad = df["nav"] <= 0
    save_rejects("nav_history", df[bad], "nav_not_positive")
    df = df[~bad]

    df = df.sort_values(["amfi_code", "date"])
    dups = df.duplicated(["amfi_code", "date"], keep="last")
    log(f"  duplicates (amfi_code,date) removed: {int(dups.sum())}")
    df = df[~dups]

    parts = []
    for code_, g in df.groupby("amfi_code"):
        g = g.set_index("date")[["nav"]]
        g = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="D"))
        g["is_filled"] = g["nav"].isna().astype(int)
        g["nav"] = g["nav"].ffill()
        g.index.name = "date"
        g = g.reset_index()
        g.insert(0, "amfi_code", code_)
        parts.append(g)
    out = pd.concat(parts, ignore_index=True)
    assert (out["nav"] > 0).all() and out["nav"].notna().all(), "NAV validation failed"
    log(f"  filled (holiday/weekend/missing) rows added: {int(out['is_filled'].sum())}; final rows: {len(out)}")
    return out


def clean_txn(raw):
    df = prep(raw)
    log(f"[investor_transactions] source rows: {len(raw)}")
    tcol = pick(df, "transaction_type", "txn_type", "type", table="txn")
    acol = pick(df, "amount", "transaction_amount", "amount_inr", table="txn")
    dcol = pick(df, "date", "transaction_date", "txn_date", table="txn")
    kcol = pick(df, "kyc_status", "kyc", required=False, table="txn")
    df = df.rename(columns={tcol: "transaction_type", acol: "amount", dcol: "date"})
    if kcol:
        df = df.rename(columns={kcol: "kyc_status"})

    df["date"] = parse_dates(df["date"])
    save_rejects("investor_transactions", df[df["date"].isna()], "bad_date")
    df = df[df["date"].notna()]

    key = df["transaction_type"].astype("string").str.lower().str.replace(r"[^a-z]", "", regex=True)
    df["transaction_type"] = key.map(TYPE_MAP)
    unmapped = df["transaction_type"].isna()
    if unmapped.any():
        log(f"  unmapped transaction_type values: {sorted(key[unmapped].dropna().unique())}")
    save_rejects("investor_transactions", df[unmapped], "unknown_transaction_type")
    df = df[~unmapped]

    df["amount"] = to_num(df["amount"])
    neg_red = (df["transaction_type"] == "Redemption") & (df["amount"] < 0)
    log(f"  redemptions with negative amount converted to abs(): {int(neg_red.sum())}")
    df.loc[neg_red, "amount"] = df.loc[neg_red, "amount"].abs()
    bad = ~(df["amount"] > 0)
    save_rejects("investor_transactions", df[bad], "amount_not_positive")
    df = df[~bad]

    if "kyc_status" in df.columns:
        log(f"  kyc_status values before normalising: {df['kyc_status'].value_counts(dropna=False).to_dict()}")
        df["kyc_status"] = df["kyc_status"].str.title()
        df["kyc_valid"] = df["kyc_status"].isin(VALID_KYC).astype(int)
        log(f"  kyc_status outside {sorted(VALID_KYC)}: {int((df['kyc_valid'] == 0).sum())} (kept, flagged kyc_valid=0)")
    if "amfi_code" in df.columns:
        df["amfi_code"] = pd.to_numeric(df["amfi_code"], errors="coerce").astype("Int64")
    if "state" in df.columns:
        df["state"] = df["state"].str.title()
    return df.sort_values("date").reset_index(drop=True)


def clean_perf(raw):
    df = prep(raw)
    log(f"[scheme_performance] source rows: {len(raw)}")
    if "amfi_code" in df.columns:
        df["amfi_code"] = pd.to_numeric(df["amfi_code"], errors="coerce").astype("Int64")
    ret_cols = [c for c in df.columns if re.search(r"return|cagr", c)]
    flags = pd.Series("", index=df.index)
    for c in ret_cols:
        orig = df[c]
        df[c] = to_num(orig)
        nonnum = orig.notna() & df[c].isna()
        if nonnum.any():
            log(f"  {c}: {int(nonnum.sum())} non-numeric values -> NaN")
            flags[nonnum] += f"{c}:non_numeric;"
        z = (df[c] - df[c].mean()) / df[c].std(ddof=0)
        out = (z.abs() > Z_THRESHOLD) | (df[c] < -100)
        flags[out.fillna(False)] += f"{c}:outlier;"
    ecol = pick(df, "expense_ratio", "expense_ratio_pct", "ter", required=False, table="perf")
    if ecol:
        df = df.rename(columns={ecol: "expense_ratio"})
        df["expense_ratio"] = to_num(df["expense_ratio"])
        ok = df["expense_ratio"].between(ER_MIN, ER_MAX)
        df["expense_ratio_ok"] = ok.astype(int)
        flags[~ok] += "expense_ratio:out_of_range;"
        log(f"  expense_ratio outside [{ER_MIN},{ER_MAX}]: {int((~ok).sum())} "
            f"(min={df['expense_ratio'].min()}, max={df['expense_ratio'].max()})")
    df["anomaly_flag"] = flags.replace("", pd.NA)
    log(f"  rows flagged with an anomaly: {int(df['anomaly_flag'].notna().sum())}")
    return df


def clean_generic(name, raw):
    df = prep(raw)
    log(f"[{name}] source rows: {len(raw)}")
    for c in df.columns:
        if re.search(r"(^|_)(date|month|as_of|period)(_|$)", c):
            p = parse_dates(df[c])
            if p.notna().mean() >= 0.8:
                df[c] = p
        elif df[c].dtype == "string" or df[c].dtype == object:
            n = to_num(df[c])
            if df[c].notna().any() and n.notna().sum() / df[c].notna().sum() >= 0.95:
                df[c] = n
    if "amfi_code" in df.columns:
        df["amfi_code"] = pd.to_numeric(df["amfi_code"], errors="coerce").astype("Int64")
    d = df.duplicated().sum()
    log(f"  exact duplicate rows removed: {int(d)}")
    return df.drop_duplicates().reset_index(drop=True)


CLEANERS = {"nav_history": clean_nav, "investor_transactions": clean_txn, "scheme_performance": clean_perf}


def run_clean():
    PROC.mkdir(parents=True, exist_ok=True)
    results = {}
    for name, fn in SOURCES.items():
        try:
            raw = pd.read_csv(find_raw(fn), dtype=str, keep_default_na=False, na_values=[""])
            df = CLEANERS.get(name, lambda r, n=name: clean_generic(n, r))(raw)
            df.to_csv(PROC / fn, index=False, date_format="%Y-%m-%d")
            results[name] = (len(raw), df)
        except Exception as e:
            fail(f"{name}: {type(e).__name__}: {e}")
            traceback.print_exc()
    return results


def prepare_for_db(df):
    df = df.copy()
    for c in ("date", "month"):
        if c in df.columns and pd.api.types.is_datetime64_any_dtype(df[c]):
            df["date_id"] = df[c].dt.strftime("%Y%m%d").astype("Int64")
            break
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
    return df


def append(engine, table, df):
    with engine.connect() as con:
        cols = [r[1] for r in con.execute(text(f"PRAGMA table_info({table})"))]
    keep = [c for c in df.columns if c in cols]
    dropped = [c for c in df.columns if c not in cols and c != "date_id" and not (c in ("date", "month") and "date_id" in df.columns)]
    if dropped:
        log(f"  WARNING {table}: columns not in schema.sql and NOT loaded: {dropped}")
    df[keep].to_sql(table, engine, if_exists="append", index=False, chunksize=20_000)


def build_dim_date(frames):
    dates = []
    for df in frames.values():
        for c in ("date", "month"):
            if c in df.columns and pd.api.types.is_datetime64_any_dtype(df[c]):
                dates.append(df[c].dropna())
    s = pd.concat(dates)
    d = pd.DataFrame({"date": pd.date_range(s.min(), s.max(), freq="D")})
    d["date_id"] = d["date"].dt.strftime("%Y%m%d").astype(int)
    d["year"], d["quarter"], d["month"] = d["date"].dt.year, d["date"].dt.quarter, d["date"].dt.month
    d["month_name"], d["day"] = d["date"].dt.month_name(), d["date"].dt.day
    d["day_of_week"] = d["date"].dt.day_of_week
    d["is_weekend"] = (d["day_of_week"] >= 5).astype(int)
    d["date"] = d["date"].dt.strftime("%Y-%m-%d")
    return d


def run_load(frames):
    if not SCHEMA.is_file():
        raise FileNotFoundError(f"schema not found: {SCHEMA}")
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    DB_PATH.unlink(missing_ok=True)
    engine = create_engine(f"sqlite:///{DB_PATH}")
    conn = engine.raw_connection()
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    conn.close()

    append(engine, "dim_date", build_dim_date(frames))
    for name in LOAD_ORDER:
        df = frames[name]
        if name == "fund_master":
            df = df.drop_duplicates("amfi_code")
        try:
            append(engine, TABLES[name], prepare_for_db(df))
        except Exception as e:
            fail(f"load {TABLES[name]}: {type(e).__name__}: {e}")
    return engine


def run_verify(engine, results):
    log("\n%-24s %10s %10s %10s  %s" % ("table", "raw_csv", "cleaned", "db", "status"))
    with engine.connect() as con:
        for name in LOAD_ORDER:
            n_raw, df = results[name]
            table = TABLES[name]
            n_db = con.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
            expected = df["amfi_code"].nunique() if name == "fund_master" else len(df)
            ok = n_db == expected
            if not ok:
                fail(f"{table}: db rows {n_db} != cleaned rows {expected}")
            note = "" if n_raw == len(df) else "  (raw != cleaned: see cleaning_report.txt)"
            log("%-24s %10d %10d %10d  %s%s" % (table, n_raw, len(df), n_db, "OK" if ok else "MISMATCH", note))
        fk = con.execute(text("PRAGMA foreign_key_check")).fetchall()
        log(f"\nforeign key violations: {len(fk)}")
        if fk:
            fail(f"{len(fk)} foreign key violations, first 5: {fk[:5]}")


BUSINESS_DEFS = {
    "amfi_code": "AMFI scheme code; unique identifier of a mutual fund scheme.",
    "scheme_name": "Official name of the mutual fund scheme.",
    "fund_house": "Asset management company (AMC) that manages the scheme.",
    "category": "Scheme category (e.g. Equity, Debt, Hybrid).",
    "date": "Calendar date of the observation.",
    "nav": "Net Asset Value per unit in INR. Validated > 0.",
    "is_filled": "1 if the NAV was forward-filled (weekend/holiday/missing), 0 if reported.",
    "transaction_type": "Standardised to SIP / Lumpsum / Redemption.",
    "amount": "Transaction value in INR. Validated > 0.",
    "kyc_status": "Investor KYC state.",
    "kyc_valid": "1 if kyc_status is in the allowed set (Verified, Pending, Rejected), else 0.",
    "expense_ratio": "Annual fund expense ratio in percent. Expected range 0.1-2.5.",
    "expense_ratio_ok": "1 if expense_ratio lies within 0.1-2.5, else 0.",
    "anomaly_flag": "Semicolon-separated validation issues for the row; empty if none.",
    "aum_crore": "Assets under management in INR crore (1 crore = 10 million).",
    "aum_lakh_crore": "Assets under management in INR lakh crore (1 lakh crore = 1 trillion).",
    "sharpe_ratio": "Risk-adjusted return as supplied by the data provider.",
    "sortino_ratio": "Downside-risk-adjusted return as supplied by the data provider.",
    "alpha": "Excess return versus benchmark as supplied by the data provider.",
    "beta": "Sensitivity to the benchmark as supplied by the data provider.",
    "max_drawdown_pct": "Largest peak-to-trough fall in percent as supplied by the data provider.",
}


def run_dictionary(results):
    L = ["# Data Dictionary", "",
         "Generated by `scripts/etl_pipeline.py`. Definitions marked TODO need to be completed from the "
         "capstone brief or data provider; nothing is invented for unknown columns.", ""]
    for name, (n_raw, df) in results.items():
        L += [f"## {TABLES[name]}", "",
              f"- Source: `data/raw/{SOURCES[name]}` -> `data/processed/{SOURCES[name]}`",
              f"- Rows (raw -> cleaned): {n_raw} -> {len(df)}", "",
              "| Column | Type | Non-null % | Example | Business definition |", "|---|---|---|---|---|"]
        for c in df.columns:
            dt = str(df[c].dtype)
            sql = "DATE (stored TEXT)" if "datetime" in dt else "INTEGER" if "int" in dt else "REAL" if "float" in dt else "TEXT"
            ex = df[c].dropna().iloc[0] if df[c].notna().any() else ""
            ex = str(ex)[:30].replace("|", "/")
            L.append(f"| {c} | {sql} | {100 * df[c].notna().mean():.1f} | {ex} | {BUSINESS_DEFS.get(c, 'TODO: add definition')} |")
        L.append("")
    (REPORTS / "data_dictionary.md").write_text("\n".join(L), encoding="utf-8")


def inspect():
    for name, fn in SOURCES.items():
        df = pd.read_csv(find_raw(fn), nrows=5000)
        print(f"\n=== {fn}: columns & dtypes ===")
        print(df.dtypes.to_string())
        print(df.head(3).to_string())


def main():
    if "--inspect" in sys.argv:
        inspect()
        return 0
    REPORTS.mkdir(parents=True, exist_ok=True)
    log(f"project root: {ROOT}")
    results = run_clean()
    if len(results) == len(SOURCES):
        engine = run_load({k: v[1] for k, v in results.items()})
        run_verify(engine, results)
        run_dictionary(results)
    else:
        fail("skipping load: not every source file was cleaned")
    (REPORTS / "cleaning_report.txt").write_text("\n".join(LOG), encoding="utf-8")
    if ERRORS:
        print(f"\nFINISHED WITH {len(ERRORS)} ERROR(S). See reports/cleaning_report.txt")
        return 1
    print("\nDone: data/processed/, data/db/bluestock_mf.db, reports/data_dictionary.md, reports/cleaning_report.txt")
    return 0


if __name__ == "__main__":
    code = main()
    if "ipykernel" not in sys.modules:
        sys.exit(code)
