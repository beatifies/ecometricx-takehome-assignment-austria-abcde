import datetime as dt
from decimal import Decimal

import httpx
import pytest

from ingest.client import (
    Customer,
    FetchError,
    NotFoundError,
    Read,
    Reads,
    UtilityApiClient,
)


def _client(handler, sleeps=None, **options):
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport)
    utility_client = UtilityApiClient(
        "http://utility.test",
        client=http_client,
        sleep=(sleeps if sleeps is not None else []).append,
        backoff_base=0.1,
        backoff_cap=0.2,
        **options,
    )
    return utility_client, http_client


def test_retries_server_error_and_parses_customers():
    calls = []
    sleeps = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(503, json={"detail": "Service Unavailable"})
        return httpx.Response(
            200,
            json=[{"id": 1, "meter_id": "MTR-100037", "city": "San Jose"}],
        )

    utility, http_client = _client(handler, sleeps)
    try:
        assert utility.get_customers() == [
            Customer(id=1, meter_id="MTR-100037", city="San Jose")
        ]
    finally:
        utility.close()
        http_client.close()

    assert len(calls) == 2
    assert len(sleeps) == 1
    assert 0 <= sleeps[0] <= 0.1


def test_404_is_not_retried():
    calls = []
    sleeps = []

    def handler(request):
        calls.append(request)
        return httpx.Response(404, json={"detail": "No data for date"})

    utility, http_client = _client(handler, sleeps)
    try:
        with pytest.raises(NotFoundError) as error:
            utility.get_reads(1, dt.date(2026, 12, 31))
    finally:
        utility.close()
        http_client.close()

    assert error.value.attempts == 1
    assert "not retried" in error.value.message
    assert len(calls) == 1
    assert sleeps == []


def test_other_client_errors_are_not_retried():
    calls = []
    sleeps = []

    def handler(request):
        calls.append(request)
        return httpx.Response(400, json={"detail": "Invalid request"})

    utility, http_client = _client(handler, sleeps)
    try:
        with pytest.raises(FetchError) as error:
            utility.get_customers()
    finally:
        utility.close()
        http_client.close()

    assert error.value.attempts == 1
    assert "HTTP 400: Invalid request" in error.value.message
    assert len(calls) == 1
    assert sleeps == []


def test_connection_error_retries():
    calls = []
    sleeps = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ConnectError("connection refused")
        return httpx.Response(200, json=[])

    utility, http_client = _client(handler, sleeps)
    try:
        assert utility.get_customers() == []
    finally:
        utility.close()
        http_client.close()

    assert len(calls) == 2
    assert len(sleeps) == 1


def test_timeout_retries_then_parses_reads_as_utc_decimal():
    calls = []
    sleeps = []

    def handler(request):
        calls.append(request)
        assert request.extensions["timeout"]["connect"] == 3.0
        assert request.extensions["timeout"]["read"] == 10.0
        if len(calls) == 1:
            raise httpx.ReadTimeout("upstream timed out")
        return httpx.Response(
            200,
            json={
                "customer_id": 1,
                "meter_id": "MTR-100037",
                "date": "2026-11-01",
                "interval_minutes": 15,
                "unit": "kWh",
                "reads": [
                    {
                        "interval_start": "2026-11-01T07:00:00Z",
                        "kwh": 1.234,
                        "revision": 2,
                    }
                ],
            },
        )

    utility, http_client = _client(handler, sleeps)
    try:
        result = utility.get_reads(1, dt.date(2026, 11, 1))
    finally:
        utility.close()
        http_client.close()

    assert result == Reads(
        attempts=2,
        reads=[
            Read(
                interval_start=dt.datetime(
                    2026, 11, 1, 7, tzinfo=dt.timezone.utc
                ),
                kwh=Decimal("1.234"),
                revision=2,
            )
        ],
    )
    assert len(calls) == 2
    assert calls[0].url.params["date"] == "2026-11-01"
    assert len(sleeps) == 1


def test_exhausted_retries_include_last_error_and_attempt_count():
    def handler(_):
        return httpx.Response(503, json={"detail": "Service Unavailable"})

    utility, http_client = _client(handler, max_attempts=2)
    try:
        with pytest.raises(FetchError) as error:
            utility.get_customers()
    finally:
        utility.close()
        http_client.close()

    assert error.value.attempts == 2
    assert "HTTP 503: Service Unavailable" in error.value.message
    assert "2 attempts" in error.value.message
