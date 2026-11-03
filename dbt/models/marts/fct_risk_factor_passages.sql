-- Risk-factor passages for retrieval. Grain: one row per passage of one 10-K.
-- Queried by the search_risk_factors tool (src/tools/warehouse.py), which
-- ranks passages by cosine similarity to an embedded question. Each row
-- carries the filing it came from, so every passage can be cited.

with passages as (

    select * from {{ ref('stg_risk_passages') }}

),

filings as (

    select accession_no, cik, filing_url from {{ ref('stg_sec_filings') }}

),

fiscal as (

    select accession_no, fiscal_year, fiscal_label from {{ ref('int_fiscal_quarters') }}

),

companies as (

    select company_key, cik from {{ ref('dim_company') }}

)

select
    companies.company_key,
    cast(to_char(passages.filed_date, 'YYYYMMDD') as integer) as filed_date_key,

    passages.accession_no,
    passages.passage_no,
    passages.ticker,
    passages.filed_date,
    fiscal.fiscal_year,
    fiscal.fiscal_label,
    filings.filing_url,

    passages.passage_text,
    passages.passage_chars,
    passages.embedding,
    passages.embedding_model

from passages
inner join filings
    on passages.accession_no = filings.accession_no
inner join companies
    on filings.cik = companies.cik
left join fiscal
    on passages.accession_no = fiscal.accession_no
