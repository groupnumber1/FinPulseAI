"""Snowflake loading via MERGE (idempotent upserts, never plain INSERT).

Connects using env vars only - no credentials in code. Auth is key-pair
(SNOWFLAKE_PRIVATE_KEY_PATH [+ optional SNOWFLAKE_PRIVATE_KEY_PASSPHRASE]),
not a password - some Snowflake trial accounts (e.g. created via Google
sign-up) only accept SSO login in the browser and silently reject password
auth even after ALTER USER ... SET PASSWORD reports success. Key-pair auth
isn't affected by that, and is the standard approach for a service/script
connection anyway. See README.md for how to generate the key pair and
register the public key on the user.

merge_rows() stages a batch of rows into a session-scoped temporary table,
then MERGEs them into the target RAW table on its natural key:
    RAW_SEC_FILINGS    -> accession_no
    RAW_XBRL_FACTS     -> (cik, taxonomy, concept, unit, period_start, period_end, accession_no)
    RAW_RISK_FACTORS   -> accession_no
    RAW_RISK_PASSAGES  -> (accession_no, passage_no)
    RAW_MARKET_PRICES  -> (ticker, trade_date)
(see src/load/create_raw_tables.sql). The join uses EQUAL_NULL (NULL-safe
equality) because period_start is NULL for balance-sheet XBRL facts.
"""
import logging
import os

import pandas as pd
import snowflake.connector
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import serialization
from snowflake.connector.pandas_tools import write_pandas

logger = logging.getLogger(__name__)

NATURAL_KEYS = {
    "RAW_SEC_FILINGS": ["ACCESSION_NO"],
    "RAW_XBRL_FACTS": ["CIK", "TAXONOMY", "CONCEPT", "UNIT", "PERIOD_START", "PERIOD_END", "ACCESSION_NO"],
    "RAW_RISK_FACTORS": ["ACCESSION_NO"],
    "RAW_RISK_PASSAGES": ["ACCESSION_NO", "PASSAGE_NO"],
    "RAW_MARKET_PRICES": ["TICKER", "TRADE_DATE"],
    "RAW_NEWS": ["TICKER", "URL"],
}

REQUIRED_ENV_VARS = [
    "SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "SNOWFLAKE_PRIVATE_KEY_PATH",
    "SNOWFLAKE_ROLE", "SNOWFLAKE_WAREHOUSE", "SNOWFLAKE_DATABASE",
]


def _load_private_key(path: str, passphrase: str | None) -> bytes:
    with open(path, "rb") as f:
        key = serialization.load_pem_private_key(
            f.read(),
            password=passphrase.encode() if passphrase else None,
            backend=default_backend(),
        )
    # snowflake-connector-python wants the key as DER-encoded PKCS8 bytes.
    return key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )


def get_connection(role: str | None = None):
    """Open a Snowflake connection from env vars, using key-pair auth.

    `role` overrides SNOWFLAKE_ROLE, e.g. a read-only role for the app tools.
    """
    missing = [v for v in REQUIRED_ENV_VARS if not os.getenv(v)]
    if missing:
        raise RuntimeError(f"Missing required Snowflake env var(s): {missing}")

    private_key = _load_private_key(
        os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"],
        os.getenv("SNOWFLAKE_PRIVATE_KEY_PASSPHRASE"),
    )
    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        private_key=private_key,
        role=role or os.environ["SNOWFLAKE_ROLE"],
        warehouse=os.environ["SNOWFLAKE_WAREHOUSE"],
        database=os.environ["SNOWFLAKE_DATABASE"],
        schema=os.getenv("SNOWFLAKE_RAW_SCHEMA", "RAW"),
    )


def merge_rows(conn, table: str, rows: list[dict], key_columns: list[str] | None = None) -> int:
    """MERGE rows into RAW.<table> on its natural key. Returns the number of
    rows affected (inserted + updated). No-op if rows is empty."""
    if not rows:
        return 0

    table = table.upper()
    key_columns = [c.upper() for c in (key_columns or NATURAL_KEYS[table])]

    df = pd.DataFrame(rows)
    df.columns = [c.upper() for c in df.columns]

    missing_keys = set(key_columns) - set(df.columns)
    if missing_keys:
        raise ValueError(f"{table}: rows are missing key column(s) {missing_keys}")

    stage_table = f"STAGE_{table}_{os.getpid()}"
    cursor = conn.cursor()
    try:
        success, _, nrows, _ = write_pandas(
            conn, df, stage_table,
            auto_create_table=True, overwrite=True, table_type="temporary",
        )
        if not success:
            raise RuntimeError(f"write_pandas failed staging {nrows} row(s) into {stage_table}")

        data_columns = [c for c in df.columns if c not in key_columns]
        on_clause = " AND ".join(f"EQUAL_NULL(t.{c}, s.{c})" for c in key_columns)
        set_clause = ", ".join(f"t.{c} = s.{c}" for c in data_columns) + ", t._LOADED_AT = CURRENT_TIMESTAMP()"
        insert_columns = key_columns + data_columns + ["_LOADED_AT"]
        insert_values = [f"s.{c}" for c in key_columns + data_columns] + ["CURRENT_TIMESTAMP()"]

        cursor.execute(f"""
            MERGE INTO {table} AS t
            USING {stage_table} AS s
            ON {on_clause}
            WHEN MATCHED THEN UPDATE SET {set_clause}
            WHEN NOT MATCHED THEN INSERT ({", ".join(insert_columns)})
                VALUES ({", ".join(insert_values)})
        """)
        inserted, updated = cursor.fetchone()
        logger.info("%s: merged %d row(s) (%d inserted, %d updated)", table, inserted + updated, inserted, updated)
        return inserted + updated
    finally:
        cursor.execute(f"DROP TABLE IF EXISTS {stage_table}")
        cursor.close()


def delete_where_in(conn, table: str, column: str, values: list) -> int:
    """DELETE rows of RAW.<table> whose <column> is in `values` (bound as
    parameters). For tables where a re-load must replace a group of rows, not
    upsert them: re-splitting a 10-K's text can change how many passages it
    has, and a MERGE alone would leave the old extra passages behind.

    Not atomic with the MERGE that follows: write_pandas runs DDL, which
    commits in Snowflake. If the MERGE then fails, the group is missing until
    the next run, which is visible and self-healing, not silently wrong."""
    if not values:
        return 0
    table, column = table.upper(), column.upper()
    if table not in NATURAL_KEYS or column not in NATURAL_KEYS[table]:
        raise ValueError(f"{table}.{column} is not a known natural-key column")
    cursor = conn.cursor()
    try:
        placeholders = ", ".join(["%s"] * len(values))
        cursor.execute(f"DELETE FROM {table} WHERE {column} IN ({placeholders})", list(values))
        deleted = cursor.rowcount or 0
        logger.info("%s: deleted %d row(s) for %d %s value(s) before reload", table, deleted, len(values), column)
        return deleted
    finally:
        cursor.close()
