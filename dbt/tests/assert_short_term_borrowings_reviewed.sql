-- ShortTermBorrowings is a last-resort tag for current debt: for some
-- companies it is their only current-debt line (Netflix's "Short-term debt",
-- J&J's "Loans and notes payable"), but others also have current maturities
-- of long-term debt they don't tag as a total (Caterpillar, whose facts are
-- excluded in seeds/xbrl_fact_exclusions.csv). When it feeds total debt
-- (noncurrent + current, because no total is reported), it would then
-- understate it. So it may feed total debt only for companies a person has
-- checked: add a ticker to the list after reading its balance sheet.
-- (Elsewhere, e.g. Wayfair, it only fills the current-debt column, which the
-- tools don't show.)

select q.ticker, q.period_end, q.value
from {{ ref('int_quarterly_metrics') }} as q
where q.metric_key = 'long_term_debt_current'
    and q.concept = 'ShortTermBorrowings'
    and q.ticker not in ('NFLX', 'JNJ')
    and not exists (
        select 1
        from {{ ref('int_quarterly_metrics') }} as t
        where t.cik = q.cik
            and t.period_end = q.period_end
            and t.metric_key = 'long_term_debt'
    )
