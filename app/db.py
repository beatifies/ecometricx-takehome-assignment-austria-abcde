"""PostgreSQL connection and schema initialization helpers."""

import datetime as dt
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg

from app.config import DATABASE_URL

SCHEMA_FILE = Path(__file__).with_name("schema.sql")
LOCAL_TZ = ZoneInfo("America/Los_Angeles")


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


def customer_ids_to_fetch(
    local_date: dt.date, fetch_all: bool = False
) -> list[int]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT c.id
            FROM customers AS c
            LEFT JOIN fetch_status AS f
              ON f.customer_id = c.id AND f.local_date = %s
            WHERE %s OR f.customer_id IS NULL OR f.status = 'failed'
            ORDER BY c.id
            """,
            (local_date, fetch_all),
        ).fetchall()
    return [row[0] for row in rows]


def missing_readings_total(local_date: dt.date) -> int:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT COALESCE(SUM(missing_readings), 0)
            FROM fetch_status
            WHERE local_date = %s AND missing_readings IS NOT NULL
            """,
            (local_date,),
        ).fetchone()
    return row[0]


def run_status(
    local_date: dt.date,
) -> list[tuple[int, str, str | None, int, int | None, int]]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT f.customer_id, f.status, f.last_error, f.attempts,
                   f.missing_readings,
                   COALESCE(SUM(f.missing_readings) OVER (), 0)
                       AS total_missing_readings
            FROM fetch_status AS f
            WHERE f.local_date = %s
            ORDER BY f.customer_id
            """,
            (local_date,),
        ).fetchall()
    return rows


def customer_readings_for_date(
    customer_id: int,
    local_date: dt.date,
) -> list[tuple[dt.datetime, Decimal]] | None:
    start = dt.datetime.combine(local_date, dt.time.min, tzinfo=LOCAL_TZ)
    end = dt.datetime.combine(
        local_date + dt.timedelta(days=1), dt.time.min, tzinfo=LOCAL_TZ
    )
    with connect() as conn:
        customer = conn.execute(
            """
            SELECT c.meter_id
            FROM customers AS c
            JOIN fetch_status AS f ON f.customer_id = c.id
            WHERE c.id = %s AND f.local_date = %s
              AND f.last_success_at IS NOT NULL
            """,
            (customer_id, local_date),
        ).fetchone()
        if customer is None:
            return None

        readings = conn.execute(
            """
            SELECT interval_start, kwh
            FROM readings
            WHERE meter_id = %s
              AND interval_start >= %s
              AND interval_start < %s
            ORDER BY interval_start
            """,
            (
                customer[0],
                start.astimezone(dt.timezone.utc),
                end.astimezone(dt.timezone.utc),
            ),
        ).fetchall()
    return readings


def ping() -> bool:
    try:
        with connect() as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False
