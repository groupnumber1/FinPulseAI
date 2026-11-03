-- A day's high can never be below its low. Returns offending rows; 0 rows = pass.
select ticker, trade_date, high_price, low_price
from {{ ref('stg_market_prices') }}
where high_price < low_price
