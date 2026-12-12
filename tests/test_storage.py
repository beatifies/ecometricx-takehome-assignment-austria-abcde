import datetime as dt
from decimal import Decimal

from ingest.client import Read
from ingest.storage import expected_readings, store_success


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
