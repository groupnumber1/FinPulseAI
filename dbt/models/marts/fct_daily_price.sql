-- Daily price fact. Grain: one row per company per trading day.
-- Natural keys (ticker, trade_date) are swapped for dimension keys.

with prices as (

    select * from {{ ref('stg_market_prices') }}

),

companies as (

    select company_key, ticker from {{ ref('dim_company') }}

)

select
    companies.company_key,
    cast(to_char(prices.trade_date, 'YYYYMMDD') as integer) as date_key,

    -- Kept for readability and ad-hoc queries; the keys are the join path.
    prices.ticker,
    prices.trade_date,

    prices.open_price,
    prices.high_price,
    prices.low_price,
    prices.close_price,
    prices.adj_close_price,
    prices.volume,

    -- Day-over-day return on the adjusted close, so splits and dividends
    -- don't look like price drops. Null on each ticker's first day.
    prices.adj_close_price
        / nullif(lag(prices.adj_close_price) over (
            partition by prices.ticker order by prices.trade_date
        ), 0) - 1 as daily_return,

    prices.source_url

from prices
inner join companies
    on prices.ticker = companies.ticker
