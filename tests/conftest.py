"""Shared fixtures.

Tests use a throwaway SQLite file. To run the same tests against Postgres (what Supabase runs), set
TEST_DATABASE_URL to an EMPTY database: its public schema is dropped before every test.
"""

import os

import pytest
from fastapi.testclient import TestClient

TOKEN = "t" * 32
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name in ("DATABASE_URL", "POSTGRES_URL", "SUPABASE_URL", "SUPABASE_SECRET_KEY", "VERCEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GRID_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("GRID_PHOTO_DIR", str(tmp_path / "photos"))
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        monkeypatch.setenv("DATABASE_URL", url)

    from app.main import create_app

    app = create_app()
    if url:
        with app.state.db.engine.begin() as conn:
            conn.exec_driver_sql("drop schema public cascade")
            conn.exec_driver_sql("create schema public")
        app.state.db.migrate()
    yield app
    app.state.db.engine.dispose()


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c
