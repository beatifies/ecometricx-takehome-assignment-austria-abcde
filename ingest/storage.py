"""Reading deduplication, calendar calculations, and persistence."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.db import connect
from ingest.client import Read

LOCAL_TZ = ZoneInfo("America/Los_Angeles")
INTERVAL_MINUTES = 15


def expected_readings(local_date: date) -> int:
    start = datetime.combine(local_date, time.min, tzinfo=LOCAL_TZ)
    end = datetime.combine(
        local_date + timedelta(days=1), time.min, tzinfo=LOCAL_TZ
    )
    duration = end.astimezone(timezone.utc) - start.astimezone(timezone.utc)
    return int(duration.total_seconds() // (INTERVAL_MINUTES * 60))


def deduplicate_readings(readings: list[Read]) -> list[Read]:
    unique: dict[datetime, Read] = {}
    for reading in readings:
        current = unique.get(reading.interval_start)
        if current is None or reading.revision > current.revision:
            unique[reading.interval_start] = reading
    return [unique[interval_start] for interval_start in sorted(unique)]


def store_success(
    customer_id: int,
    meter_id: str,
    local_date: date,
    attempts: int,
    readings: list[Read],
) -> tuple[int, int]:
    unique_readings = deduplicate_readings(readings)
    readings_count = len(unique_readings)
    missing_readings = max(0, expected_readings(local_date) - readings_count)

    with connect() as conn:
        with conn.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO readings (meter_id, interval_start, kwh, revision)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (meter_id, interval_start) DO UPDATE
                SET kwh = EXCLUDED.kwh,
                    revision = EXCLUDED.revision,
                    updated_at = now()
                WHERE EXCLUDED.revision > readings.revision
                """,
                [
                    (
                        meter_id,
                        reading.interval_start,
                        reading.kwh,
                        reading.revision,
                    )
                    for reading in unique_readings
                ],
            )
            cursor.execute(
                """
                INSERT INTO fetch_status (
                    customer_id, local_date, status, attempts, last_error,
                    last_attempt_at, last_success_at, readings_count,
                    missing_readings
                )
                VALUES (%s, %s, 'succeeded', %s, NULL, now(), now(), %s, %s)
                ON CONFLICT (customer_id, local_date) DO UPDATE
                SET status = 'succeeded',
                    attempts = EXCLUDED.attempts,
                    last_error = NULL,
                    last_attempt_at = now(),
                    last_success_at = now(),
                    readings_count = EXCLUDED.readings_count,
                    missing_readings = EXCLUDED.missing_readings
                """,
                (
                    customer_id,
                    local_date,
                    attempts,
                    readings_count,
                    missing_readings,
                ),
            )

    return readings_count, missing_readings


def store_failure(
    customer_id: int,
    local_date: date,
    attempts: int,
    error: str,
) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO fetch_status (
                customer_id, local_date, status, attempts, last_error,
                last_attempt_at
            )
            VALUES (%s, %s, 'failed', %s, %s, now())
            ON CONFLICT (customer_id, local_date) DO UPDATE
            SET status = 'failed',
                attempts = EXCLUDED.attempts,
                last_error = EXCLUDED.last_error,
                last_attempt_at = now()
            """,
            (customer_id, local_date, attempts, error),
        )
