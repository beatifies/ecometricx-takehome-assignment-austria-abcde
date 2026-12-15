import datetime as dt
from decimal import Decimal

import httpx
import pytest

from ingest import __main__ as ingest_command
from ingest.client import Customer, FetchError, Read, Reads, UtilityApiClient


def _mock_http_client(handler):
    transport = httpx.MockTransport(handler)
    return httpx.Client(transport=transport)


class FakeUtilityClient:
    def __init__(self, customers, failures=None):
        self.customers = customers
        self.failures = failures or {}
        self.requested_customer_ids = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def get_customers(self):
        if isinstance(self.customers, Exception):
            raise self.customers
        return self.customers

    def get_reads(self, customer_id, _):
        self.requested_customer_ids.append(customer_id)
        if customer_id in self.failures:
            raise self.failures[customer_id]
        return Reads(
            attempts=1,
            reads=[
                Read(
                    interval_start=dt.datetime(
                        2026, 11, 1, 7, tzinfo=dt.timezone.utc
                    ),
                    kwh=Decimal("0"),
                    revision=1,
                )
            ],
        )


def test_ingest_continues_after_customer_fetch_failure(monkeypatch, capsys):
    customers = [
        Customer(1, "MTR-100037", "San Jose"),
        Customer(2, "MTR-100074", "Sunnyvale"),
        Customer(3, "MTR-100111", "Palo Alto"),
    ]
    client = FakeUtilityClient(
        customers,
        failures={2: FetchError("HTTP 503 after 5 attempts", attempts=5)},
    )
    saved_customers = []
    saved_results = []
    saved_failures = []
    monkeypatch.setattr(ingest_command.db, "init_schema", lambda: None)
    monkeypatch.setattr(
        ingest_command.db, "upsert_customers", saved_customers.extend
    )
    monkeypatch.setattr(
        ingest_command.db,
        "customer_ids_to_fetch",
        lambda _, fetch_all: [1, 2, 3],
    )
    monkeypatch.setattr(ingest_command, "expected_readings", lambda _: 100)
    monkeypatch.setattr(ingest_command.db, "missing_readings_total", lambda _: 198)

    def store_result(customer_id, meter_id, day, attempts, reads):
        saved_results.append((customer_id, meter_id, day, attempts, reads))
        return 1, 99

    monkeypatch.setattr(
        ingest_command,
        "store_success",
        store_result,
    )
    monkeypatch.setattr(
        ingest_command,
        "store_failure",
        lambda customer_id, day, attempts, error: saved_failures.append(
            (customer_id, day, attempts, error)
        ),
    )
    monkeypatch.setattr(
        ingest_command,
        "UtilityApiClient",
        lambda _: client,
    )

    ingest_command.main(["--date", "2026-11-01"])

    output = capsys.readouterr()
    assert saved_customers == [
        (1, "MTR-100037", "San Jose"),
        (2, "MTR-100074", "Sunnyvale"),
        (3, "MTR-100111", "Palo Alto"),
    ]
    assert client.requested_customer_ids == [1, 2, 3]
    assert [customer_id for customer_id, *_ in saved_results] == [
        1,
        3,
    ]
    assert saved_failures == [
        (2, dt.date(2026, 11, 1), 5, "HTTP 503 after 5 attempts")
    ]
    assert "Result: 2 succeeded, 1 failed" in output.out
    assert "Missing readings (customers with data): 198" in output.out
    assert "3 total, 3 to fetch, 0 skipped" in output.out
    assert "FAILED customer 2" in output.err


def test_customer_list_failure_exits_without_saving_customers(
    monkeypatch, capsys
):
    client = FakeUtilityClient(
        FetchError("HTTP 503 after 5 attempts", attempts=5)
    )
    saved_customers = []
    monkeypatch.setattr(ingest_command.db, "init_schema", lambda: None)
    monkeypatch.setattr(
        ingest_command.db, "upsert_customers", saved_customers.extend
    )
    monkeypatch.setattr(
        ingest_command,
        "UtilityApiClient",
        lambda _: client,
    )

    with pytest.raises(SystemExit) as error:
        ingest_command.main(["--date", "2026-11-01"])

    output = capsys.readouterr()
    assert error.value.code == 1
    assert saved_customers == []
    assert "Nothing was written" in output.err


def test_all_option_requests_successful_customers_again(monkeypatch, capsys):
    customers = [
        Customer(1, "MTR-100037", "San Jose"),
        Customer(2, "MTR-100074", "Sunnyvale"),
    ]
    client = FakeUtilityClient(customers)
    fetch_all_values = []

    def select_customer_ids(_, fetch_all):
        fetch_all_values.append(fetch_all)
        return [1, 2] if fetch_all else [2]

    monkeypatch.setattr(ingest_command.db, "init_schema", lambda: None)
    monkeypatch.setattr(ingest_command.db, "upsert_customers", lambda _: None)
    monkeypatch.setattr(
        ingest_command.db,
        "customer_ids_to_fetch",
        select_customer_ids,
    )
    monkeypatch.setattr(ingest_command, "expected_readings", lambda _: 100)
    monkeypatch.setattr(ingest_command.db, "missing_readings_total", lambda _: 198)
    monkeypatch.setattr(
        ingest_command, "store_success", lambda *_: (1, 99)
    )
    monkeypatch.setattr(ingest_command, "UtilityApiClient", lambda _: client)

    ingest_command.main(["--date", "2026-11-01", "--all"])

    output = capsys.readouterr()
    assert fetch_all_values == [True]
    assert client.requested_customer_ids == [1, 2]
    assert "2 total, 2 to fetch, 0 skipped" in output.out


