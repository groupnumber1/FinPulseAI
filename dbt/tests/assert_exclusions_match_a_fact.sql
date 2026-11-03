-- Every exclusion must match a real fact. If a typo (or a re-ingested filing)
-- means an exclusion matches nothing, the bad value would silently come back.
select e.*
from {{ ref('xbrl_fact_exclusions') }} as e
left join {{ ref('stg_xbrl_facts') }} as f
    on f.accession_no = e.accession_no
    and f.taxonomy = e.taxonomy
    and f.concept = e.concept
    and f.unit = e.unit
    and equal_null(f.period_start, e.period_start)
    and f.period_end = e.period_end
where f.accession_no is null
