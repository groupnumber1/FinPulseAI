-- Staging model for SEC filing metadata (10-K / 10-Q).
-- Grain: one row per filing (accession number).
-- Job: rename + standardize keys only. Display-name cleanup belongs in dim_company.

with source as (

    select * from {{ source('raw', 'raw_sec_filings') }}

),

renamed as (

    select
        -- identifiers
        accession_no,
        -- SEC's canonical CIK is 10 digits, zero-padded (Apple = 0000320193).
        -- RAW stores it unpadded (320193); pad here so every model joins on one format.
        lpad(cik, 10, '0') as cik,
        ticker,
        company_name,

        -- filing details
        form,
        filed_date,
        period_of_report as period_end_date,
        primary_doc_url as filing_url,

        -- provenance
        source_url,
        extracted_at,
        _loaded_at as loaded_at

    from source

)

select * from renamed
