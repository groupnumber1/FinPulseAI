-- Warn when a company reports two ALIAS concepts for the same metric and
-- period with different values (e.g. both revenue concepts, but disagreeing).
-- Priority still picks one; this makes the disagreement visible so a human
-- can check the filing. Fallback concepts are excluded: they are different
-- measures by design, so differences are expected.
{{ config(severity='warn') }}

with mapped as (

    select
        f.cik,
        f.ticker,
        m.metric_key,
        f.period_start,
        f.period_end,
        f.concept,
        f.value
    from {{ ref('int_xbrl_facts_dedup') }} as f
    inner join {{ ref('standard_metric_map') }} as m
        on f.taxonomy = m.taxonomy
        and f.concept = m.concept
        and f.unit = m.unit
    where m.match_type = 'alias'

)

select
    cik,
    ticker,
    metric_key,
    period_start,
    period_end,
    listagg(concept || '=' || value, '; ') as reported_values
from mapped
group by cik, ticker, metric_key, period_start, period_end
having count(distinct value) > 1
