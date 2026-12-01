# Airflow 3.1 with Python 3.11.
# TODO: confirm the Airflow version the team wants to standardize on.
FROM apache/airflow:3.1.0-python3.11

# Ingestion dependencies (keep in sync with pyproject.toml).
# apache-airflow is pinned to the base image version so pip doesn't replace it,
# and Airflow's official constraints file keeps shared libraries (snowflake
# connector, cryptography, ...) at versions compatible with the bundled providers.
ARG AIRFLOW_CONSTRAINTS=https://raw.githubusercontent.com/apache/airflow/constraints-3.1.0/constraints-3.11.txt
RUN pip install --no-cache-dir --constraint "${AIRFLOW_CONSTRAINTS}" \
    apache-airflow==3.1.0 \
    requests \
    beautifulsoup4 \
    pandas \
    yfinance \
    "snowflake-connector-python[pandas]" \
    python-dotenv

# dbt-snowflake needs a newer certifi than Airflow's constraints file pins
# (dbt-snowflake>=1.12 requires certifi>=2026.10.19; the constraint above
# pins certifi==2025.8.3), so it's installed unconstrained, in its own
# layer - same as how it resolves locally via pyproject.toml, which doesn't
# go through Airflow's constraints at all.
#
# fastembed (the local embedding model for risk-factor retrieval,
# src/extract/risk_passages.py) goes in the same layer: installed against the
# constraints file it pulls protobuf back to 4.x and certifi to 2025.8.3,
# which breaks dbt (protobuf>=6) and the Snowflake connector. One resolver
# pass for both keeps them compatible.
RUN pip install --no-cache-dir "dbt-snowflake>=1.12.4" fastembed

# The verdict pipeline, for the refresh_verdicts task (remakes a card when a
# company files something new). Same versions as uv.lock; its own layer so the
# ingestion layers above stay cached. langsmith only traces when
# LANGSMITH_TRACING=true.
RUN pip install --no-cache-dir anthropic==2.8.0 langgraph==1.2.20 langsmith==0.14.17
