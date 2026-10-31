-- Accounting identity: assets = liabilities + equity (including noncontrolling
-- interests). Flags quarters where reported figures are off by more than 2%,
-- which points at a wrong concept mapping or a bad fact. Skips rows where
-- liabilities were themselves derived from this identity.
{{ config(severity='warn') }}

with financials as (

    select * from {{ ref('fct_company_financials') }}
    where not total_liabilities_is_derived

),

equity_incl_nci as (

    -- From the dedup model: int_quarterly_metrics keeps only the preferred
    -- equity concept, so the NCI-inclusive figure is dropped there.
    select cik, period_end, value
    from {{ ref('int_xbrl_facts_dedup') }}
    where concept = 'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest'
        and period_type = 'instant'

)

select
    f.ticker,
    f.fiscal_label,
    f.total_assets,
    f.total_liabilities,
    coalesce(e.value, f.equity) as total_equity,
    f.total_assets - f.total_liabilities - coalesce(e.value, f.equity) as gap
from financials as f
inner join {{ ref('dim_company') }} as c
    on f.company_key = c.company_key
left join equity_incl_nci as e
    on c.cik = e.cik
    and f.period_end_date = e.period_end
where abs(f.total_assets - f.total_liabilities - coalesce(e.value, f.equity))
    > 0.02 * f.total_assets
