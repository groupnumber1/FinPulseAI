-- Staging model for 10-K Item 1A "Risk Factors" text (extract_risk_factors).
-- Grain: one row per 10-K filing (accession number).
-- Some 10-Ks have no row: when Item 1A can't be located (e.g. Intel's recent
-- layout), the extractor logs a warning and skips it.

with source as (

    select * from {{ source('raw', 'raw_risk_factors') }}

),

renamed as (

    select
        accession_no,
        ticker,
        filed_date,
        risk_text,

        -- size of the disclosure, so year-over-year changes can be compared
        length(risk_text) as risk_text_chars,
        regexp_count(risk_text, '\\S+') as risk_text_words,

        -- provenance
        content_hash,
        source_url,
        extracted_at,
        _loaded_at as loaded_at

    from source

)

select * from renamed
