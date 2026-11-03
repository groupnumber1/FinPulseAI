-- Quarterly financials fact. Grain: one row per company per fiscal quarter,
-- one per filing: a 10-Q's own quarter, or Q4 for a 10-K (annual minus
-- 9-month year-to-date). Annual totals are deliberately not mixed in.
--
-- Missing values stay NULL (unknown), never 0. Ratios whose denominator is
-- zero or negative are NULL, because e.g. debt / negative equity yields a
-- negative "leverage" that reads as healthier than it is (Boeing 2020-2025).

with filings as (

    select * from {{ ref('stg_sec_filings') }}

),

fiscal as (

    select * from {{ ref('int_fiscal_quarters') }}

),

metrics as (

    select * from {{ ref('int_quarterly_metrics') }}

),

companies as (

    select company_key, cik from {{ ref('dim_company') }}

),

risk_changes as (

    select * from {{ ref('int_risk_factor_changes') }}

),

-- Long -> wide: one column per metric, for the filing's own period end.
pivoted as (

    select
        cik,
        period_end,
        {% for metric in var('financial_metrics') -%}
        max(case when metric_key = '{{ metric }}' then value end) as {{ metric }},
        {% endfor -%}
        -- provenance
        max(case when metric_key = 'revenue' then concept end) as revenue_concept,
        max(case when metric_key = 'equity' then concept end) as equity_concept,
        max(case when metric_key = 'cash' then concept end) as cash_concept,
        count(*) as metrics_reported,
        listagg(case when is_derived then metric_key end, ', ')
            within group (order by metric_key) as derived_metrics
    from metrics
    group by cik, period_end

),

-- Same metrics one quarter and one year earlier, matched by date window
-- (fiscal quarters are 12-17 weeks long, so exact offsets don't work).
prior_periods as (

    select
        cur.cik,
        cur.period_end,
        max(case when datediff(day, prev.period_end, cur.period_end) between 77 and 125
                 then prev.revenue end) as revenue_prior_quarter,
        max(case when datediff(day, prev.period_end, cur.period_end) between 350 and 380
                 then prev.revenue end) as revenue_prior_year,
        max(case when datediff(day, prev.period_end, cur.period_end) between 350 and 380
                 then prev.net_income end) as net_income_prior_year
    from pivoted as cur
    inner join pivoted as prev
        on cur.cik = prev.cik
        and prev.period_end < cur.period_end
        and datediff(day, prev.period_end, cur.period_end) <= 380
    group by cur.cik, cur.period_end

),

joined as (

    select
        companies.company_key,
        cast(to_char(filings.filed_date, 'YYYYMMDD') as integer) as filed_date_key,
        cast(to_char(filings.period_end_date, 'YYYYMMDD') as integer) as period_end_date_key,

        -- degenerate dimensions (filing attributes with no table of their own)
        filings.accession_no,
        filings.form,
        filings.filing_url,

        filings.ticker,
        fiscal.fiscal_year,
        fiscal.fiscal_quarter,
        fiscal.fiscal_label,
        filings.period_end_date,
        filings.filed_date,

        -- base measures (USD, except eps_diluted in USD per share)
        pivoted.revenue,
        pivoted.operating_income,
        pivoted.net_income,
        pivoted.eps_diluted,
        pivoted.operating_cash_flow,
        pivoted.total_assets,
        pivoted.current_assets,
        -- Target reports no total Liabilities; assets - equity fills the gap.
        coalesce(pivoted.total_liabilities, pivoted.total_assets - pivoted.equity)
            as total_liabilities,
        pivoted.total_liabilities is null
            and pivoted.total_assets is not null
            and pivoted.equity is not null as total_liabilities_is_derived,
        pivoted.current_liabilities,
        pivoted.equity,
        pivoted.cash,
        -- Most companies report only noncurrent + current portions each
        -- quarter; the LongTermDebt total appears mainly in annual notes.
        coalesce(
            pivoted.long_term_debt,
            pivoted.long_term_debt_noncurrent + pivoted.long_term_debt_current
        ) as long_term_debt,
        pivoted.long_term_debt is null
            and pivoted.long_term_debt_noncurrent is not null
            and pivoted.long_term_debt_current is not null as long_term_debt_is_derived,
        pivoted.long_term_debt_noncurrent,
        pivoted.long_term_debt_current,

        prior_periods.revenue_prior_quarter,
        prior_periods.revenue_prior_year,
        prior_periods.net_income_prior_year,

        -- 10-K rows only: Item 1A word-count change vs the prior 10-K
        risk_changes.risk_language_delta,
        risk_changes.risk_text_changed,

        -- provenance
        pivoted.revenue_concept,
        pivoted.equity_concept,
        pivoted.cash_concept,
        coalesce(pivoted.metrics_reported, 0) as metrics_reported,
        pivoted.derived_metrics

    from filings
    inner join fiscal
        on filings.accession_no = fiscal.accession_no
    inner join companies
        on filings.cik = companies.cik
    left join pivoted
        on filings.cik = pivoted.cik
        and filings.period_end_date = pivoted.period_end
    left join prior_periods
        on filings.cik = prior_periods.cik
        and filings.period_end_date = prior_periods.period_end
    left join risk_changes
        on filings.accession_no = risk_changes.accession_no

)

select
    *,

    -- derived measures: quarterly, not annualized
    current_assets / nullif(current_liabilities, 0) as current_ratio,
    case when equity > 0 then long_term_debt / equity end as debt_to_equity,
    operating_income / nullif(revenue, 0) as operating_margin,
    net_income / nullif(revenue, 0) as net_margin,
    case when equity > 0 then net_income / equity end as roe_quarterly,
    revenue / nullif(revenue_prior_year, 0) - 1 as revenue_growth_yoy,
    revenue / nullif(revenue_prior_quarter, 0) - 1 as revenue_growth_qoq,
    case when net_income_prior_year > 0
         then net_income / net_income_prior_year - 1 end as net_income_growth_yoy,
    equity <= 0 as has_negative_equity

from joined
