-- Fact table. Grain: one row per company, per trading day.

select
    dc.company_key,
    dd.date_key,
    p.open_price as open,
    p.high_price as high,
    p.low_price as low,
    p.close_price as close,
    p.adj_close_price as adj_close,
    p.volume
from {{ ref('stg_market_prices') }} as p
inner join {{ ref('dim_company') }} as dc
    on p.ticker = dc.ticker
inner join {{ ref('dim_date') }} as dd
    on p.trade_date = dd.full_date
