-- Convenience view for the app and MCP tools. Grain: one row per company.
-- Latest quarter WITH data from the star schema, plus market context, so a
-- simple lookup doesn't need four joins. Not part of the star schema itself.

{{ config(materialized='view') }}

with financials as (

    select * from {{ ref('fct_company_financials') }}

),

companies as (

    select * from {{ ref('dim_company') }}

),

prices as (

    select * from {{ ref('fct_daily_price') }}

),

-- Latest quarter that actually has figures (Visa's newest 10-Q has no XBRL
-- facts yet, so it would otherwise show an empty row).
latest_quarter as (

    select *
    from financials
    where metrics_reported > 0
    qualify row_number() over (partition by company_key order by period_end_date desc) = 1

),

-- The newest filing of any kind, so users can see when figures are pending.
newest_filing as (

    select company_key, fiscal_label, filed_date
    from financials
    qualify row_number() over (partition by company_key order by period_end_date desc) = 1

),

latest_price as (

    select
        company_key,
        trade_date,
        adj_close_price,
        -- ~1 year = 252 trading days
        adj_close_price / nullif(lag(adj_close_price, 252) over (
            partition by company_key order by trade_date
        ), 0) - 1 as return_1y
    from prices
    qualify row_number() over (partition by company_key order by trade_date desc) = 1

)

select
    companies.company_key,
    companies.ticker,
    companies.cik,
    companies.display_name,
    companies.sector,

    -- which quarter these figures are from
    latest_quarter.fiscal_label,
    latest_quarter.period_end_date,
    latest_quarter.filed_date,
    latest_quarter.accession_no,
    latest_quarter.filing_url,
    newest_filing.fiscal_label <> latest_quarter.fiscal_label as has_newer_filing_without_data,
    newest_filing.fiscal_label as newest_filing_label,

    -- figures (quarterly, USD)
    latest_quarter.revenue,
    latest_quarter.operating_income,
    latest_quarter.net_income,
    latest_quarter.operating_cash_flow,
    latest_quarter.cash,
    latest_quarter.total_assets,
    latest_quarter.total_liabilities,
    latest_quarter.equity,
    latest_quarter.long_term_debt,

    -- ratios and growth
    latest_quarter.current_ratio,
    latest_quarter.debt_to_equity,
    latest_quarter.operating_margin,
    latest_quarter.net_margin,
    latest_quarter.roe_quarterly,
    latest_quarter.revenue_growth_yoy,
    latest_quarter.revenue_growth_qoq,
    latest_quarter.net_income_growth_yoy,
    latest_quarter.has_negative_equity,

    -- market context (educational yfinance data)
    latest_price.trade_date as price_as_of,
    latest_price.adj_close_price,
    latest_price.return_1y

from companies
left join latest_quarter
    on companies.company_key = latest_quarter.company_key
left join newest_filing
    on companies.company_key = newest_filing.company_key
left join latest_price
    on companies.company_key = latest_price.company_key
