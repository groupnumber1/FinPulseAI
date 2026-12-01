-- How FinPulseAI is used, per day and per surface (chat app or API):
-- questions, people, cost, speed, and how often the number check passed.
select
    to_date(created_at)                                   as usage_date,
    source,
    count(*)                                              as questions,
    count(distinct username)                              as users,
    sum(cost_usd)                                         as cost_usd,
    round(avg(latency_s), 2)                              as avg_latency_s,
    round(avg(iff(check_passed, 1, 0)), 4)                as check_pass_rate,
    sum(iff(rewritten, 1, 0))                             as answers_rewritten,
    sum(iff(verdict_tickers is not null, 1, 0))           as answers_with_card,
    sum(iff(error is not null, 1, 0))                     as errors
from {{ source('app', 'usage_log') }}
group by 1, 2
