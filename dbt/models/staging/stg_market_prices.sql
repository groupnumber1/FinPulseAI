-- TODO: dedupe on (ticker, trade_date); drop rows with null close.
select
    upper(ticker) as ticker,
    trade_date,
    open,
    high,
    low,
    close,
    adj_close,
    volume,
    _loaded_at
from {{ source('raw', 'raw_market_prices') }}
