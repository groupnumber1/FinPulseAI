-- Where a company reported a 3-month figure AND it can be derived from
-- year-to-date totals, the two should agree. A gap means a restatement or a
-- tagging error in a filing (e.g. Intel's Aug 2024 10-Q tagged H1 2023
-- revenue with H1 2022 dates). The reported value is used either way; this
-- makes the gap visible for review. Ignores rounding: companies reporting in
-- millions differ by ~1M.
{{ config(severity='warn') }}

select
    ticker,
    metric_key,
    period_end,
    value as reported_value,
    value - reported_minus_derived as derived_value,
    reported_minus_derived
from {{ ref('int_quarterly_metrics') }}
where reported_minus_derived is not null
    and abs(reported_minus_derived) > 2000000
    and abs(reported_minus_derived) > 0.01 * abs(value)
