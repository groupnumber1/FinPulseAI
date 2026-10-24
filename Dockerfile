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
