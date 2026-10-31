-- Fact table. Grain: one row per company, per reporting period (period_end).
-- In practice this is one row per filing - accession_no and form are kept as
-- degenerate dimensions since they have no attributes of their own worth a
-- separate dimension table.

with quarterly as (

    select * from {{ ref('int_quarterly_metrics') }}

),

-- Each period_end's metrics usually all come from one filing; on the rare
-- case they don't (e.g. a late amendment restating one line item), the most
-- recently filed value represents the period.
filing_per_period as (

    select cik, ticker, period_end, accession_no, filed_date
    from quarterly
    qualify row_number() over (
        partition by cik, period_end
        order by filed_date desc, accession_no desc
    ) = 1

),

pivoted as (

    select
        cik,
        ticker,
        period_end,
        max(case when metric_key = 'revenue' then value end) as revenue,
        max(case when metric_key = 'operating_income' then value end) as operating_income,
        max(case when metric_key = 'net_income' then value end) as net_income,
        max(case when metric_key = 'eps_diluted' then value end) as eps_diluted,
        max(case when metric_key = 'total_assets' then value end) as total_assets,
        max(case when metric_key = 'current_assets' then value end) as current_assets,
        max(case when metric_key = 'total_liabilities' then value end) as total_liabilities,
        max(case when metric_key = 'current_liabilities' then value end) as current_liabilities,
        max(case when metric_key = 'equity' then value end) as equity,
        max(case when metric_key = 'cash' then value end) as cash,
        max(case when metric_key = 'long_term_debt' then value end) as long_term_debt,
        max(case when metric_key = 'operating_cash_flow' then value end) as operating_cash_flow
    from quarterly
    group by cik, ticker, period_end

),

enriched as (

    select
        p.cik,
        p.ticker,
        p.period_end,
        f.accession_no,
        f.filed_date,
        sf.form,
        p.revenue,
        p.operating_income,
        p.net_income,
        p.eps_diluted,
        p.total_assets,
        p.current_assets,
        p.total_liabilities,
        p.current_liabilities,
        p.equity,
        p.cash,
        p.long_term_debt,
        p.operating_cash_flow
    from pivoted as p
    inner join filing_per_period as f
        on p.cik = f.cik
        and p.period_end = f.period_end
    left join {{ ref('stg_sec_filings') }} as sf
        on f.accession_no = sf.accession_no

),

with_derived as (

    select
        *,
        -- derived measures; nullif avoids divide-by-zero, not missing data
        current_assets / nullif(current_liabilities, 0) as current_ratio,
        total_liabilities / nullif(equity, 0) as debt_to_equity,
        net_income / nullif(revenue, 0) as net_margin,
        operating_income / nullif(revenue, 0) as operating_margin,
        net_income / nullif(equity, 0) as roe,
        -- quarters are one row per company per period_end, in period order,
        -- so lagging 4 rows back is the same quarter a year earlier
        revenue / nullif(lag(revenue, 4) over (partition by cik order by period_end), 0) - 1
            as revenue_growth_yoy
    from enriched

)

select
    dc.company_key,
    fd_filed.date_key as filed_date_key,
    fd_period.date_key as period_end_date_key,
    w.accession_no,
    w.form,
    w.revenue,
    w.operating_income,
    w.net_income,
    w.eps_diluted,
    w.total_assets,
    w.current_assets,
    w.total_liabilities,
    w.current_liabilities,
    w.equity,
    w.cash,
    w.long_term_debt,
    w.operating_cash_flow,
    w.current_ratio,
    w.debt_to_equity,
    w.net_margin,
    w.operating_margin,
    w.roe,
    w.revenue_growth_yoy
from with_derived as w
inner join {{ ref('dim_company') }} as dc
    on w.ticker = dc.ticker
left join {{ ref('dim_date') }} as fd_filed
    on w.filed_date = fd_filed.full_date
left join {{ ref('dim_date') }} as fd_period
    on w.period_end = fd_period.full_date
