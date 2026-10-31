-- Conformed dimension: one row per company (ticker). Type 1 (overwrite) -
-- at 12 companies over a 5-year window, name/ticker history isn't worth tracking.

with filings as (

    select cik, ticker, company_name, filed_date
    from {{ ref('stg_sec_filings') }}
    -- one row per ticker: the most recently filed company_name wins
    qualify row_number() over (partition by ticker order by filed_date desc) = 1

),

-- Tickers with price history but no filings yet shouldn't be dropped from the
-- dimension - fct_daily_price still needs a company_key to join to.
price_only_tickers as (

    select distinct ticker
    from {{ ref('stg_market_prices') }}
    where ticker not in (select ticker from filings)

),

companies as (

    select cik, ticker, company_name from filings
    union all
    select cast(null as varchar) as cik, ticker, ticker as company_name from price_only_tickers

)

select
    {{ dbt_utils.generate_surrogate_key(['ticker']) }} as company_key,
    ticker,
    company_name,
    cik
from companies
