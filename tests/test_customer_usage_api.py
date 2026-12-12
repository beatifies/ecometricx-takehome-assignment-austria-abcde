import datetime as dt
from decimal import Decimal

from fastapi.testclient import TestClient

from app.main import app


def test_usage_keeps_both_fall_back_hours_and_counts_gaps(isolated_schema):
    day = dt.date(2026, 11, 1)
    with isolated_schema() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO customers (id, meter_id, city)
                VALUES (1, 'MTR-100037', 'San Jose')
                """
            )
            cursor.execute(
                """
                INSERT INTO fetch_status (
                    customer_id, local_date, status, attempts,
                    last_attempt_at, last_success_at, readings_count,
                    missing_readings
                )
                VALUES (1, %s, 'succeeded', 1, now(), now(), 3, 97)
                """,
                (day,),
            )
            cursor.executemany(
                """
                INSERT INTO readings (meter_id, interval_start, kwh, revision)
                VALUES ('MTR-100037', %s, %s, 1)
                """,
                [
                    (dt.datetime(2026, 11, 1, 8, 0, tzinfo=dt.timezone.utc), Decimal("0.500")),
                    (dt.datetime(2026, 11, 1, 8, 15, tzinfo=dt.timezone.utc), Decimal("1.000")),
                    (dt.datetime(2026, 11, 1, 9, 0, tzinfo=dt.timezone.utc), Decimal("0.250")),
                ],
            )

    response = TestClient(app).get(
        f"/customers/1/usage?date={day.isoformat()}"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["customer_id"] == 1
    assert body["date"] == "2026-11-01"
    assert len(body["hours"]) == 25
    repeated_hours = [
        hour for hour in body["hours"]
        if hour["hour_start"].startswith("2026-11-01T01:00:00")
    ]
    assert [hour["hour_start"] for hour in repeated_hours] == [
        "2026-11-01T01:00:00-07:00",
        "2026-11-01T01:00:00-08:00",
    ]
    assert repeated_hours[0]["kwh"] == 1.5
    assert repeated_hours[0]["missing_readings"] == 2
    assert repeated_hours[1]["kwh"] == 0.25
    assert repeated_hours[1]["missing_readings"] == 3


def test_usage_returns_404_for_unknown_customer_or_unfetched_date(
    isolated_schema,
):
    day = dt.date(2026, 11, 1)
    with isolated_schema() as conn:
        conn.execute(
            """
            INSERT INTO customers (id, meter_id, city)
            VALUES (1, 'MTR-100037', 'San Jose')
            """
        )

    client = TestClient(app)
    unknown_customer = client.get(f"/customers/99/usage?date={day.isoformat()}")
    unfetched_date = client.get(f"/customers/1/usage?date={day.isoformat()}")

    assert unknown_customer.status_code == 404
    assert unfetched_date.status_code == 404


def test_usage_is_available_after_failed_refetch_if_prior_success_exists(
    isolated_schema,
):
    day = dt.date(2026, 11, 1)
    interval = dt.datetime(2026, 11, 1, 7, tzinfo=dt.timezone.utc)
    with isolated_schema() as conn:
        conn.execute(
            """
            INSERT INTO customers (id, meter_id, city)
            VALUES (1, 'MTR-100037', 'San Jose')
            """
        )
        conn.execute(
            """
            INSERT INTO fetch_status (
                customer_id, local_date, status, attempts, last_error,
                last_attempt_at, last_success_at, readings_count,
                missing_readings
            )
            VALUES (1, %s, 'failed', 5, 'HTTP 503', now(), now(), 1, 99)
            """,
            (day,),
        )
        conn.execute(
            """
            INSERT INTO readings (meter_id, interval_start, kwh, revision)
            VALUES ('MTR-100037', %s, 0.400, 1)
            """,
            (interval,),
        )

    response = TestClient(app).get(
        f"/customers/1/usage?date={day.isoformat()}"
    )

    assert response.status_code == 200
    first_hour = response.json()["hours"][0]
    assert first_hour["hour_start"] == "2026-11-01T00:00:00-07:00"
    assert first_hour["kwh"] == 0.4
    assert first_hour["missing_readings"] == 3
