"""FinPulseAI - Streamlit viewer for the dbt Gold layer.

Reads live from Snowflake (the <SNOWFLAKE_ANALYTICS_SCHEMA>_MARTS schema built by
`dbt build`, e.g. ANALYTICS_NSARVEPALLI_MARTS in dev) using the
SNOWFLAKE_* vars in .env and the same key-pair login as the loader.

Run from the repo root:  uv run streamlit run src/view/app.py

TODO (later phases): verdict display (bull / bear / confidence) and follow-up chat.
"""
import os
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

# Make src/ importable when run with `streamlit run src/view/app.py`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from load.snowflake_loader import get_connection  # noqa: E402

load_dotenv()

st.set_page_config(page_title="FinPulseAI", layout="wide")

# Same base schema dbt builds into (dev: ANALYTICS_<NAME>, prod: ANALYTICS).
BASE = os.getenv("SNOWFLAKE_ANALYTICS_SCHEMA", "ANALYTICS")
MARTS = f"{BASE}_MARTS"
INTERMEDIATE = f"{BASE}_INTERMEDIATE"
SEEDS = f"{BASE}_SEEDS"
CACHE_SECONDS = 600


@st.cache_resource
def _connection():
    return get_connection()


@st.cache_data(ttl=CACHE_SECONDS, show_spinner="Querying Snowflake...")
def query(sql: str) -> pd.DataFrame:
    cur = _connection().cursor()
    try:
        cur.execute(sql)
        df = cur.fetch_pandas_all()
    finally:
        cur.close()
    df.columns = [c.lower() for c in df.columns]
    return df


def money(v) -> str:
    if v is None or pd.isna(v):
        return "—"
    sign = "−" if v < 0 else ""
    v = abs(float(v))
    return f"{sign}${v / 1e9:,.1f}B" if v >= 1e9 else f"{sign}${v / 1e6:,.0f}M"


def pct(v) -> str:
    return "—" if v is None or pd.isna(v) else f"{float(v) * 100:,.1f}%"


# ---------------------------------------------------------------- data
health = query(f"""
    select * from {MARTS}.FCT_COMPANY_HEALTH order by ticker
""")
quarters = query(f"""
    select ticker, fiscal_label, fiscal_year, fiscal_quarter, period_end_date, form,
           revenue, net_income, operating_cash_flow, net_margin, revenue_growth_yoy,
           metrics_reported, derived_metrics, accession_no, filing_url
    from {MARTS}.FCT_COMPANY_FINANCIALS
    order by ticker, period_end_date
""")
freshness = query("""
    select (select max(_loaded_at) from RAW.RAW_XBRL_FACTS) as facts_loaded_at,
           (select max(trade_date) from RAW.RAW_MARKET_PRICES) as latest_trade_date,
           (select count(*) from RAW.RAW_SEC_FILINGS) as filings
""").iloc[0]

# ---------------------------------------------------------------- header
st.title("FinPulseAI")
st.caption(
    f"Live from Snowflake `{MARTS}` · RAW last loaded {pd.Timestamp(freshness.facts_loaded_at):%b %d, %Y} · "
    f"prices through {pd.Timestamp(freshness.latest_trade_date):%b %d, %Y} · {int(freshness.filings)} filings · "
    "Educational prototype, not investment advice."
)
if st.button("Refresh from Snowflake"):
    query.clear()
    st.rerun()

# ---------------------------------------------------------------- register
st.subheader("Company register")
st.caption("Latest quarter with data for each company (fct_company_health).")


def flags(row) -> str:
    out = []
    if row.has_negative_equity:
        out.append("Negative equity")
    if row.has_newer_filing_without_data:
        out.append(f"{row.newest_filing_label} pending")
    return ", ".join(out)


register = pd.DataFrame({
    "Ticker": health.ticker,
    "Company": health.display_name,
    "Sector": health.sector,
    "Latest quarter": health.fiscal_label,
    "Revenue ($B)": health.revenue / 1e9,
    "Revenue YoY (%)": health.revenue_growth_yoy * 100,
    "Net margin (%)": health.net_margin * 100,
    "Debt / equity": health.debt_to_equity,
    "1-yr return (%)": health.return_1y * 100,
    "Flags": health.apply(flags, axis=1),
})
st.dataframe(
    register,
    hide_index=True,
    width="stretch",
    column_config={
        "Revenue ($B)": st.column_config.NumberColumn(format="%.1f"),
        "Revenue YoY (%)": st.column_config.NumberColumn(format="%.1f"),
        "Net margin (%)": st.column_config.NumberColumn(format="%.1f"),
        "Debt / equity": st.column_config.NumberColumn(
            format="%.2f", help="Empty when equity is zero or negative, or debt isn't ingested yet."),
        "1-yr return (%)": st.column_config.NumberColumn(format="%.1f"),
    },
)

# ---------------------------------------------------------------- company detail
st.divider()
names = dict(zip(health.ticker, health.display_name))
ticker = st.selectbox("Company", list(names), format_func=lambda t: f"{t} · {names[t]}")
h = health.set_index("ticker").loc[ticker]
q = quarters[quarters.ticker == ticker].copy()

st.subheader(f"{h.display_name} ({ticker})")
st.caption(f"{h.sector} · latest: {h.fiscal_label} · filed {pd.Timestamp(h.filed_date):%b %d, %Y} · "
           f"[filing on sec.gov]({h.filing_url})")
