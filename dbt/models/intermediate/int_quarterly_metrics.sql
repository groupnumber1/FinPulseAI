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

-- Map concepts to metrics: every alias, with its priority.
mapped_all as (

    select
        m.priority,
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

),

-- If several concepts map to one metric for the same period, keep the
-- lowest priority number.
mapped as (

    select * exclude priority
    from mapped_all
    qualify row_number() over (
        partition by cik, metric_key, period_start, period_end
        order by priority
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
        lag(value) over (partition by cik, metric_key, concept, period_start order by period_end) as prev_value,
        lag(period_end) over (partition by cik, metric_key, concept, period_start order by period_end) as prev_period_end,
        lag(accession_no) over (partition by cik, metric_key, concept, period_start order by period_end) as prev_accession_no,
        lag(concept) over (partition by cik, metric_key, concept, period_start order by period_end) as prev_concept
    -- Every alias, each with its own running total, so a derived quarter
    -- always subtracts two figures of the same concept (Nvidia, Tesla and
    -- Pfizer tagged some 9-month revenue "Revenues" and the annual figure
    -- "RevenueFromContract..."). The best alias is picked after subtracting.
    from mapped_all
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
        -- The concept the subtracted running total used; always the same
        -- as `concept` (assert_derived_quarters_use_one_concept checks).
        prev_concept as derived_from_concept
    from running_totals
    -- Subtract only neighbours one quarter apart. If a 6-month figure is
    -- missing, 9-month minus 3-month would be two quarters, not one.
    where prev_period_end is not null
        and datediff(day, prev_period_end, period_end) < 120
    qualify row_number() over (
        partition by cik, metric_key, prev_period_end, period_end
        order by priority
    ) = 1

),

-- Q4 EPS. A 10-K reports EPS for the year, not for Q4, and EPS can't be
-- subtracted (share counts change during the year). Instead, as companies do:
--     Q4 EPS = Q4 net income / Q4 average diluted shares,
-- where Q4 shares come from the time-weighted annual average:
--     annual shares x days in the year = sum over quarters of (shares x days)
--     Q4 shares = (annual x year days - Q1..Q3 shares x their days) / Q4 days.
-- Needs the annual figure and all three reported quarters of the same fiscal
-- year, and agreement with a second estimate (eps_check below).
diluted_shares as (

    select cik, period_type, period_start, period_end, value, accession_no, filed_date
    from mapped
    where metric_key = 'diluted_shares'

),

q4_shares as (

    select
        fy.cik,
        fy.period_end,
        fy.accession_no,
        fy.filed_date,
        (fy.value * (datediff(day, fy.period_start, fy.period_end) + 1)
            - sum(q.value * (datediff(day, q.period_start, q.period_end) + 1)))
            / datediff(day, max(q.period_end), fy.period_end) as shares
    from diluted_shares as fy
    inner join diluted_shares as q
        on q.cik = fy.cik
        and q.period_type = 'quarter'
        and q.period_start >= fy.period_start
        and q.period_end < fy.period_end
    where fy.period_type = 'annual'
    group by fy.cik, fy.period_start, fy.period_end, fy.value, fy.accession_no, fy.filed_date
    having count(*) = 3

),

derived_q4_eps as (

    select
        ni.cik, ni.ticker,
        'eps_diluted' as metric_key,
        'income' as statement,
        'EarningsPerShareDiluted' as concept,
        'USD/shares' as unit,
        ni.period_start, ni.period_end,
        round(ni.value / s.shares, 2) as value,    -- cents, as companies report EPS
        true as is_derived,
        s.accession_no, s.filed_date,
        ni.derived_from_accession_no,
        'EarningsPerShareDiluted' as derived_from_concept
    from derived_quarters as ni
    inner join q4_shares as s
        on s.cik = ni.cik
        and s.period_end = ni.period_end
    where ni.metric_key = 'net_income'
        and s.shares > 0

),

-- A second, rough estimate: annual EPS minus the three reported quarters.
-- The share-count identity breaks in years that mix loss and profit quarters
-- (a loss quarter's diluted shares leave out convertible shares, which would
-- make the loss look smaller), e.g. Carnival FY2023-24. Where the two
-- estimates disagree by more than 5 cents (or 5%), Q4 EPS stays unknown
-- rather than wrong. assert_derived_q4_eps_is_plausible re-checks this.
eps_check as (

    select a.cik, a.period_end, a.value - sum(q.value) as annual_minus_quarters
    from mapped as a
    inner join reported_quarters as q
        on q.cik = a.cik
        and q.metric_key = 'eps_diluted'
        and q.period_start >= a.period_start
        and q.period_end < a.period_end
    where a.metric_key = 'eps_diluted'
        and a.period_type = 'annual'
    group by a.cik, a.period_start, a.period_end, a.value
    having count(*) = 3

),

checked_q4_eps as (

    select d.*
    from derived_q4_eps as d
    inner join eps_check as c
        on c.cik = d.cik
        and c.period_end = d.period_end
    where abs(d.value - c.annual_minus_quarters)
        <= greatest(0.05, 0.05 * abs(c.annual_minus_quarters))

),

all_quarters as (

    select * from reported_quarters
    union all
    select * from derived_quarters
    union all
    select * from checked_q4_eps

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
-- Share counts are only an input to Q4 EPS, not a metric of their own.
where metric_key <> 'diluted_shares'
