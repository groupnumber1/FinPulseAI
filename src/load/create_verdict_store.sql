-- Saved verdicts (src/agents/verdict_store.py): one row per verdict run, so a
-- repeat request returns the saved card instead of paying for the LLM again.
-- Run as ACCOUNTADMIN, after create_app_role.sql. Safe to re-run.
--
-- A separate role keeps the agent tools read-only: FINPULSEAI_APP_RO still
-- can't write anything, and this role can only read and add rows to this one
-- table (no UPDATE, DELETE, or access to the marts or RAW). The store runs
-- `use secondary roles none`, for the same reason as the tools (see
-- create_app_role.sql).
--
-- One table for dev and prod: each row records the marts schema its evidence
-- came from, and a lookup only matches its own.

create schema if not exists FINPULSEAI.APP
    comment = 'Application state written by the app (not built by dbt)';

create table if not exists FINPULSEAI.APP.AGENT_VERDICTS (
    run_id          varchar       not null primary key,  -- <TICKER>_<UTC time>
    ticker          varchar       not null,
    accession_no    varchar       not null,  -- latest filing with data when the verdict was made
    marts_schema    varchar       not null,  -- e.g. ANALYTICS_MARTS (prod) or a personal dev schema
    model           varchar       not null,
    prompt_hash     varchar       not null,  -- hash of every prompt file's version
    created_at      timestamp_tz  not null,
    rating          varchar       not null,
    confidence      varchar       not null,
    cost_usd        number(10, 6) not null,
    run             variant       not null   -- the full run record (agents/runlog.py), verdict included
)
comment = 'Verified verdict cards, reused while the filing, prompts, model and marts are unchanged';

create role if not exists FINPULSEAI_VERDICT_RW
    comment = 'Read and add rows to FINPULSEAI.APP.AGENT_VERDICTS only';

grant usage on warehouse FINPULSEAI_WH to role FINPULSEAI_VERDICT_RW;
grant usage on database FINPULSEAI to role FINPULSEAI_VERDICT_RW;
grant usage on schema FINPULSEAI.APP to role FINPULSEAI_VERDICT_RW;
grant select, insert on table FINPULSEAI.APP.AGENT_VERDICTS to role FINPULSEAI_VERDICT_RW;

-- The service user can switch to this role; the store selects it with
-- SNOWFLAKE_VERDICT_ROLE=FINPULSEAI_VERDICT_RW in .env.
grant role FINPULSEAI_VERDICT_RW to user FINPULSEAI_SVC;
