import datetime as dt

from fastapi.testclient import TestClient

from app.main import app
from ingest.__main__ import parse_args


def test_health_responds():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["db"] in {"ok", "unreachable"}


def test_dashboard_is_served():
    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert "Meter Data Dashboard" in response.text


def test_ingest_parses_date():
    assert parse_args(["--date", "2026-11-01"]).date == dt.date(2026, 11, 1)
    assert parse_args(["--date", "2026-11-01", "--all"]).all


def test_http_errors_use_standard_envelope():
    response = TestClient(app).get("/missing")
    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "NOT_FOUND", "message": "Not Found"}
    }
