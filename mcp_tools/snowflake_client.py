"""Read-only Snowflake access to the marts schema.

TODO:
- Connect using env vars (same as airflow loader) - consider a read-only role.
- Always use bound parameters (%s / %(name)s) - never f-string ticker values into SQL.
- Return rows as list[dict].
"""

MART_TABLE = "FCT_COMPANY_HEALTH"  # TODO: fully qualify with database + marts schema


def query(sql: str, params: dict | tuple | None = None) -> list[dict]:
    raise NotImplementedError
