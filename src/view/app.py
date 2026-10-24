"""FinPulseAI - Streamlit viewer.

Run from the repo root:  streamlit run src/view/app.py

TODO:
- Show what the pipeline loaded into Snowflake RAW (row counts per ticker,
  latest filing date, latest price date) using the SNOWFLAKE_* vars in .env.
- Later phases: verdict display (bull / bear / confidence) and follow-up chat.
"""
import sys
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

# Make src/ importable when run with `streamlit run src/view/app.py`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from extract.config import TICKERS  # noqa: E402

load_dotenv()

st.set_page_config(page_title="FinPulseAI", layout="wide")
st.title("FinPulseAI")
st.caption(f"Company universe: {len(TICKERS)} tickers")

ticker = st.selectbox("Search a company", TICKERS, index=None, placeholder="Type a ticker...")

if ticker:
    st.subheader(ticker)
    st.info("Filing, XBRL, and price data will appear here once the pipeline is loading Snowflake.")
