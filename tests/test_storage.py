import datetime as dt
from decimal import Decimal

from app import db
from ingest.client import Read
from ingest.storage import expected_readings, store_failure, store_success


def test_expected_readings_accounts_for_california_dst():
    assert expected_readings(dt.date(2026, 10, 28)) == 96
    assert expected_readings(dt.date(2026, 11, 1)) == 100


def test_storage_deduplicates_and_only_replaces_with_higher_revision(
    isolated_schema,
):
    day = dt.date(2026, 11, 1)
    interval = dt.datetime(2026, 11, 1, 8, tzinfo=dt.timezone.utc)
    with isolated_schema() as conn:
        conn.execute(
            """
            INSERT INTO customers (id, meter_id, city)
            VALUES (1, 'MTR-100037', 'San Jose')
            """
        )

    original = Read(interval, Decimal("0.400"), 1)
    first = store_success(1, "MTR-100037", day, 1, [original, original])
    assert first == (1, 99)

    corrected = Read(interval, Decimal("0.800"), 2)
    lower_revision = Read(interval, Decimal("0.300"), 1)
    second = store_success(
        1,
        "MTR-100037",
        day,
        2,
        [lower_revision, corrected, corrected],
    )
    assert second == (1, 99)

    # A later lower revision must not replace the corrected value.
    store_success(1, "MTR-100037", day, 1, [lower_revision])
    with isolated_schema() as conn:
        stored = conn.execute(
            """
            SELECT kwh, revision FROM readings
            WHERE meter_id = 'MTR-100037' AND interval_start = %s
            """,
            (interval,),
        ).fetchone()
        status = conn.execute(
            """
            SELECT status, attempts, readings_count, missing_readings
            FROM fetch_status
            WHERE customer_id = 1 AND local_date = %s
            """,
            (day,),
        ).fetchone()

    assert stored == (Decimal("0.800"), 2)
    assert status == ("succeeded", 1, 1, 99)
    assert db.missing_readings_total(day) == 99


def test_customer_fetch_selection_skips_success_and_includes_failed_or_unseen(
    isolated_schema,
):
    day = dt.date(2026, 11, 1)
    with isolated_schema() as conn:
        with conn.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO customers (id, meter_id, city)
                VALUES (%s, %s, %s)
                """,
                [
                    (1, "MTR-100037", "San Jose"),
                    (2, "MTR-100074", "Sunnyvale"),
                    (3, "MTR-100111", "Palo Alto"),
                    (4, "MTR-100148", "Gilroy"),
                ],
            )
            cursor.executemany(
                """
                INSERT INTO fetch_status
                    (customer_id, local_date, status, attempts, last_error, last_attempt_at)
                VALUES (%s, %s, %s, 1, %s, now())
                """,
                [
                    (1, day, "succeeded", None),
                    (2, day, "failed", "temporary failure"),
                    (4, day, "succeeded", None),
                ],
            )

    assert db.customer_ids_to_fetch(day) == [2, 3]
    assert db.customer_ids_to_fetch(day, fetch_all=True) == [1, 2, 3, 4]


def test_store_failure_records_attempt_and_is_selected_for_retry(isolated_schema):
    day = dt.date(2026, 11, 1)
    with isolated_schema() as conn:
        conn.execute(
            """
            INSERT INTO customers (id, meter_id, city)
            VALUES (1, 'MTR-100037', 'San Jose')
            """
        )

    store_failure(1, day, 5, "HTTP 503 after 5 attempts")

    with isolated_schema() as conn:
        status = conn.execute(
            """
            SELECT status, attempts, last_error, last_success_at,
                   readings_count, missing_readings
            FROM fetch_status
            WHERE customer_id = 1 AND local_date = %s
            """,
            (day,),
        ).fetchone()

    assert status == ("failed", 5, "HTTP 503 after 5 attempts", None, None, None)
    assert db.customer_ids_to_fetch(day) == [1]


def test_failure_after_success_preserves_success_data_and_is_retried(
    isolated_schema,
):
    day = dt.date(2026, 11, 1)
    interval = dt.datetime(2026, 11, 1, 8, tzinfo=dt.timezone.utc)
    reading = Read(interval, Decimal("0.400"), 1)
    with isolated_schema() as conn:
        conn.execute(
            """
            INSERT INTO customers (id, meter_id, city)
            VALUES (1, 'MTR-100037', 'San Jose')
            """
        )

    store_success(1, "MTR-100037", day, 2, [reading])
    with isolated_schema() as conn:
        previous_status = conn.execute(
            """
            SELECT last_success_at, readings_count, missing_readings
            FROM fetch_status
            WHERE customer_id = 1 AND local_date = %s
            """,
            (day,),
        ).fetchone()

    store_failure(1, day, 5, "HTTP 503 after 5 attempts")

    with isolated_schema() as conn:
        status = conn.execute(
            """
            SELECT status, attempts, last_error, last_success_at,
                   readings_count, missing_readings
            FROM fetch_status
            WHERE customer_id = 1 AND local_date = %s
            """,
            (day,),
        ).fetchone()
        stored_reading = conn.execute(
            """
            SELECT kwh, revision FROM readings
            WHERE meter_id = 'MTR-100037' AND interval_start = %s
            """,
            (interval,),
        ).fetchone()

    assert status == (
        "failed",
        5,
        "HTTP 503 after 5 attempts",
        previous_status[0],
        previous_status[1],
        previous_status[2],
    )
    assert stored_reading == (Decimal("0.400"), 1)
    assert db.customer_ids_to_fetch(day) == [1]
