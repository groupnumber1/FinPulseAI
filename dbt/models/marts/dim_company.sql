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

)

select
    -- Surrogate key: a hash of the natural key. Facts join on this instead
    -- of CIK, so the warehouse doesn't depend on SEC's identifier format.
    {{ dbt_utils.generate_surrogate_key(['latest_identity.cik']) }} as company_key,
    latest_identity.cik,
    latest_identity.ticker,
    reference.display_name,
    latest_identity.company_name as sec_company_name,
    reference.sector

from latest_identity
left join reference
    on latest_identity.ticker = reference.ticker
