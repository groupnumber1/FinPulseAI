"""FilingPulse AI - Streamlit frontend.

Layout:
  1. Search box (ticker)
  2. Verdict display: bull case | bear case | verdict + confidence
  3. Chat-style follow-up question box

TODO:
- Add metrics table / charts from GET /companies/{ticker}/metrics.
- Show Verifier notes when verified == False.
- Handle backend errors / timeouts gracefully.
"""
import os

import requests
import streamlit as st

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
TICKERS = ["AAPL", "MSFT", "COST", "V", "BA", "DIS", "PTON", "CCL", "CVNA", "INTC", "W", "TGT"]

st.set_page_config(page_title="FilingPulse AI", layout="wide")
st.title("FilingPulse AI")

# --- 1. Search ---
ticker = st.selectbox("Search a company", TICKERS, index=None, placeholder="Type a ticker...")

if ticker and st.button("Analyze"):
    with st.spinner(f"Running analysis for {ticker}..."):
        # TODO: error handling
        resp = requests.post(f"{BACKEND_URL}/analyze", json={"ticker": ticker}, timeout=300)
        st.session_state["analysis"] = resp.json()
        st.session_state["chat"] = []

# --- 2. Verdict display ---
analysis = st.session_state.get("analysis")
if analysis:
    bull_col, bear_col, verdict_col = st.columns(3)
    with bull_col:
        st.subheader("Bull case")
        st.write(analysis.get("bull_case", "TODO"))
    with bear_col:
        st.subheader("Bear case")
        st.write(analysis.get("bear_case", "TODO"))
    with verdict_col:
        st.subheader("Verdict")
        st.metric("Verdict", analysis.get("verdict", "-"))
        st.progress(float(analysis.get("confidence", 0)), text="Confidence")
        # TODO: show verified badge + verification_notes

    # --- 3. Follow-up chat ---
    for msg in st.session_state.get("chat", []):
        with st.chat_message(msg["role"]):
            st.write(msg["content"])

    if question := st.chat_input("Ask a follow-up question..."):
        st.session_state["chat"].append({"role": "user", "content": question})
        # TODO: call backend with the question (see backend/app/routers/analysis.py TODO)
        st.session_state["chat"].append({"role": "assistant", "content": "TODO: wire up follow-up answers"})
        st.rerun()
