-- Each 10-K's Risk Factors compared with the same company's previous 10-K.
-- Grain: one row per 10-K that has risk-factor text.
--
-- risk_language_delta = relative change in Item 1A word count vs the prior
-- 10-K (+0.12 = the section grew 12%). A growing risk section is a simple,
-- explainable signal that the company is disclosing more or new risks; the
-- passage-level "what changed" (new / modified / removed) comes later with
-- the RAG layer.

with risk_factors as (

    select * from {{ ref('stg_risk_factors') }}

),

filings as (

    select accession_no, cik, period_end_date
    from {{ ref('stg_sec_filings') }}

),

ordered as (

    select
        filings.cik,
        risk_factors.ticker,
        risk_factors.accession_no,
        risk_factors.filed_date,
        filings.period_end_date,
        risk_factors.risk_text_words,
        risk_factors.content_hash,

        lag(risk_factors.accession_no) over (partition by risk_factors.ticker order by filings.period_end_date) as prior_accession_no,
        lag(risk_factors.filed_date) over (partition by risk_factors.ticker order by filings.period_end_date) as prior_filed_date,
        lag(risk_factors.risk_text_words) over (partition by risk_factors.ticker order by filings.period_end_date) as prior_risk_text_words,
        lag(risk_factors.content_hash) over (partition by risk_factors.ticker order by filings.period_end_date) as prior_content_hash

    from risk_factors
    inner join filings
        on risk_factors.accession_no = filings.accession_no

)

select
    cik,
    ticker,
    accession_no,
    filed_date,
    period_end_date,
    risk_text_words,
    prior_accession_no,
    prior_filed_date,
    prior_risk_text_words,
    risk_text_words - prior_risk_text_words as risk_words_added,
    risk_text_words / nullif(prior_risk_text_words, 0) - 1 as risk_language_delta,
    -- Null for each company's first 10-K in the window (nothing to compare).
    case when prior_content_hash is not null
         then content_hash <> prior_content_hash end as risk_text_changed
from ordered
