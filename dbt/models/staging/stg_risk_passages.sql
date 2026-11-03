-- Staging model for embedded 10-K risk-factor passages.
-- Grain: one row per passage of one 10-K (accession_no, passage_no).
-- Job: type the embedding. RAW stores it as JSON text because write_pandas
-- can't load VECTOR columns; the cast fails loudly if a vector doesn't have
-- 384 dimensions (src/extract/risk_passages.EMBEDDING_DIM).

with source as (

    select * from {{ source('raw', 'raw_risk_passages') }}

),

renamed as (

    select
        accession_no,
        passage_no,
        ticker,
        filed_date,
        passage_text,
        length(passage_text) as passage_chars,
        parse_json(embedding)::array::vector(float, 384) as embedding,
        embedding_model,

        -- provenance
        content_hash,
        source_url,
        extracted_at,
        _loaded_at as loaded_at

    from source

)

select * from renamed
