"""Write extracted rows to local CSV files under data/raw/.

Layout (one folder per DAG run, one per ticker):

    data/raw/<run_id>/<TICKER>/sec_filings.csv
    data/raw/<run_id>/<TICKER>/xbrl_facts.csv
    data/raw/<run_id>/<TICKER>/market_prices.csv

Tasks pass only these paths through XCom, never the rows themselves.
"""
import re
from pathlib import Path

import pandas as pd

from extract.config import RAW_DIR


def run_dir(run_id: str) -> Path:
    """Filesystem-safe folder for one DAG run (run ids contain ':' and '+')."""
    return RAW_DIR / re.sub(r"[^A-Za-z0-9_.-]", "_", run_id)


def write_rows(rows: list[dict], folder: Path, ticker: str, dataset: str) -> str:
    path = folder / ticker.upper() / f"{dataset}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)
    return str(path)
