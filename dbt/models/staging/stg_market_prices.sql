-- Staging model for daily market prices (yfinance).
-- Grain: one row per ticker per trading day.
-- Job: rename + fix types only. No filters, joins or calculations here.

with source as (

    -- source() points at RAW.RAW_MARKET_PRICES (declared in _sources.yml)
    -- and gives dbt the lineage link from this model back to RAW.
    select * from {{ source('raw', 'raw_market_prices') }}

),

renamed as (

    select
        -- identifiers
        ticker,
        trade_date,

        -- prices: RAW stores FLOAT (349.1199951171875); fixed-point
        -- NUMBER(18, 4) keeps money values exact
        cast(open      as number(18, 4)) as open_price,
        cast(high      as number(18, 4)) as high_price,
        cast(low       as number(18, 4)) as low_price,
        cast(close     as number(18, 4)) as close_price,
        cast(adj_close as number(18, 4)) as adj_close_price,

        -- share count, already a whole number
        volume,

        -- provenance: where the row came from and when
        source_url,
        extracted_at,
        _loaded_at as loaded_at       -- last column: no trailing comma

    from source

)

select * from renamed
