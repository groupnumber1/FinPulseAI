-- A derived quarter (e.g. Q4 = annual - 9-month) must subtract two figures of
-- the same XBRL concept. Concepts are chosen per period, so a company that
-- tags its 9-month revenue with one alias and its annual revenue with another
-- would get a Q4 mixing two definitions. None do as of 2026-11-11 (0 of 841
-- derived quarters); this guards companies added later.

select ticker, metric_key, period_end, derived_from_concept, concept
from {{ ref('int_quarterly_metrics') }}
where is_derived
    and derived_from_concept is distinct from concept
