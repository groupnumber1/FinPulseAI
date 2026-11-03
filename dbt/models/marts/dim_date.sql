-- Calendar dimension. Grain: one row per calendar day.
-- Generated (no source has a row for every day), starting before the earliest
-- XBRL comparative period (2018-09) and running two years ahead.
-- Role-playing: fct_company_financials joins it twice (filed date, period end).

with days as (

    {{ dbt_utils.date_spine(
        datepart="day",
        start_date="cast('2018-01-01' as date)",
        end_date="dateadd(year, 2, current_date)"
    ) }}

),

trading_days as (

    -- A day counts as a trading day if any ticker has a price for it.
    select distinct trade_date
    from {{ ref('stg_market_prices') }}

)

select
    -- Smart key: 2024-09-28 -> 20240928. Readable and sorts by date.
    cast(to_char(days.date_day, 'YYYYMMDD') as integer) as date_key,
    days.date_day as full_date,
    year(days.date_day) as year,
    quarter(days.date_day) as quarter,
    month(days.date_day) as month,
    monthname(days.date_day) as month_name,
    day(days.date_day) as day_of_month,
    dayofweekiso(days.date_day) as day_of_week,      -- 1 = Monday ... 7 = Sunday
    dayname(days.date_day) as day_name,
    dayofweekiso(days.date_day) in (6, 7) as is_weekend,
    trading_days.trade_date is not null as is_trading_day

from days
left join trading_days
    on days.date_day = trading_days.trade_date
