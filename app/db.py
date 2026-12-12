"""Database connection helper. The schema is yours to design."""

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


def ping() -> bool:
    try:
        with connect() as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False
