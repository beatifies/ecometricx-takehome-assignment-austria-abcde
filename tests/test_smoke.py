import datetime as dt

from fastapi.testclient import TestClient

from app.main import app
from ingest.__main__ import parse_args


def test_health_responds():
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ingest_parses_date():
    assert parse_args(["--date", "2026-11-01"]).date == dt.date(2026, 11, 1)
