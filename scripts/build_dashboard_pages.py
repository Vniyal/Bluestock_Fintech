import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.backends.backend_pdf import PdfPages

NAVY, TEAL, ORANGE, GREY, BG = "#1B2A49", "#1FA89A", "#F28C28", "#6B7280", "#F5F7FA"
CUTOFF = pd.Timestamp("2025-12-31")
FY25 = (pd.Timestamp("2024-04-01"), pd.Timestamp("2025-03-31"))
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.titleweight": "bold", "axes.titlesize": 10, "figure.facecolor": BG})


def find_base():
    for p in [Path.cwd(), Path(__file__).resolve().parent.parent if "__file__" in globals() else Path.cwd(), Path.home() / "internship"]:
        if (p / "bi_data").is_dir():
            return p
    sys.exit("bi_data folder not found. Run prepare_bi_data.py first, or run this from the internship folder.")


BASE = find_base()
D = BASE / "bi_data"
OUT = BASE / "dashboard_out"
OUT.mkdir(exist_ok=True)


def load(name, date_col="date"):
    df = pd.read_csv(D / f"{name}.csv")
    if date_col in df:
        df[date_col] = pd.to_datetime(df[date_col], format="mixed", errors="coerce")
        df = df[df[date_col] <= CUTOFF]
    return df


aum, sip, folio = load("fact_aum"), load("sip_inflows"), load("industry_folio_count")
catin, bench, nav = load("category_inflows"), load("benchmark_monthly"), load("nav_vs_benchmark")
tx, perf = load("fact_transactions"), pd.read_csv(D / "fact_performance.csv")
score_path = D / "fund_scorecard.csv"
score = pd.read_csv(score_path) if score_path.exists() else None


def new_page(title, sub):
    fig = plt.figure(figsize=(16, 9))
    fig.text(0.03, 0.95, title, fontsize=20, fontweight="bold", color=NAVY)
    fig.text(0.03, 0.915, sub, fontsize=10, color=GREY)
    fig.text(0.97, 0.95, "Bluestock Mutual Fund Analytics", fontsize=11, color=TEAL, ha="right", fontweight="bold")
    return fig


def kpi(fig, x, label, value):
    ax = fig.add_axes([x, 0.76, 0.21, 0.12])
    ax.set_facecolor("white")
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color("#E5E7EB")
    ax.text(0.5, 0.62, value, ha="center", va="center", fontsize=22, fontweight="bold", color=NAVY, transform=ax.transAxes)
    ax.text(0.5, 0.22, label, ha="center", va="center", fontsize=10, color=GREY, transform=ax.transAxes)


def panel(fig, rect, title):
    ax = fig.add_axes(rect)
    ax.set_facecolor("white")
    ax.set_title(title, loc="left", color=NAVY)
    return ax


pages = []

fig = new_page("Page 1: Industry Overview", "Data to Dec 2025")
last = aum[aum["date"] == aum["date"].max()]
by_date = aum.groupby("date")["aum_lakh_crore"].sum()
kpi(fig, 0.03, "Total AUM (Rs lakh Cr)", f"{by_date.iloc[-1]:,.1f}")
kpi(fig, 0.265, "Monthly SIP inflow (Rs Cr)", f"{sip.sort_values('date')['sip_inflow_crore'].iloc[-1]:,.0f}")
kpi(fig, 0.5, "Total folios (Cr)", f"{folio.sort_values('date')['total_folios_crore'].iloc[-1]:,.2f}")
kpi(fig, 0.735, "Schemes", f"{int(last['num_schemes'].sum()):,}")
ax = panel(fig, [0.05, 0.08, 0.42, 0.6], "Industry AUM trend (Rs lakh Cr)")
ax.plot(by_date.index, by_date.values, color=TEAL, lw=2.5, marker="o", ms=4)
ax.grid(axis="y", alpha=.3)
ax = panel(fig, [0.55, 0.08, 0.42, 0.6], "AUM by AMC, latest (Rs lakh Cr)")
b = last.groupby("fund_house")["aum_lakh_crore"].sum().sort_values().tail(10)
ax.barh(b.index, b.values, color=NAVY)
pages.append(fig)

fig = new_page("Page 2: Fund Performance", "Return vs risk, scorecard and NAV vs benchmark")
ax = panel(fig, [0.05, 0.5, 0.42, 0.38], "3Y return (%) vs risk (std dev %), bubble = AUM")
sz = perf["aum_crore"].fillna(perf["aum_crore"].median())
ax.scatter(perf["std_dev_ann_pct"], perf["return_3yr_pct"], s=sz / sz.max() * 600 + 20, color=TEAL, alpha=.6, edgecolor="white")
ax.set_xlabel("Std dev (%)"); ax.set_ylabel("3Y return (%)"); ax.grid(alpha=.3)
ax = panel(fig, [0.55, 0.5, 0.42, 0.38], "NAV vs benchmark (rebased to 100, one fund)")
one = nav[nav["amfi_code"] == nav["amfi_code"].iloc[0]].sort_values("date")
ax.plot(one["date"], one["nav_rebased"], color=TEAL, lw=2, label="Fund NAV")
ax.plot(one["date"], one["nifty100_rebased"], color=ORANGE, lw=1.5, label="Nifty 100")
ax.legend(frameon=False); ax.grid(axis="y", alpha=.3)
ax = fig.add_axes([0.05, 0.05, 0.92, 0.37]); ax.axis("off")
ax.set_title("Fund scorecard (top 10 by rank)", loc="left", color=NAVY)
if score is not None:
    cols = [c for c in ["rank", "scheme_name", "category", "score", "cagr_3y", "sharpe", "alpha", "max_drawdown"] if c in score]
    t = score.sort_values("rank").head(10)[cols].round(3)
