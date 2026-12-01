# Data notes

Quirks of the source data worth knowing before you build on it. Moved here
from the README (2026-11-11).

## What one run extracts

One full run covers each company × 5 years:

| File (`data/raw/<run_id>/<TICKER>/`) | Rows per company | Key columns |
|---|---|---|
| `sec_filings.csv` | ~20 (5 × 10-K + 15 × 10-Q) | `accession_no`, `form`, `filed_date`, `period_of_report`, `primary_doc_url` |
| `xbrl_facts.csv` | ~550–800 | `concept`, `unit`, `value`, `period_start`, `period_end`, `fiscal_year`, `fiscal_period`, `accession_no`, `frame` |
| `risk_factors.csv` | ~5 (one per 10-K) | `accession_no`, `risk_text`, `content_hash` |
| `risk_passages.csv` | ~100 per 10-K | `accession_no`, `passage_no`, `passage_text`, `embedding` |
| `market_prices.csv` | ~1,255 trading days | `trade_date`, `open`, `high`, `low`, `close`, `adj_close`, `volume` |
| `news.csv` | up to 5 | `url`, `title`, `snippet`, `source`, `published_at` |

Every row also carries `source_url` and `extracted_at`. Extract tasks write
CSVs and pass only file paths between Airflow tasks, because a full run is too
large for XCom.

## Prices

- Prices end at the last *completed* trading day. During market hours Yahoo
  returns today as a partial bar (price so far, partial volume), so the
  extractor skips today until 4:30 pm ET.
- A bar with no price or volume (a halt, a bad tick) is dropped with a warning.

## XBRL facts

- **Each filing repeats earlier periods.** A 10-K restates prior years for
  comparison, and a 10-Q reports both the 3-month and the year-to-date figures
  ending on the same date. The unique key is therefore
  `(cik, taxonomy, concept, unit, period_start, period_end, accession_no)`.
  - `period_start` is empty for balance-sheet items such as Assets, which are
    measured at a point in time.
  - `frame` (e.g. `CY2024Q3I`) is set only on SEC's single canonical value
    for each period.
- **Companies tag the same line item differently.** Apple reports revenue as
  `RevenueFromContractWithCustomerExcludingAssessedTax`, others as `Revenues`.
  The config pulls the common aliases and dbt picks one per company
  (`dbt/seeds/standard_metric_map.csv`).
- **Q4 is derived.** Companies file 10-Ks, not Q4 10-Qs, so Q4 = annual minus
  9-month. Running totals are kept per concept, so both figures always use the
  same tag (Nvidia, Tesla and Pfizer tagged a 9-month total `Revenues` and the
  annual one `RevenueFromContract...` in older years); a dbt test checks it.
  Pfizer's derived Q4 2023 revenue is still $320M off its reported figure.
- **A company can change its SEC number.** ExxonMobil moved to a new
  registrant (CIK 2115436) in 2026; its 10-K history stays under the old CIK
  34088, so its quarters couldn't be labeled and it was replaced by Chevron.
  Check that a new company has filed 10-Ks under its current CIK.
- **Caterpillar** tags profit only as
  `NetIncomeLossAvailableToCommonStockholdersBasic`, mapped as a net income
  fallback.
- **Debt is tagged four ways.** Most companies report `LongTermDebt`, or
  noncurrent + current parts. Chevron reports one total,
  `LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities`.
  Netflix ("Short-term debt") and J&J ("Loans and notes payable") report
  current debt only as `ShortTermBorrowings`, a last-resort tag. Caterpillar
  tags its current maturities only by segment, so its total debt is unknown
  (its `ShortTermBorrowings` facts are excluded: they would understate it).
  `assert_short_term_borrowings_reviewed` fails if any other company starts
  using that tag for total debt, so each one is checked by hand first.
- **No operating income line** at Chevron, J&J and Pfizer: their income
  statements don't have that subtotal, so operating margin is unknown.
- **Some concepts are missing by design.**
  - Target reports no total `Liabilities`; dbt derives it as Assets − Equity.
  - Visa reports equity only as
    `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest`,
    and, with several share classes, no single-class shares outstanding or
    diluted EPS.
  - Peloton tagged only the current portion of long-term debt before FY2024 Q4,
    so total long-term debt is unknown for those older quarters.
- **SEC data can lag a filing.** Visa's 10-Q filed 2026-07-29 had no
  companyfacts entries for our concepts for weeks; validation warns about
  filings like this, and the agents are told when the latest figures may be
  one quarter old.

## Risk factors

- Item 1A is located by its heading and ended by Item 1B, Item 2, or an
  Item 1C (Cybersecurity) heading at the start of a line. Risk factors often
  cite Item 1C mid-sentence ("See Part I, Item 1C, Cybersecurity"), which must
  not end the section.
- Intel's recent 10-Ks put no "Item 1A" before the section body, so Intel has
  no risk text (a documented gap).
