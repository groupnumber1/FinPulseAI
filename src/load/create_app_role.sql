-- Read-only role for the app / agent tools (src/tools/warehouse.py).
-- SELECT on the marts schemas only: no RAW, no staging/intermediate, no writes.
-- Run as ACCOUNTADMIN. Safe to re-run.
--
-- FUTURE grants matter: dbt recreates tables and views on every build, and a
-- recreated object loses grants made on the old one. Future grants apply to
-- each new object automatically.
--
-- A new developer's personal schema (ANALYTICS_<NAME>_MARTS) needs its own
-- block below, added after their first `dbt build` creates it.

create role if not exists FINPULSEAI_APP_RO
    comment = 'Read-only: SELECT on FINPULSEAI marts schemas, for the agent tools';

grant usage on warehouse FINPULSEAI_WH to role FINPULSEAI_APP_RO;
grant usage on database FINPULSEAI to role FINPULSEAI_APP_RO;

-- shared (prod) marts
grant usage on schema FINPULSEAI.ANALYTICS_MARTS to role FINPULSEAI_APP_RO;
grant select on all tables in schema FINPULSEAI.ANALYTICS_MARTS to role FINPULSEAI_APP_RO;
grant select on all views in schema FINPULSEAI.ANALYTICS_MARTS to role FINPULSEAI_APP_RO;
grant select on future tables in schema FINPULSEAI.ANALYTICS_MARTS to role FINPULSEAI_APP_RO;
grant select on future views in schema FINPULSEAI.ANALYTICS_MARTS to role FINPULSEAI_APP_RO;

-- personal dev marts
grant usage on schema FINPULSEAI.ANALYTICS_MSHAREENA_MARTS to role FINPULSEAI_APP_RO;
grant select on all tables in schema FINPULSEAI.ANALYTICS_MSHAREENA_MARTS to role FINPULSEAI_APP_RO;
grant select on all views in schema FINPULSEAI.ANALYTICS_MSHAREENA_MARTS to role FINPULSEAI_APP_RO;
grant select on future tables in schema FINPULSEAI.ANALYTICS_MSHAREENA_MARTS to role FINPULSEAI_APP_RO;
grant select on future views in schema FINPULSEAI.ANALYTICS_MSHAREENA_MARTS to role FINPULSEAI_APP_RO;

grant usage on schema FINPULSEAI.ANALYTICS_NSARVEPALLI_MARTS to role FINPULSEAI_APP_RO;
grant select on all tables in schema FINPULSEAI.ANALYTICS_NSARVEPALLI_MARTS to role FINPULSEAI_APP_RO;
grant select on all views in schema FINPULSEAI.ANALYTICS_NSARVEPALLI_MARTS to role FINPULSEAI_APP_RO;
grant select on future tables in schema FINPULSEAI.ANALYTICS_NSARVEPALLI_MARTS to role FINPULSEAI_APP_RO;
grant select on future views in schema FINPULSEAI.ANALYTICS_NSARVEPALLI_MARTS to role FINPULSEAI_APP_RO;

-- The pipeline's service user can switch to this role; the tools select it
-- with SNOWFLAKE_APP_ROLE=FINPULSEAI_APP_RO in .env.
grant role FINPULSEAI_APP_RO to user FINPULSEAI_SVC;