def test_retry_then_success_stores_readings(
    isolated_schema, monkeypatch, capsys
):
    day = dt.date(2026, 11, 1)
    reads_requests = 0

    def handler(request):
        nonlocal reads_requests
        if request.url.path == "/customers":
            return httpx.Response(
                200,
                json=[{"id": 1, "meter_id": "MTR-100037", "city": "San Jose"}],
            )
        if request.url.path == "/customers/1/reads":
            reads_requests += 1
            if reads_requests == 1:
                return httpx.Response(
                    503, json={"detail": "Temporary upstream failure"}
                )
            return httpx.Response(
                200,
                json={
                    "reads": [
                        {
                            "interval_start": "2026-11-01T07:00:00Z",
                            "kwh": "0.500",
                            "revision": 1,
                        },
                        {
                            "interval_start": "2026-11-01T07:15:00Z",
                            "kwh": "0.750",
                            "revision": 1,
                        },
                    ]
                },
            )
        return httpx.Response(404)

    with _mock_http_client(handler) as http_client:
        utility_client = UtilityApiClient(
            "http://utility.test",
            client=http_client,
            max_attempts=3,
            backoff_base=0,
            backoff_cap=0,
            sleep=lambda _: None,
        )
        monkeypatch.setattr(
            ingest_command,
            "UtilityApiClient",
            lambda _: utility_client,
        )

        ingest_command.main(["--date", day.isoformat()])

    output = capsys.readouterr()
    with isolated_schema() as conn:
        readings = conn.execute(
            """
            SELECT interval_start, kwh, revision
            FROM readings
            WHERE meter_id = 'MTR-100037'
            ORDER BY interval_start
            """
        ).fetchall()
        status = conn.execute(
            """
            SELECT status, attempts, last_error, readings_count,
                   missing_readings
            FROM fetch_status
            WHERE customer_id = 1 AND local_date = %s
            """,
            (day,),
        ).fetchone()

    assert reads_requests == 2
    assert readings == [
        (
            dt.datetime(2026, 11, 1, 7, tzinfo=dt.timezone.utc),
            Decimal("0.500"),
            1,
        ),
        (
            dt.datetime(2026, 11, 1, 7, 15, tzinfo=dt.timezone.utc),
            Decimal("0.750"),
            1,
        ),
    ]
    assert status == ("succeeded", 2, None, 2, 98)
    assert "Result: 1 succeeded, 0 failed" in output.out


def test_reingesting_date_leaves_database_rows_unchanged(
    isolated_schema, monkeypatch, capsys
):
    day = dt.date(2026, 11, 2)
    reads_requests = 0

    def handler(request):
        nonlocal reads_requests
        if request.url.path == "/customers":
            return httpx.Response(
                200,
                json=[{"id": 1, "meter_id": "MTR-100037", "city": "San Jose"}],
            )
        if request.url.path == "/customers/1/reads":
            reads_requests += 1
            return httpx.Response(
                200,
                json={
                    "reads": [
                        {
                            "interval_start": "2026-11-02T07:00:00Z",
                            "kwh": "0.400",
                            "revision": 1,
                        },
                        {
                            "interval_start": "2026-11-02T07:15:00Z",
                            "kwh": "0.600",
                            "revision": 1,
                        },
                    ]
                },
            )
        return httpx.Response(404)

    with _mock_http_client(handler) as http_client:
        utility_client = UtilityApiClient(
            "http://utility.test",
            client=http_client,
            sleep=lambda _: None,
        )
        monkeypatch.setattr(
            ingest_command,
            "UtilityApiClient",
            lambda _: utility_client,
        )

        ingest_command.main(["--date", day.isoformat()])
        with isolated_schema() as conn:
            rows_after_first_run = conn.execute(
                """
                SELECT meter_id, interval_start, kwh, revision
                FROM readings
                ORDER BY meter_id, interval_start
                """
            ).fetchall()

        ingest_command.main(["--date", day.isoformat(), "--all"])
        #ingest_command.main(["--date", day.isoformat()])
        output = capsys.readouterr()

    with isolated_schema() as conn:
        rows_after_second_run = conn.execute(
            """
            SELECT meter_id, interval_start, kwh, revision
            FROM readings
            ORDER BY meter_id, interval_start
            """
        ).fetchall()

    assert rows_after_second_run == rows_after_first_run
    assert reads_requests == 2
    assert "1 total, 1 to fetch, 0 skipped" in output.out
