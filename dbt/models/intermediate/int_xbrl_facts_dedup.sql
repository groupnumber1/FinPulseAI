-- One value per company, concept, unit and period.
-- The same period is reported in several filings (prior-year comparatives,
-- restatements). Rule: the LATEST filing wins, because restatements exist to
-- correct earlier numbers. 39 periods have differing values across filings,
-- e.g. Peloton's Q1 2021 operating income: -13.7M (10-Q), restated -14.1M (10-K).

with facts as (

    select * from {{ ref('stg_xbrl_facts') }}

),

ranked as (

    select
        *,

        -- How many filings reported this period, and did they disagree?
        -- Lets reviewers see which numbers were restated.
        count(*) over (
            partition by cik, taxonomy, concept, unit, period_start, period_end
        ) as reported_in_filings,

        count(distinct value) over (
            partition by cik, taxonomy, concept, unit, period_start, period_end
        ) > 1 as was_restated

    from facts

    -- Keep only the newest filing per period. accession_no breaks ties if
    -- two filings share a filed_date.
    qualify row_number() over (
        partition by cik, taxonomy, concept, unit, period_start, period_end
        order by filed_date desc, accession_no desc
    ) = 1

)

select * from ranked
