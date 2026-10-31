-- Convenience view, not a warehouse table: one row per company with its
-- latest filed financials and latest trading price. Built on top of the star
-- schema so the agent/MCP layer doesn't have to join four tables for a
-- simple "how healthy is this company right now" lookup.

{{ config(materialized='view') }}

with latest_financials as (

    select *
    from {{ ref('fct_company_financials') }}
    qualify row_number() over (partition by company_key order by period_end_date_key desc) = 1

),

latest_price as (

    select *
    from {{ ref('fct_daily_price') }}
    qualify row_number() over (partition by company_key order by date_key desc) = 1

)

select
    dc.ticker,
    dc.company_name,
    lf.form as latest_form,
    pd_filed.full_date as latest_filed_date,
    pd_period.full_date as latest_period_end_date,
    lf.revenue,
    lf.net_income,
    lf.total_assets,
    lf.total_liabilities,
    lf.equity,
    lf.current_ratio,
    lf.debt_to_equity,
    lf.net_margin,
    lf.operating_margin,
    lf.roe,
    lf.revenue_growth_yoy,
    pd_trade.full_date as latest_trade_date,
    lp.close as latest_close,
    lp.volume as latest_volume
from {{ ref('dim_company') }} as dc
left join latest_financials as lf
    on dc.company_key = lf.company_key
left join {{ ref('dim_date') }} as pd_filed
    on lf.filed_date_key = pd_filed.date_key
left join {{ ref('dim_date') }} as pd_period
    on lf.period_end_date_key = pd_period.date_key
left join latest_price as lp
    on dc.company_key = lp.company_key
left join {{ ref('dim_date') }} as pd_trade
    on lp.date_key = pd_trade.date_key
