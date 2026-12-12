import uuid

import psycopg
from psycopg import sql
import pytest

from app.config import DATABASE_URL
from app import db
from app.db import SCHEMA_FILE
from ingest import storage


@pytest.fixture
def isolated_schema(monkeypatch):
    schema_name = f"test_{uuid.uuid4().hex}"

    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        conn.execute(
            sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
        )

    def connect_to_test_schema():
        conn = psycopg.connect(DATABASE_URL)
        conn.execute(
            sql.SQL("SET search_path TO {}").format(sql.Identifier(schema_name))
        )
        return conn

    monkeypatch.setattr(db, "connect", connect_to_test_schema)
    monkeypatch.setattr(storage, "connect", connect_to_test_schema)
    with connect_to_test_schema() as conn:
        conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"), prepare=False)

    yield connect_to_test_schema

    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema_name))
        )
