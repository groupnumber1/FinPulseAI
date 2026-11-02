-- Company dimension. Grain: one row per company (SEC CIK).
-- SCD Type 1: attributes are overwritten, not versioned (see docs/dimensional_model.md).

with filings as (

    select * from {{ ref('stg_sec_filings') }}

),

reference as (

    select * from {{ ref('company_reference') }}

),

-- Identity as of each company's most recent filing.
latest_identity as (

    select
        cik,
        ticker,
        company_name
    from filings
    qualify row_number() over (partition by cik order by filed_date desc) = 1

),

-- A ticker with prices but no filings yet (e.g. just added to the universe)
-- still needs a company_key, or fct_daily_price would silently drop its rows.
-- (Idea from Mycline's version of this model.)
price_only_tickers as (

    select distinct
        cast(null as varchar) as cik,
        ticker,
        cast(null as varchar) as company_name
    from {{ ref('stg_market_prices') }}
    where ticker not in (select ticker from latest_identity)

),

companies as (

    select * from latest_identity
    union all
    select * from price_only_tickers

)

select
    -- Surrogate key: a hash of the natural key (CIK, or the ticker until a
    -- filing gives us the CIK). Facts join on this instead of CIK, so the
    -- warehouse doesn't depend on SEC's identifier format.
    {{ dbt_utils.generate_surrogate_key(["coalesce(companies.cik, 'TICKER:' || companies.ticker)"]) }} as company_key,
    companies.cik,
    companies.ticker,
    coalesce(reference.display_name, companies.company_name, companies.ticker) as display_name,
    companies.company_name as sec_company_name,
    reference.sector,
    reference.ticker is not null as has_reference_data

from companies
left join reference
    on companies.ticker = reference.ticker
