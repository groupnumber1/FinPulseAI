-- Fiscal year and quarter for every filing. Grain: one row per filing.
--
-- SEC's own labels can't be used as-is: Disney's three FY2022 10-Qs are
-- labeled "FY", and Visa's latest 10-Q has no facts (so no label). Instead:
--   fiscal_quarter: 10-K = Q4; a 10-Q's quarter = quarters elapsed since the
--                   previous fiscal year end (from annual XBRL periods).
--   fiscal_year:    the label of the 10-K that closes that fiscal year (10-K
--                   labels are reliable), or the latest 10-K + 1 for the
--                   year still in progress. Using 10-K labels matters because
--                   companies name years differently: Target's fiscal 2024
--                   ends Feb 1, 2025.

with filings as (

    select * from {{ ref('stg_sec_filings') }}

),

sec_labels as (

    select distinct accession_no, filing_fiscal_year, filing_fiscal_period
    from {{ ref('stg_xbrl_facts') }}

),

-- Every fiscal year end we know of, including years before the filing
-- window (10-Ks carry up to 3 years of annual comparatives).
fiscal_year_ends as (

    select distinct cik, period_end as fiscal_year_end
    from {{ ref('int_xbrl_facts_dedup') }}
    where period_type = 'annual'

),

annual_reports as (

    select
        filings.cik,
        filings.period_end_date as fiscal_year_end,
        sec_labels.filing_fiscal_year as fiscal_year
    from filings
    inner join sec_labels
        on filings.accession_no = sec_labels.accession_no
    where filings.form = '10-K'

),

with_previous_year_end as (

    select
        filings.accession_no,
        filings.cik,
        filings.ticker,
        filings.form,
        filings.period_end_date,
        max(fiscal_year_ends.fiscal_year_end) as previous_fiscal_year_end
    from filings
    left join fiscal_year_ends
        on filings.cik = fiscal_year_ends.cik
        and fiscal_year_ends.fiscal_year_end < filings.period_end_date
    group by 1, 2, 3, 4, 5

),

-- The 10-K closing each filing's fiscal year (the filing itself for a 10-K).
closing_annual_report as (

    select
        q.accession_no,
        min_by(a.fiscal_year, a.fiscal_year_end) as fiscal_year
    from with_previous_year_end as q
    inner join annual_reports as a
        on a.cik = q.cik
        and a.fiscal_year_end >= q.period_end_date
    group by 1

),

-- For the year still in progress: the latest 10-K before the filing.
prior_annual_report as (

    select
        q.accession_no,
        max(a.fiscal_year) as fiscal_year
    from with_previous_year_end as q
    inner join annual_reports as a
        on a.cik = q.cik
        and a.fiscal_year_end < q.period_end_date
    group by 1

),

labeled as (

    select
        q.accession_no,
        q.cik,
        q.ticker,
        q.form,
        q.period_end_date,

        case
            when q.form = '10-K' then 4
            -- ~91 days per quarter; round() absorbs 12/13/16-week quarters.
            else round(datediff(day, q.previous_fiscal_year_end, q.period_end_date) / 91.3)
        end as fiscal_quarter,

        coalesce(closing.fiscal_year, prior.fiscal_year + 1) as fiscal_year

    from with_previous_year_end as q
    left join closing_annual_report as closing
        on q.accession_no = closing.accession_no
    left join prior_annual_report as prior
        on q.accession_no = prior.accession_no

)

select
    labeled.*,
    'FY' || labeled.fiscal_year || ' Q' || labeled.fiscal_quarter as fiscal_label,
    sec_labels.filing_fiscal_period as sec_fiscal_period
from labeled
left join sec_labels
    on labeled.accession_no = sec_labels.accession_no
