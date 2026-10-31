-- Conformed, role-playing date dimension: one row per calendar day, spanning
-- every date referenced anywhere in the warehouse (trade dates, filed dates,
-- period-end dates). Used twice by fct_company_financials (filed_date,
-- period_end_date) and once by fct_daily_price (trade_date) - one physical
-- table, joined under different names depending on role.
--
-- Bounds come from stg_xbrl_facts (period_start/period_end), not just
-- stg_sec_filings: a filing's XBRL facts include multi-year comparatives, so
-- period_end dates reach years further back than the filing's own filed_date
-- or period_of_report.

{% set referenced_dates %}
    select trade_date as d from {{ ref('stg_market_prices') }}
    union all
    select filed_date as d from {{ ref('stg_sec_filings') }}
    union all
    select period_end_date as d from {{ ref('stg_sec_filings') }}
    union all
    select period_start as d from {{ ref('stg_xbrl_facts') }}
    union all
    select period_end as d from {{ ref('stg_xbrl_facts') }}
{% endset %}

with spine as (

    -- date_spine's start_date/end_date run as their own standalone query at
    -- compile time (to size the spine), so they can't reference a CTE
    -- defined in this query - the subquery must be self-contained.
    {{ dbt_utils.date_spine(
        datepart="day",
        start_date="(select min(d) from (" ~ referenced_dates ~ "))",
        end_date="dateadd(day, 1, (select max(d) from (" ~ referenced_dates ~ ")))"
    ) }}

),

trading_days as (

    select distinct trade_date
    from {{ ref('stg_market_prices') }}

)

select
    cast(to_char(spine.date_day, 'YYYYMMDD') as int) as date_key,
    spine.date_day as full_date,
    year(spine.date_day) as year,
    quarter(spine.date_day) as quarter,
    month(spine.date_day) as month,
    dayofweek(spine.date_day) as day_of_week,
    trading_days.trade_date is not null as is_trading_day
from spine
left join trading_days
    on spine.date_day = trading_days.trade_date
