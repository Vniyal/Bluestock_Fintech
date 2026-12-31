PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS fact_aum;
DROP TABLE IF EXISTS fact_performance;
DROP TABLE IF EXISTS fact_transactions;
DROP TABLE IF EXISTS fact_nav;
DROP TABLE IF EXISTS dim_date;
DROP TABLE IF EXISTS dim_fund;

CREATE TABLE dim_fund (
    amfi_code      INTEGER PRIMARY KEY,
    scheme_name    TEXT,
    fund_house     TEXT,
    category       TEXT,
    sub_category   TEXT,
    plan_type      TEXT,
    option_type    TEXT,
    benchmark      TEXT,
    launch_date    TEXT,
    risk_level     TEXT,
    expense_ratio  REAL
);

CREATE TABLE dim_date (
    date_id      INTEGER PRIMARY KEY,
    date         TEXT NOT NULL UNIQUE,
    year         INTEGER NOT NULL,
    quarter      INTEGER NOT NULL,
    month        INTEGER NOT NULL,
    month_name   TEXT NOT NULL,
    day          INTEGER NOT NULL,
    day_of_week  INTEGER NOT NULL,
    is_weekend   INTEGER NOT NULL CHECK (is_weekend IN (0,1))
);

CREATE TABLE fact_nav (
    nav_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    amfi_code  INTEGER NOT NULL REFERENCES dim_fund(amfi_code),
    date_id    INTEGER NOT NULL REFERENCES dim_date(date_id),
    nav        REAL    NOT NULL CHECK (nav > 0),
    is_filled  INTEGER NOT NULL DEFAULT 0 CHECK (is_filled IN (0,1)),
    UNIQUE (amfi_code, date_id)
);

CREATE TABLE fact_transactions (
    transaction_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    investor_id       TEXT,
    amfi_code         INTEGER REFERENCES dim_fund(amfi_code),
    date_id           INTEGER REFERENCES dim_date(date_id),
    transaction_type  TEXT NOT NULL CHECK (transaction_type IN ('SIP','Lumpsum','Redemption')),
    amount            REAL NOT NULL CHECK (amount > 0),
    units             REAL,
    nav               REAL,
    state             TEXT,
    city              TEXT,
    kyc_status        TEXT,
    kyc_valid         INTEGER
);

CREATE TABLE fact_performance (
    performance_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    amfi_code          INTEGER REFERENCES dim_fund(amfi_code),
    date_id            INTEGER REFERENCES dim_date(date_id),
    return_1m          REAL,
    return_3m          REAL,
    return_6m          REAL,
    return_1y          REAL,
    return_3y          REAL,
    return_5y          REAL,
    expense_ratio      REAL,
    expense_ratio_ok   INTEGER,
    sharpe_ratio       REAL,
    std_dev            REAL,
    anomaly_flag       TEXT
);

CREATE TABLE fact_aum (
    aum_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    fund_house  TEXT NOT NULL,
    date_id     INTEGER REFERENCES dim_date(date_id),
    aum_cr      REAL
);

CREATE INDEX idx_nav_date   ON fact_nav(date_id);
CREATE INDEX idx_txn_fund   ON fact_transactions(amfi_code);
CREATE INDEX idx_txn_date   ON fact_transactions(date_id);
CREATE INDEX idx_perf_fund  ON fact_performance(amfi_code);
CREATE INDEX idx_aum_house  ON fact_aum(fund_house);
