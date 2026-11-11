-- Staging model for company news from Tavily.
-- Grain: one row per story per ticker (ticker, url).
-- Job: type the timestamps and add the publish date for date joins.

with source as (

    select * from {{ source('raw', 'raw_news') }}

),

renamed as (

    select
        ticker,
        url,
        title,
        snippet,
        source as news_source,
        published_at,
        to_date(convert_timezone('UTC', published_at)) as published_date,
        relevance_score,
        search_query,

        -- provenance
        content_hash,
        extracted_at,
        _loaded_at as loaded_at

    from source

)

select * from renamed
