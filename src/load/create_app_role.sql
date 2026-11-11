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
--
-- Gotcha: granting this role to FINPULSEAI_SVC (which also has ACCOUNTADMIN)
-- is not enough by itself. Snowflake turns on the user's other roles as
-- secondary roles, and those count for SELECT/INSERT, so a session would still
-- be able to read RAW and write. src/tools/warehouse.py runs
-- `use secondary roles none` after connecting with this role. Verified: reads
-- of the marts work; INSERT, CREATE and DROP are rejected, and so are reads
-- of RAW and staging.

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
