# Bluestock Mutual Fund Analytics (Capstone Project I)

Author: Vipul Uniyal, Graphic Era. Bluestock Fintech data internship, December 2026.

End-to-end analytics on Indian mutual fund data: cleaning and ETL into a SQLite star schema, performance and risk analytics for 40 schemes, investor behaviour analysis, industry trends and a four-page dashboard.

## Questions answered
1. Which funds give the best risk-adjusted returns?
2. How do investors behave across SIP, lumpsum and redemption, by region and age?
3. How risky are the funds and how concentrated are their portfolios?
4. Can the industry, fund and investor picture be tracked in one dashboard?

## Project structure
```
data/raw/          source CSVs (not edited)
data/processed/    cleaned CSVs written by the ETL
data/rejected/     rows removed by validation (kept for audit)
data/db/           bluestock_mf.db (generated, not committed)
sql/               schema.sql (star schema), queries.sql (10 analysis queries)
scripts/           etl_pipeline.py, prepare_bi_data.py, build_dashboard_pages.py, run_pipeline.py
notebooks/         01 ingestion, 02 cleaning, 03 EDA, 04 performance, 05 advanced analytics
bi_data/           BI-ready tables (generated)
dashboard/         dashboard pages and workbook
reports/           Final_Report.pdf, presentation, cleaning report, data dictionary, outputs/, eda_charts/
```

## Setup
```
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
Place the ten raw CSV files in `data/raw/`.

## Run the pipeline
```
python scripts/run_pipeline.py                  # ETL, BI tables, dashboard pages
python scripts/run_pipeline.py --notebooks      # also execute notebooks 03 to 05
python scripts/etl_pipeline.py --inspect        # print raw column names and exit
```
The ETL stops with a non-zero exit code if a file is missing or a check fails. Cleaning decisions are logged in `reports/cleaning_report.txt`; column meanings are in `reports/data_dictionary.md`.

## Dashboard
The interactive dashboard is in `dashboard/` (Tableau `.twbx` or Power BI `.pbix`).
Published link: _add the Tableau Public or Power BI Service URL here once published._
To rebuild the data behind it: `python scripts/prepare_bi_data.py`, then load the CSVs in `bi_data/`. See `dashboard/` guides for page layouts.

## Datasets
| Table | Rows | Content |
|---|---|---|
| fund master | 40 | scheme, fund house, category, plan, expense ratio |
| NAV history | 64,320 (46,000 reported + 18,320 filled) | daily NAV per scheme |
| investor transactions | 32,778 | SIP, lumpsum, redemption by 5,000 investors |
| scheme performance | 40 | reported return, risk and AUM fields |
| AUM by fund house | 90 | 10 AMCs, quarterly |
| monthly SIP inflows | 48 | industry series |
| category inflows | 144 | net inflow by category |
| industry folio count | 21 | folios by quarter |
| benchmark indices | 8,050 | 5 indices daily |
| portfolio holdings | 322 | sector and stock weights |

## Method summary
CAGR over 1, 3 and 5 years; Sharpe (6.5% risk-free, 252 trading days); Sortino; alpha and beta against Nifty 100; maximum drawdown; historical 95% VaR and CVaR; rolling 90-day Sharpe; sector HHI. The scorecard percentile-ranks each metric and weights them: 30% 3-year return, 25% Sharpe, 20% alpha, 15% expense ratio (lower is better), 10% drawdown (smaller is better).

## Key findings
- Top scorer: Mirae Asset Large Cap (Regular), score 86.3, 3-year CAGR 34.0%.
- Small-cap funds average a score of 39.3 against 53.4 for the rest, with about double the volatility.
- SIPs are 60% of transactions but 6% of value; lumpsum is 58.5% of value.
- Monthly SIP inflow grew 2.7 times from January 2022 to December 2025.

## Limitations
- The fund NAV series show near-zero correlation with each other and with the benchmarks (beta about 0 for all 40 funds), which suggests simulated data. Alpha and rankings therefore describe each series' own path, not manager skill. Confirm the data origin before drawing investment conclusions.
- About 4.4 years of NAV, so no 5-year CAGR. Transactions cover January 2024 to May 2025 only.
- AUM totals (Rs 62.7 lakh Cr, 1,522 schemes) differ from the project brief (Rs 81 lakh Cr, 1,908 schemes) because the file covers ten fund houses.

## Version
v1.0
