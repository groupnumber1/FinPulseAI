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

-- 10-K Item 1A split into passages and embedded locally
-- (src/extract/risk_passages.py), for retrieval. The embedding is stored as
-- JSON text here and cast to VECTOR(FLOAT, 384) in dbt staging.
create table if not exists RAW.RAW_RISK_PASSAGES (
    accession_no    string,
    passage_no      integer,
    ticker          string,
    filed_date      date,
    passage_text    string,
    embedding       string,        -- JSON array of EMBEDDING_DIM floats
    embedding_model string,        -- e.g. BAAI/bge-small-en-v1.5; queries must use the same model
    source_url      string,
    content_hash    string,        -- SHA256 of passage_text
    extracted_at    timestamp_tz,
    _loaded_at      timestamp_ntz,
    primary key (accession_no, passage_no)
);

-- Recent news per company from Tavily (src/extract/news.py). An article can
-- appear for more than one ticker, so the key is (ticker, url).
create table if not exists RAW.RAW_NEWS (
    ticker          string,
    url             string,
    title           string,
    snippet         string,        -- Tavily's extract of the article, not the whole text
    source          string,        -- the outlet's domain, e.g. reuters.com
    published_at    timestamp_tz,
    relevance_score float,         -- Tavily's score for the search query
    search_query    string,
    source_url      string,
    content_hash    string,        -- SHA256 of title + snippet
    extracted_at    timestamp_tz,
    _loaded_at      timestamp_ntz,
    primary key (ticker, url)
);
