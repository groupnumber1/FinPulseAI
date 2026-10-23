-- TODO: rename/cast columns, upper-case ticker, filter to FILING_FORMS,
-- dedupe on accession_no keeping latest _loaded_at.
select
    accession_no,
    cik,
    upper(ticker)      as ticker,
    form,
    filed_date,
    period_of_report,
    primary_doc_url,
    _loaded_at
from {{ source('raw', 'raw_sec_filings') }}
