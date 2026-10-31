-- Staging model for XBRL financial facts (SEC companyfacts API).
-- Grain: one reported value per (cik, taxonomy, concept, unit, period, filing).
-- The same period is repeated across filings (comparatives, restatements);
-- de-duplication happens in int_xbrl_facts_dedup, not here.

with source as (

    select * from {{ source('raw', 'raw_xbrl_facts') }}

),

renamed as (

    select
        -- identifiers
        lpad(cik, 10, '0') as cik,
        ticker,
        accession_no,

        -- what was reported
        taxonomy,
        concept,
        unit,
        value,

        -- the period the VALUE covers. period_start is null for balance-sheet
        -- items (Assets, Cash...), which are measured at a single date.
        period_start,
        period_end,
        datediff(day, period_start, period_end) as duration_days,

        -- Classify by length, not by label: Costco's 12-week quarters make
        -- "6 months" 167 days, so fixed month counts would misclassify them.
        case
            when period_start is null then 'instant'
            when datediff(day, period_start, period_end) < 120 then 'quarter'
            when datediff(day, period_start, period_end) <= 340 then 'ytd'
            else 'annual'
        end as period_type,

        -- SEC's fiscal_year / fiscal_period describe the FILING this row came
        -- from, not the period of the value (a 2026 10-Q's prior-year
        -- comparative still says fiscal_year 2026). Renamed so nobody uses
        -- them to identify a value's period by mistake.
        fiscal_year as filing_fiscal_year,
        fiscal_period as filing_fiscal_period,
        form as filing_form,
        filed_date,

        -- SEC's single canonical value for a calendar period (e.g. CY2025Q2);
        -- null on comparative/superseded rows
        frame,

        -- provenance
        source_url,
        extracted_at,
        _loaded_at as loaded_at

    from source

)

select * from renamed
