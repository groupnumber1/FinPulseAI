-- Raw landing tables for FinPulseAI. Run once in Snowflake (or automate in the DAG).
-- TODO: finalize column types; add any columns the extractors end up producing.

create schema if not exists RAW;

create table if not exists RAW.RAW_SEC_FILINGS (
    accession_no   string primary key,
    cik            string,
    ticker         string,
    company_name   string,
    form           string,
    filed_date     date,
    period_of_report date,
    primary_doc_url string,
    source_url     string,
    extracted_at   timestamp_tz,
    _loaded_at     timestamp_ntz
);

create table if not exists RAW.RAW_XBRL_FACTS (
    cik            string,
    ticker         string,
    taxonomy       string,
    concept        string,
    unit           string,
    value          number(38, 4),
    period_start   date,
    period_end     date,
    fiscal_year    integer,
    fiscal_period  string,
    form           string,
    accession_no   string,
    filed_date     date,
    frame          string,          -- e.g. CY2024Q3I; null on non-canonical (comparative) values
    source_url     string,
    extracted_at   timestamp_tz,
    _loaded_at     timestamp_ntz
);

create table if not exists RAW.RAW_RISK_FACTORS (
    accession_no   string primary key,
    ticker         string,
    filed_date     date,
    risk_text      string,
    source_url     string,          -- provenance.with_provenance()
    content_hash   string,          -- SHA256 of risk_text; skip reload if unchanged
    extracted_at   timestamp_tz,
    _loaded_at     timestamp_ntz
);

create table if not exists RAW.RAW_MARKET_PRICES (
    ticker         string,
    trade_date     date,
    open           float,
    high           float,
    low            float,
    close          float,
    adj_close      float,
    volume         number,
    source_url     string,
    extracted_at   timestamp_tz,
    _loaded_at     timestamp_ntz
);
