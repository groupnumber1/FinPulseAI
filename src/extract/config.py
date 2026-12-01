"""Shared config for the ingestion DAG."""
import os
from pathlib import Path

# The company universe, from dbt/seeds/company_reference.csv (one row per
# company; see extract/companies.py). Add a company there, not here.
from extract.companies import tickers as _tickers

TICKERS = _tickers()

# Annual + quarterly reports. Amendments (10-K/A, 10-Q/A) are excluded for now.
FILING_FORMS = ["10-K", "10-Q"]
LOOKBACK_YEARS = 5

# Daily price history window (initial backfill; MERGE makes re-runs safe).
PRICE_LOOKBACK_DAYS = 365 * 5

# XBRL concepts needed for the financial ratios. companyfacts returns ~500
# concepts per company; we keep only these. Several revenue / equity / debt
# concepts are aliases - companies tag the same line item differently, and
# dbt staging picks one per company.
XBRL_CONCEPTS = {
    "us-gaap": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "SalesRevenueNet",
        "NetIncomeLoss",
        # Caterpillar reports profit only as "profit attributable to common
        # shareholders": a fallback when NetIncomeLoss isn't tagged.
        "NetIncomeLossAvailableToCommonStockholdersBasic",
        # Average diluted shares per quarter and per year: dbt derives Q4
        # EPS from these (Q4 profit / Q4 shares), which 10-Ks don't report.
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        "OperatingIncomeLoss",
        "Assets",
        "AssetsCurrent",
        "Liabilities",
        "LiabilitiesCurrent",
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "LongTermDebt",
        "LongTermDebtNoncurrent",
        # Most companies report long-term debt quarterly only as noncurrent +
        # current; dbt adds them when the LongTermDebt total isn't reported.
        "LongTermDebtCurrent",
        "DebtCurrent",  # Intel: current debt incl. short-term borrowings
        "LongTermDebtAndCapitalLeaseObligations",  # Target: incl. finance leases
        "LongTermDebtAndCapitalLeaseObligationsCurrent",
        # Chevron: total long-term debt including the current maturities.
        "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
        # Netflix and J&J: their only current-debt line ("Short-term debt",
        # "Loans and notes payable"). A last resort, allowed per company only
        # (dbt/tests/assert_short_term_borrowings_reviewed.sql).
        "ShortTermBorrowings",
        "CashAndCashEquivalentsAtCarryingValue",
        # Target reports cash only including restricted cash.
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "NetCashProvidedByUsedInOperatingActivities",
        # Disney (discontinued operations) tagged only the continuing-ops figure
        # for periods before FY2023.
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        "EarningsPerShareDiluted",
    ],
    "dei": [
        "EntityCommonStockSharesOutstanding",
    ],
}

# Where extracted files are written. Inside Docker this is /opt/airflow/data
# (mounted from ./data); locally it defaults to <repo>/data.
DATA_DIR = Path(os.getenv("FINPULSEAI_DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
RAW_DIR = DATA_DIR / "raw"
