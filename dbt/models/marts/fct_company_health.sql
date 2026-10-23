-- Final company health fact table - one row per (ticker, filing).
-- This is the table the MCP tools query.
--
-- TODO: compute ratios from int_company_financials_joined (guard against divide-by-zero
-- with nullif):
--   current_ratio      = current_assets / current_liabilities
--   debt_to_equity     = total_liabilities / equity
--   net_margin         = net_income / revenue
--   operating_margin   = operating_income / revenue
--   roe                = net_income / equity
--   revenue_growth_yoy = revenue / lag(revenue) over (partition by ticker order by period_end) - 1
--   pe_ratio           = market_cap / net_income (annualized)
--
-- TODO: risk_language_delta - how much Item 1A changed vs. the prior filing of the
-- same form for the same ticker. Options to evaluate:
--   * Snowflake JAROWINKLER_SIMILARITY / EDITDISTANCE on the text (cheap)
--   * Length / new-keyword counts (e.g. "going concern", "liquidity", "default")
--   * Embedding cosine distance computed upstream (better, more work)
--   Store as a 0-1 score where higher = more change.

with base as (
    select * from {{ ref('int_company_financials_joined') }}
)

select
    ticker,
    accession_no,
    form,
    filed_date,
    null::float as current_ratio,       -- TODO
    null::float as debt_to_equity,      -- TODO
    null::float as net_margin,          -- TODO
    null::float as operating_margin,    -- TODO
    null::float as roe,                 -- TODO
    null::float as revenue_growth_yoy,  -- TODO
    null::float as pe_ratio,            -- TODO
    null::float as risk_language_delta  -- TODO
from base