cols = st.columns(6)
for col, (label, value) in zip(cols, [
    ("Revenue", money(h.revenue)), ("Net income", money(h.net_income)),
    ("Operating cash flow", money(h.operating_cash_flow)), ("Cash", money(h.cash)),
    ("Equity", money(h.equity)), ("1-yr return", pct(h.return_1y)),
]):
    col.metric(label, value)


def quarter_chart(df: pd.DataFrame, value_col: str, derived_name: str, title: str):
    data = df[["fiscal_label", "period_end_date", "form", value_col, "derived_metrics", "accession_no"]].copy()
    data["value_b"] = data[value_col] / 1e9
    data["source"] = data.derived_metrics.fillna("").str.split(", ").apply(
        lambda m: "Derived (e.g. Q4 = annual − 9 months)" if derived_name in m else "Reported")
    return (
        alt.Chart(data, title=title)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            x=alt.X("fiscal_label:N", sort=None, title=None, axis=alt.Axis(labelAngle=-60)),
            y=alt.Y("value_b:Q", title="$ billions"),
            color=alt.Color("source:N", title=None, legend=alt.Legend(orient="top"),
                            scale=alt.Scale(domain=["Reported", "Derived (e.g. Q4 = annual − 9 months)"],
                                            range=["#2a78d6", "#86b6ef"])),
            tooltip=[alt.Tooltip("fiscal_label:N", title="Quarter"),
                     alt.Tooltip("form:N", title="Form"),
                     alt.Tooltip("value_b:Q", title="$B", format=",.2f"),
                     alt.Tooltip("source:N", title="Source"),
                     alt.Tooltip("accession_no:N", title="Accession no.")],
        )
        .properties(height=280)
    )


left, right = st.columns(2)
left.altair_chart(quarter_chart(q, "revenue", "revenue", "Quarterly revenue"), width="stretch")
right.altair_chart(quarter_chart(q, "net_income", "net_income", "Quarterly net income"), width="stretch")

prices = query(f"""
    select trade_date, adj_close_price
    from {MARTS}.FCT_DAILY_PRICE
    where ticker = '{ticker}'
    order by trade_date
""")
st.altair_chart(
    alt.Chart(prices, title="Adjusted close (fct_daily_price)")
    .mark_line(strokeWidth=2, color="#2a78d6")
    .encode(x=alt.X("trade_date:T", title=None), y=alt.Y("adj_close_price:Q", title="USD"),
            tooltip=[alt.Tooltip("trade_date:T", title="Date"),
                     alt.Tooltip("adj_close_price:Q", title="Adj close", format=",.2f")])
    .properties(height=220),
    width="stretch",
)

table = pd.DataFrame({
    "Quarter": q.fiscal_label,
    "Period end": pd.to_datetime(q.period_end_date).dt.date,
    "Form": q.form,
    "Revenue": q.revenue.map(money),
    "Net income": q.net_income.map(money),
    "Net margin": q.net_margin.map(pct),
    "Revenue YoY": q.revenue_growth_yoy.map(pct),
    "Derived metrics": q.derived_metrics.fillna(""),
    "Accession no.": q.accession_no,
}).iloc[::-1]
st.dataframe(table, hide_index=True, width="stretch")

# ---------------------------------------------------------------- data quality
st.divider()
st.subheader("Data quality (live)")
dq = query(f"""
    select
        (select count(*) from {INTERMEDIATE}.INT_XBRL_FACTS_DEDUP where was_restated) as restated_periods,
        (select count(*) from {SEEDS}.XBRL_FACT_EXCLUSIONS) as excluded_facts,
        (select count(*) from {INTERMEDIATE}.INT_QUARTERLY_METRICS where is_derived) as derived_values,
        (select count_if(has_negative_equity) from {MARTS}.FCT_COMPANY_FINANCIALS) as negative_equity_quarters,
        (select count_if(metrics_reported = 0) from {MARTS}.FCT_COMPANY_FINANCIALS) as empty_filings
""").iloc[0]
c = st.columns(5)
c[0].metric("Restated periods", int(dq.restated_periods), help="Latest filing wins")
c[1].metric("Excluded facts", int(dq.excluded_facts), help="Reviewed filing errors (seeds/xbrl_fact_exclusions.csv)")
c[2].metric("Derived quarter values", int(dq.derived_values), help="Q4s and year-to-date-only cash flow")
c[3].metric("Negative-equity quarters", int(dq.negative_equity_quarters), help="Debt/equity and ROE left empty")
c[4].metric("Filings without XBRL facts", int(dq.empty_filings))

st.markdown("**Reviewed exclusions**")
st.dataframe(query(f"select * from {SEEDS}.XBRL_FACT_EXCLUSIONS"), hide_index=True, width="stretch")

st.markdown("**Metric coverage** - quarters with a value, per company (gaps are concepts not yet ingested)")
coverage = query(f"""
    select ticker, count(*) as quarters, count(revenue) as revenue, count(net_income) as net_income,
           count(operating_cash_flow) as operating_cash_flow, count(cash) as cash,
           count(long_term_debt) as long_term_debt, count(equity) as equity
    from {MARTS}.FCT_COMPANY_FINANCIALS group by ticker order by ticker
""")
st.dataframe(coverage, hide_index=True, width="stretch")
