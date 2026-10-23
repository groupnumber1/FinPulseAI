-- TODO: light text cleanup (strip HTML remnants, normalize whitespace).
select
    accession_no,
    upper(ticker) as ticker,
    filed_date,
    risk_text,
    _loaded_at
from {{ source('raw', 'raw_risk_factors') }}
