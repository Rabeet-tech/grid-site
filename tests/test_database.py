"""The database layer: schema, limits under load, and a deploy with nothing connected yet."""

import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app import limits
from app.tables import metadata

postgres_only = pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL")


@postgres_only
def test_migrations_match_the_table_definitions(app):
    db = inspect(app.state.db.engine)
    for table in metadata.sorted_tables:
        in_sql = {c["name"]: c["nullable"] for c in db.get_columns(table.name)}
        in_code = {c.name: c.nullable for c in table.columns}
        assert in_sql == in_code, table.name


@postgres_only
def test_every_table_is_closed_to_the_supabase_public_api(app):
    with app.state.db.engine.connect() as conn:
        open_tables = conn.exec_driver_sql(
            "select relname from pg_class where relnamespace = 'public'::regnamespace and relkind = 'r' and not relrowsecurity"
        ).scalars().all()
        policies = conn.exec_driver_sql("select count(*) from pg_policies where schemaname = 'public'").scalar_one()
    assert open_tables == [] and policies == 0


@postgres_only
def test_migrate_twice_is_harmless(app):
    assert app.state.db.migrate() == []


def test_limit_is_exact_when_requests_arrive_together(app):
    def attempt(_):
        try:
            limits.hit(app.state.db, "burst", 10, 3600)
            return True
        except HTTPException as e:
            assert e.status_code == 429 and int(e.headers["Retry-After"]) > 0
            return False

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(attempt, range(30))) == 10


def test_vercel_without_a_database_answers_clearly(monkeypatch):
    for name in ("DATABASE_URL", "POSTGRES_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VERCEL", "1")
    from app.main import create_app

    r = TestClient(create_app()).get("/api/health")
    assert r.status_code == 503 and "not connected" in r.json()["detail"]


@pytest.mark.parametrize("url", ["postgres://u:p@db.example.com:6543/postgres?pgbouncer=true&supa=x", "postgresql://u:p@db.example.com:6543/postgres"])
def test_supabase_connection_strings_are_accepted(monkeypatch, url):
    from app import config

    monkeypatch.setenv("DATABASE_URL", url)
    assert config.load().database_url == "postgresql+psycopg://u:p@db.example.com:6543/postgres?sslmode=require"


def test_forwarded_address_is_ignored_without_a_proxy(client):
    from .test_api import apply

    codes = []
    for i in range(6):
        body = {"name": "Ali Khan", "email": f"u{i}@gmail.com", "department": "Computer Science"}
        codes.append(client.post("/api/applications", json=body, headers={"x-forwarded-for": f"10.0.0.{i}"}).status_code)
    assert codes == [201] * 5 + [429]
    assert apply(client).status_code == 429


def test_oversized_body_is_refused(client):
    assert client.post("/api/applications", content=b"x" * 70_000).status_code == 413
