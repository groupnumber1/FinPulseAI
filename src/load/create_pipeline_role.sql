-- Least-privilege role for the pipeline (loader, dbt, golden facts), so the
-- service user FINPULSEAI_SVC no longer needs ACCOUNTADMIN.
-- Run as ACCOUNTADMIN from your own login, after the other files in src/load/.
-- Safe to re-run.
--
-- What it can do: use the warehouse, create schemas in FINPULSEAI, and own
-- (so create, replace, merge into, drop) the RAW and ANALYTICS_* schemas and
-- everything in them. Read-only on APP (dbt summarizes USAGE_LOG); the app's
-- own writes stay with FINPULSEAI_VERDICT_RW. Nothing outside FINPULSEAI.
--
-- After running it, set SNOWFLAKE_ROLE=FINPULSEAI_PIPELINE in every .env that
-- uses FINPULSEAI_SVC (each laptop and the server).
--
-- Undo (as ACCOUNTADMIN): grant role ACCOUNTADMIN to user FINPULSEAI_SVC;
-- and set SNOWFLAKE_ROLE=ACCOUNTADMIN again.

create role if not exists FINPULSEAI_PIPELINE
    comment = 'Pipeline: owns FINPULSEAI.RAW and ANALYTICS_* schemas; reads APP';
grant role FINPULSEAI_PIPELINE to role SYSADMIN;   -- admins can still manage what it owns

grant usage on warehouse FINPULSEAI_WH to role FINPULSEAI_PIPELINE;
grant usage, create schema on database FINPULSEAI to role FINPULSEAI_PIPELINE;

-- Hand over every pipeline schema and its tables and views. COPY CURRENT
-- GRANTS keeps the read-only grants (FINPULSEAI_APP_RO) in place; the future
-- grants in create_app_role.sql keep applying to objects dbt recreates.
execute immediate $$
declare
    c cursor for
        select schema_name from FINPULSEAI.INFORMATION_SCHEMA.SCHEMATA
        where schema_name = 'RAW' or schema_name like 'ANALYTICS%';
    s varchar;
begin
    for r in c do
        s := 'FINPULSEAI."' || r.schema_name || '"';
        execute immediate 'grant ownership on schema ' || s || ' to role FINPULSEAI_PIPELINE copy current grants';
        execute immediate 'grant ownership on all tables in schema ' || s || ' to role FINPULSEAI_PIPELINE copy current grants';
        execute immediate 'grant ownership on all views in schema ' || s || ' to role FINPULSEAI_PIPELINE copy current grants';
    end for;
    return 'ownership transferred';
end;
$$;

-- dbt's source for fct_usage_daily (and the saved cards, read only).
grant usage on schema FINPULSEAI.APP to role FINPULSEAI_PIPELINE;
grant select on table FINPULSEAI.APP.USAGE_LOG to role FINPULSEAI_PIPELINE;
grant select on table FINPULSEAI.APP.AGENT_VERDICTS to role FINPULSEAI_PIPELINE;

-- Switch the service user over, then take ACCOUNTADMIN away from it.
grant role FINPULSEAI_PIPELINE to user FINPULSEAI_SVC;
alter user FINPULSEAI_SVC set default_role = FINPULSEAI_PIPELINE;
revoke role ACCOUNTADMIN from user FINPULSEAI_SVC;

-- Check: the owner column should read FINPULSEAI_PIPELINE for RAW and ANALYTICS_*.
select schema_name, schema_owner from FINPULSEAI.INFORMATION_SCHEMA.SCHEMATA order by 1;
