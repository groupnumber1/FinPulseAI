-- Standard metrics per company per fiscal quarter, in long format
-- (one row per company, metric, period). Pivoted to wide in the marts.
--
-- Balance-sheet metrics: the instant value at the period end.
-- Income / cash-flow metrics: the 3-month value. When a company only reports
-- year-to-date figures (all Q4s, and cash flow in Q2/Q3), the quarter is
-- derived from the running total: figures sharing a fiscal-year start date
-- are cumulative (Q1, 6-month, 9-month, annual), so
--     quarter = this cumulative value - the previous cumulative value.
-- e.g. Apple FY2025 Q4 revenue = 416,161M annual - 313,695M 9-month = 102,466M.

with facts as (

    select * from {{ ref('int_xbrl_facts_dedup') }}

),

metric_map as (

    -- Cover-page facts (shares outstanding) are dated at the filing, not the
    -- quarter end, so they don't belong in a quarter-end series.
    select * from {{ ref('standard_metric_map') }}
    where statement <> 'cover'

),

-- Map concepts to metrics. If several concepts map to one metric for the same
-- period, keep the lowest priority number.
mapped as (

    select
        f.cik,
        f.ticker,
        m.metric_key,
        m.statement,
        f.concept,
        f.unit,
        f.period_type,
        f.period_start,
        f.period_end,
        f.value,
        f.accession_no,
        f.filed_date
    from facts as f
    inner join metric_map as m
        on f.taxonomy = m.taxonomy
        and f.concept = m.concept
        and f.unit = m.unit

    qualify row_number() over (
        partition by f.cik, m.metric_key, f.period_start, f.period_end
        order by m.priority
    ) = 1

),

balance_sheet as (

    select
        cik, ticker, metric_key, statement, concept, unit,
        period_start, period_end, value,
        false as is_derived,
        accession_no, filed_date,
        null as derived_from_accession_no,
        null as derived_from_concept
    from mapped
    where period_type = 'instant'

),

reported_quarters as (

    select
        cik, ticker, metric_key, statement, concept, unit,
        period_start, period_end, value,
        false as is_derived,
        accession_no, filed_date,
        null as derived_from_accession_no,
        null as derived_from_concept
    from mapped
    where period_type = 'quarter'

),

running_totals as (

    select
        *,
        lag(value) over (partition by cik, metric_key, period_start order by period_end) as prev_value,
        lag(period_end) over (partition by cik, metric_key, period_start order by period_end) as prev_period_end,
        lag(accession_no) over (partition by cik, metric_key, period_start order by period_end) as prev_accession_no,
        lag(concept) over (partition by cik, metric_key, period_start order by period_end) as prev_concept
    from mapped
    -- Only dollar amounts add up across quarters. EPS does not (share counts
    -- change during the year), so Q4 EPS stays unknown rather than wrong.
    where period_type in ('quarter', 'ytd', 'annual')
        and unit = 'USD'

),

derived_quarters as (

    select
        cik, ticker, metric_key, statement, concept, unit,
        dateadd(day, 1, prev_period_end) as period_start,
        period_end,
        value - prev_value as value,
        true as is_derived,
        accession_no, filed_date,
        prev_accession_no as derived_from_accession_no,
        -- The concept the subtracted running total used. Concepts are picked
        -- per period, so two periods could pick different aliases;
        -- assert_derived_quarters_use_one_concept checks they never do.
        prev_concept as derived_from_concept
    from running_totals
    -- Subtract only neighbours one quarter apart. If a 6-month figure is
    -- missing, 9-month minus 3-month would be two quarters, not one.
    where prev_period_end is not null
        and datediff(day, prev_period_end, period_end) < 120

),

all_quarters as (

    select * from reported_quarters
    union all
    select * from derived_quarters

),

quarters as (

    select
        *,
        -- Where a quarter was both reported and derivable, how far apart are
        -- they? Should be ~0; assert_derived_quarters_match_reported checks it.
        max(case when not is_derived then value end) over (partition by cik, metric_key, period_end)
            - max(case when is_derived then value end) over (partition by cik, metric_key, period_end)
            as reported_minus_derived
    from all_quarters

    -- Reported beats derived.
    qualify row_number() over (
        partition by cik, metric_key, period_end
        order by is_derived
    ) = 1

)

select
    cik, ticker, metric_key, statement, concept, unit,
    period_start, period_end, value,
    is_derived, accession_no, filed_date, derived_from_accession_no, derived_from_concept,
    null as reported_minus_derived
from balance_sheet

union all

select
    cik, ticker, metric_key, statement, concept, unit,
    period_start, period_end, value,
    is_derived, accession_no, filed_date, derived_from_accession_no, derived_from_concept,
    reported_minus_derived
from quarters
