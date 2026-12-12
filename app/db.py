"""PostgreSQL connection and schema initialization helpers."""

from pathlib import Path

import psycopg

from app.config import DATABASE_URL

SCHEMA_FILE = Path(__file__).with_name("schema.sql")


def connect() -> psycopg.Connection:
    return psycopg.connect(DATABASE_URL)


def init_schema() -> None:
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8").strip()
    if not schema_sql:
        return
    with connect() as conn:
        conn.execute(schema_sql, prepare=False)


def upsert_customers(customers: list[tuple[int, str, str]]) -> None:
    with connect() as conn:
        with conn.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO customers (id, meter_id, city)
                VALUES (%s, %s, %s)
                ON CONFLICT (id) DO UPDATE
                SET meter_id = EXCLUDED.meter_id, city = EXCLUDED.city
                """,
                customers,
            )


def ping() -> bool:
    try:
        with connect() as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False
