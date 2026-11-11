-- Company news fact. Grain: one row per story per company.
-- Queried by the get_recent_news tool (src/tools/warehouse.py). News is
-- context for the agents: numbers in a verdict are checked against the
-- filings, never against a headline.

with news as (

    select * from {{ ref('stg_news') }}

),

companies as (

    select company_key, ticker from {{ ref('dim_company') }}

)

select
    companies.company_key,
    cast(to_char(news.published_date, 'YYYYMMDD') as integer) as published_date_key,

    news.ticker,
    news.published_at,
    news.published_date,
    news.news_source,
    news.title,
    news.snippet,
    news.url,
    news.relevance_score

from news
inner join companies
    on news.ticker = companies.ticker
