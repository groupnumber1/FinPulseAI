-- One row per question asked in the chat app or the API (src/agents/usage.py).
-- Run once as ACCOUNTADMIN, after create_verdict_store.sql (it reuses that
-- role). The app can only add rows; dbt summarizes them in fct_usage_daily.

create table if not exists FINPULSEAI.APP.USAGE_LOG (
    event_id         varchar       not null primary key,  -- random id
    created_at       timestamp_tz  not null,
    source           varchar       not null,   -- 'app' or 'api'
    username         varchar       not null,   -- app account ('guest' with the shared code)
    question         varchar       not null,   -- as asked, at most 500 characters
    tools            varchar,                  -- tools the agent called, comma-separated
    verdict_tickers  varchar,                  -- companies whose card came back, comma-separated
    llm_calls        number(5)     not null,
    cost_usd         number(10, 6) not null,
    latency_s        number(8, 2)  not null,
    check_passed     boolean       not null,   -- every number and link matched a tool result
    rewritten        boolean       not null,   -- the answer was rewritten once after the check
    error            varchar                   -- the error type, when the answer failed
)
comment = 'Questions asked in the FinPulseAI chat app and API: cost, latency, tools, number check';

grant insert on table FINPULSEAI.APP.USAGE_LOG to role FINPULSEAI_VERDICT_RW;
