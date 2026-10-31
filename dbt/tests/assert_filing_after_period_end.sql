-- A company can't file a report before the period it covers has ended.
-- Returns offending rows; 0 rows = pass.
select accession_no, ticker, form, filed_date, period_end_date
from {{ ref('stg_sec_filings') }}
where filed_date < period_end_date
