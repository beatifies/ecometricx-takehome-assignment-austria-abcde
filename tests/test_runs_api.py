import datetime as dt

from fastapi.testclient import TestClient

from app.main import app


def test_run_returns_customer_status_and_missing_reading_total(isolated_schema):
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
                ],
            )
            cursor.executemany(
                """
                INSERT INTO fetch_status (
                    customer_id, local_date, status, attempts, last_error,
                    last_attempt_at, last_success_at, readings_count,
                    missing_readings
                )
                VALUES (%s, %s, %s, %s, %s, now(), %s, %s, %s)
                """,
                [
                    (
                        1,
                        day,
                        "succeeded",
                        2,
                        None,
                        dt.datetime.now(dt.timezone.utc),
                        100,
                        3,
                    ),
                    (2, day, "failed", 5, "HTTP 503", None, None, None),
                ],
            )

    response = TestClient(app).get(f"/runs/{day.isoformat()}")

    assert response.status_code == 200
    assert response.json() == {
        "date": "2026-11-01",
        "customers": [
            {
                "customer_id": 1,
                "status": "succeeded",
                "last_error": None,
                "attempts": 2,
                "missing_readings": 3,
            },
            {
                "customer_id": 2,
                "status": "failed",
                "last_error": "HTTP 503",
                "attempts": 5,
                "missing_readings": None,
            },
        ],
        "missing_readings_total": 3,
    }


def test_run_missing_total_excludes_customer_without_success(isolated_schema):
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
                ],
            )
            cursor.executemany(
                """
                INSERT INTO fetch_status (
                    customer_id, local_date, status, attempts, last_error,
                    last_attempt_at, last_success_at, readings_count,
                    missing_readings
                )
                VALUES (%s, %s, 'failed', 1, %s, now(), NULL, NULL, NULL)
                """,
                [
                    (1, day, "temporary failure"),
                    (2, day, "temporary failure"),
                ],
            )

    response = TestClient(app).get(f"/runs/{day.isoformat()}")

    assert response.status_code == 200
    body = response.json()
    assert body["missing_readings_total"] == 0
    assert [customer["missing_readings"] for customer in body["customers"]] == [
        None,
        None,
    ]


def test_run_returns_404_when_no_results_exist(isolated_schema):
    response = TestClient(app).get("/runs/2026-11-01")

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "NOT_FOUND",
            "message": "No results found for this date",
        }
    }
