-- TODO: keep only the concepts we need for ratios (e.g. us-gaap:Revenues,
-- NetIncomeLoss, Assets, Liabilities, AssetsCurrent, LiabilitiesCurrent,
-- StockholdersEquity, LongTermDebt, OperatingIncomeLoss, CashAndCashEquivalents...).
-- Handle concept aliases (e.g. Revenues vs RevenueFromContractWithCustomer...)
-- and dedupe restated values (keep the latest filing for each period).
select
    cik,
    upper(ticker)  as ticker,
    taxonomy,
    concept,
    unit,
    value,
    period_start,
    period_end,
    fiscal_year,
    fiscal_period,
    form,
    accession_no,
    _loaded_at
from {{ source('raw', 'raw_xbrl_facts') }}
