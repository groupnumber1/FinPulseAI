-- One value per company, concept, unit and period.
-- The same period is reported in several filings (prior-year comparatives,
-- restatements). Rule: the LATEST filing wins, because restatements exist to
-- correct earlier numbers. 39 periods have differing values across filings,
-- e.g. Peloton's Q1 2021 operating income: -13.7M (10-Q), restated -14.1M (10-K).

-- Facts a person reviewed and found mistagged (seeds/xbrl_fact_exclusions.csv)
-- are dropped first, so the next-latest filing's value wins for that period.

with facts as (

    select * from {{ ref('stg_xbrl_facts') }}

),

exclusions as (

    select * from {{ ref('xbrl_fact_exclusions') }}

),

valid_facts as (

    select facts.*
    from facts
    left join exclusions
        on facts.accession_no = exclusions.accession_no
        and facts.taxonomy = exclusions.taxonomy
        and facts.concept = exclusions.concept
        and facts.unit = exclusions.unit
        and equal_null(facts.period_start, exclusions.period_start)
        and facts.period_end = exclusions.period_end
    where exclusions.accession_no is null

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

    from valid_facts

    -- Keep only the newest filing per period. accession_no breaks ties if
    -- two filings share a filed_date.
    qualify row_number() over (
        partition by cik, taxonomy, concept, unit, period_start, period_end
        order by filed_date desc, accession_no desc
    ) = 1

)

select * from ranked