else:
    cols = [c for c in ["scheme_name", "category", "return_3yr_pct", "sharpe_ratio", "alpha", "max_drawdown_pct"] if c in perf]
    t = perf.sort_values("return_3yr_pct", ascending=False).head(10)[cols].round(2)
tb = ax.table(cellText=t.values, colLabels=cols, loc="upper center", cellLoc="center")
tb.auto_set_font_size(False); tb.set_fontsize(8); tb.scale(1, 1.5)
for (r, c), cell in tb.get_celld().items():
    cell.set_edgecolor("#E5E7EB")
    if r == 0:
        cell.set_facecolor(NAVY); cell.set_text_props(color="white", fontweight="bold")
pages.append(fig)

fig = new_page("Page 3: Investor Analytics", "Where investors are and how they invest")
ax = panel(fig, [0.05, 0.52, 0.42, 0.36], "Transaction amount by state (Rs Cr)")
s = (tx.groupby("state")["amount"].sum() / 1e7).sort_values().tail(10)
ax.barh(s.index, s.values, color=NAVY)
ax = panel(fig, [0.55, 0.52, 0.2, 0.36], "Transaction type split")
tp = tx.groupby("transaction_type")["amount"].sum()
ax.pie(tp.values, labels=tp.index, autopct="%1.0f%%", wedgeprops={"width": .45}, colors=[TEAL, NAVY, ORANGE, GREY])
ax = panel(fig, [0.8, 0.52, 0.17, 0.36], "Avg SIP amount by age (Rs)")
sp = tx[tx["transaction_type"].str.upper() == "SIP"].groupby("age_group")["amount"].mean()
ax.bar(sp.index, sp.values, color=TEAL); ax.tick_params(axis="x", rotation=45)
ax = panel(fig, [0.05, 0.06, 0.92, 0.34], "Monthly transaction volume (Rs Cr)")
mv = tx.set_index("date")["amount"].resample("MS").sum() / 1e7
ax.plot(mv.index, mv.values, color=ORANGE, lw=2.5); ax.grid(axis="y", alpha=.3)
pages.append(fig)

fig = new_page("Page 4: SIP and Market Trends", "SIP inflow vs Nifty 50, category flows")
ax = panel(fig, [0.05, 0.52, 0.5, 0.36], "SIP inflow (bars, Rs Cr) vs Nifty 50 (line, right axis)")
sp = sip.sort_values("date")
ax.bar(sp["date"], sp["sip_inflow_crore"], width=20, color=TEAL)
ax2 = ax.twinx(); ax2.spines["right"].set_visible(True)
bm = bench.sort_values("date")
ax2.plot(bm["date"], bm["nifty50_close"], color=ORANGE, lw=2.5)
ax = panel(fig, [0.7, 0.52, 0.27, 0.36], "Top 5 categories by net inflow, FY25 (Rs Cr)")
f = catin[(catin["date"] >= FY25[0]) & (catin["date"] <= FY25[1])]
t5 = f.groupby("category")["net_inflow_crore"].sum().sort_values().tail(5)
ax.barh(t5.index, t5.values, color=NAVY)
ax = panel(fig, [0.05, 0.12, 0.88, 0.3], "Category net inflow heatmap by month (Rs Cr)")
hm = catin.assign(m=catin["date"].dt.to_period("M").astype(str)).pivot_table(index="category", columns="m", values="net_inflow_crore", aggfunc="sum")
im = ax.imshow(hm.values, aspect="auto", cmap="RdYlGn")
ax.set_yticks(range(len(hm.index))); ax.set_yticklabels(hm.index)
step = max(1, len(hm.columns) // 12)
ax.set_xticks(range(0, len(hm.columns), step)); ax.set_xticklabels(hm.columns[::step], rotation=45, ha="right")
fig.colorbar(im, ax=ax, fraction=0.015)
pages.append(fig)

with PdfPages(OUT / "Dashboard.pdf") as pdf:
    for i, fg in enumerate(pages, 1):
        fg.savefig(OUT / f"page_{i}.png", dpi=150, facecolor=BG)
        pdf.savefig(fg, facecolor=BG)
        print("saved", OUT / f"page_{i}.png")
print("saved", OUT / "Dashboard.pdf")
