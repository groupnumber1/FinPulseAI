-- Where SEC's label is a valid quarter (Q1-Q3 on a 10-Q, FY on a 10-K), the
-- position-derived quarter should agree with it. Known-bad SEC labels (Disney's
-- "FY" 10-Qs) and missing ones (Visa's latest) are skipped, not compared.
{{ config(severity='warn') }}

select ticker, form, period_end_date, fiscal_label, sec_fiscal_period
from {{ ref('int_fiscal_quarters') }}
where (form = '10-Q' and sec_fiscal_period in ('Q1', 'Q2', 'Q3')
        and sec_fiscal_period <> 'Q' || fiscal_quarter)
    or (form = '10-K' and sec_fiscal_period <> 'FY')
