-- Joins filings + XBRL facts + market data on ticker.
--
-- TODO:
-- 1. Pivot stg_xbrl_facts from long (concept/value) to wide: one row per
--    (ticker, accession_no, period_end) with columns revenue, net_income,
--    total_assets, total_liabilities, current_assets, current_liabilities,
--    equity, long_term_debt, operating_income, cash, shares_outstanding.
-- 2. Join to stg_sec_filings on accession_no for form + filed_date.
-- 3. Join to stg_market_prices on ticker, picking the close on (or the last
--    trading day before) filed_date - use an ASOF JOIN or a window function.
-- 4. Attach the risk_text for the filing from stg_risk_factors.

with filings as (
    select * from {{ ref('stg_sec_filings') }}
),

xbrl_wide as (
    -- TODO: pivot
    select * from {{ ref('stg_xbrl_facts') }}
),

prices as (
    select * from {{ ref('stg_market_prices') }}
),

risk as (
    select * from {{ ref('stg_risk_factors') }}
)

-- TODO: replace with the real join
select
    f.ticker,
    f.accession_no,
    f.form,
    f.filed_date
from filings f
