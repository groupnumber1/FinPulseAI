-- A derived Q4 EPS (Q4 net income / Q4 diluted shares, int_quarterly_metrics)
-- should be close to a rough second estimate: annual EPS minus the three
-- reported quarters' EPS. The two differ by a few cents when the share count
-- moved during the year; a bigger gap means a shares or tagging error.
{{ config(severity='warn') }}

with eps as (

    select cik, ticker, period_start, period_end, value, is_derived
    from {{ ref('int_quarterly_metrics') }}
    where metric_key = 'eps_diluted'

),

annual as (

    select f.cik, f.period_start, f.period_end, f.value
    from {{ ref('int_xbrl_facts_dedup') }} as f
    where f.concept = 'EarningsPerShareDiluted' and f.unit = 'USD/shares' and f.period_type = 'annual'

),

check_q4 as (

    select
        q4.ticker,
        q4.period_end,
        q4.value as derived_q4_eps,
        a.value - sum(q.value) as annual_minus_quarters
    from eps as q4
    inner join annual as a on a.cik = q4.cik and a.period_end = q4.period_end
    inner join eps as q on q.cik = q4.cik and not q.is_derived
        and q.period_start >= a.period_start and q.period_end < a.period_end
    where q4.is_derived
    group by q4.ticker, q4.period_end, q4.value, a.value
    having count(*) = 3

)

select *, derived_q4_eps - annual_minus_quarters as gap
from check_q4
where abs(derived_q4_eps - annual_minus_quarters) > greatest(0.05, 0.05 * abs(annual_minus_quarters))
