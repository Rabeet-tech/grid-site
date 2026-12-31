"""Accounts, roles, sessions and the checks that sit in front of every route."""

import re

import pytest
from fastapi.testclient import TestClient

from .conftest import AUTH, TOKEN
from .test_api import apply

PASSWORD = "correct horse battery"


def setup_president(client, email="president@example.com"):
    r = client.post("/api/auth/setup", json={"token": TOKEN, "name": "Ayesha Noor", "email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return csrf(client)


def csrf(client):
    return {"X-CSRF-Token": client.get("/api/auth/me").json()["csrf"]}


def add_account(app, client, head, role, email):
    """Create an account the way the president does, then sign in as that person and pick a password."""
    r = client.post("/api/admin/accounts", json={"name": "Some One", "email": email, "role": role}, headers=head)
    assert r.status_code == 201
    other = TestClient(app)
    temp = r.json()["temporary_password"]
    assert other.post("/api/auth/login", json={"email": email, "password": temp}).status_code == 200
    h = csrf(other)
    assert other.get("/api/admin/members").status_code == 403  # must pick a password first
    assert other.post("/api/auth/password", json={"current": temp, "new": PASSWORD}, headers=h).status_code == 200
    return other, h, r.json()["id"]


def test_setup_needs_the_owner_token_and_runs_once(client):
    body = {"token": "wrong", "name": "Eve Eve", "email": "eve@example.com", "password": PASSWORD}
    assert client.get("/api/auth/setup").json() == {"step": "account"}
    assert client.post("/api/auth/setup", json=body).status_code == 401
    setup_president(client)
    assert client.get("/api/auth/setup").json() == {"step": "done"}
    assert client.post("/api/auth/setup", json={**body, "token": TOKEN}).status_code == 409


def test_owner_token_resets_a_lost_password(client, app):
    setup_president(client)
    new = {"token": TOKEN, "name": "Ayesha Noor", "email": "president@example.com", "password": "another long phrase"}
    fresh = TestClient(app)
    assert fresh.post("/api/auth/setup", json=new).status_code == 200
    assert client.get("/api/auth/me").status_code == 401  # old sessions are closed
    assert fresh.post("/api/auth/login", json={"email": new["email"], "password": PASSWORD}).status_code == 401


def test_session_cookie_is_locked_down(app):
    https = TestClient(app, base_url="https://testserver")
    r = https.post("/api/auth/setup", json={"token": TOKEN, "name": "Ayesha Noor", "email": "p@example.com", "password": PASSWORD})
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("__Host-grid_session=")
    for part in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
        assert part in cookie


def test_changes_need_the_csrf_token(client):
    head = setup_president(client)
    body = {"name": "Sara", "team": "software"}
    assert client.post("/api/admin/members", json=body).status_code == 403
    assert client.post("/api/admin/members", json=body, headers={"X-CSRF-Token": "guess"}).status_code == 403
    assert client.post("/api/admin/members", json=body, headers=head).status_code == 201


@pytest.mark.parametrize("headers", [{"sec-fetch-site": "cross-site"}, {"sec-fetch-site": "same-site"}, {"origin": "https://evil.example"}, {"origin": "null"}])
def test_other_websites_cannot_post(client, headers):
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "x"}, headers=headers).status_code == 403


def test_same_origin_is_accepted(client):
    r = client.post("/api/auth/login", json={"email": "a@example.com", "password": "x"}, headers={"origin": "http://testserver"})
    assert r.status_code == 401


def test_login_locks_after_repeated_failures(client):
    setup_president(client)
    guess = {"email": "president@example.com", "password": "wrong"}
    codes = [client.post("/api/auth/login", json=guess).status_code for _ in range(9)]
    assert codes == [401] * 8 + [429]
    # the right password is refused too while locked, but other people on the network are not affected
    assert client.post("/api/auth/login", json={**guess, "password": PASSWORD}).status_code == 429
    assert client.post("/api/auth/login", json={**guess, "email": "other@example.com"}).status_code == 401


def test_roles(app, client):
    head = setup_president(client)
    editor, eh, _ = add_account(app, client, head, "editor", "editor@example.com")
    lead, lh, _ = add_account(app, client, head, "lead", "lead@example.com")
    apply(client)

    assert editor.post("/api/admin/members", json={"name": "Sara", "team": "rnd"}, headers=eh).status_code == 201
    assert editor.get("/api/admin/applications").status_code == 403
    assert editor.get("/api/admin/activity").status_code == 403

    app_id = lead.get("/api/admin/applications").json()[0]["id"]
    assert lead.patch(f"/api/admin/applications/{app_id}", json={"status": "accepted"}, headers=lh).status_code == 200
    assert lead.delete(f"/api/admin/applications/{app_id}", headers=lh).status_code == 403
    assert lead.patch("/api/admin/settings", json={"handle": "@x"}, headers=lh).status_code == 403
    assert lead.get("/api/admin/accounts").status_code == 403


def test_every_admin_route_is_protected(app):
    """Walks the real route list, so a route added later without a role fails here."""
    anon = TestClient(app)
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        if path.startswith("/api/admin"):
            for method in operations:
                r = anon.request(method, re.sub(r"\{[^}]+\}", "1", path))
                assert r.status_code == 401, f"{method} {path} answered {r.status_code}"
                checked += 1
    assert checked >= 20


def test_switching_off_an_account_ends_its_sessions(app, client):
    head = setup_president(client)
    editor, _, id_ = add_account(app, client, head, "editor", "editor@example.com")
    assert editor.get("/api/admin/members").status_code == 200
    assert client.patch(f"/api/admin/accounts/{id_}", json={"active": False}, headers=head).status_code == 200
    assert editor.get("/api/admin/members").status_code == 401
    assert editor.post("/api/auth/login", json={"email": "editor@example.com", "password": PASSWORD}).status_code == 401


def test_the_last_president_cannot_be_removed(client):
    head = setup_president(client)
    me = client.get("/api/auth/me").json()["id"]
    assert client.patch(f"/api/admin/accounts/{me}", json={"role": "editor"}, headers=head).status_code == 409
    assert client.patch(f"/api/admin/accounts/{me}", json={"active": False}, headers=head).status_code == 409
    assert client.delete(f"/api/admin/accounts/{me}", headers=head).status_code == 409
    assert client.get("/api/auth/me").json()["role"] == "president"


def test_changes_are_recorded(client):
    head = setup_president(client)
    client.post("/api/admin/members", json={"name": "Sara Malik", "team": "software"}, headers=head)
    latest = client.get("/api/admin/activity").json()[0]
    assert (latest["actor"], latest["action"], latest["subject"]) == ("Ayesha Noor", "Added member", "Sara Malik")


def test_secrets_never_leave_the_server(client):
    head = setup_president(client)
    assert "scrypt" not in client.get("/api/admin/accounts").text
    assert "password_hash" not in client.get("/api/auth/me").text
    client.post("/api/auth/logout", headers=head)
    assert client.get("/api/auth/me").status_code == 401


def test_weak_passwords_are_refused(client):
    for bad in ("short", "aaaaaaaaaaaaaaaa"):
        r = client.post("/api/auth/setup", json={"token": TOKEN, "name": "Ayesha Noor", "email": "p@example.com", "password": bad})
        assert r.status_code == 422 and "password" in r.json()["errors"]


def test_floods_are_slowed(client):
    codes = {client.get("/api/health").status_code for _ in range(610)}
    assert codes == {200, 429}
    page = client.get("/team")
    assert page.status_code == 429 and "<h1>Too many requests</h1>" in page.text
    assert client.get("/assets/site.css").status_code == 200


def test_setup_creates_the_tables_on_an_empty_postgres(app, client):
    if app.state.db.is_sqlite:
        pytest.skip("needs TEST_DATABASE_URL")
    with app.state.db.engine.begin() as conn:
        conn.exec_driver_sql("drop schema public cascade")
        conn.exec_driver_sql("create schema public")
    assert client.get("/api/site").status_code == 503
    assert client.get("/api/auth/setup").json() == {"step": "account"}
    bad = {"token": "wrong", "name": "Eve Eve", "email": "eve@example.com", "password": PASSWORD}
    assert client.post("/api/auth/setup", json=bad).status_code == 401
    assert client.get("/api/site").status_code == 503  # a wrong token created nothing
    setup_president(client)
    assert client.get("/api/site", headers=AUTH).status_code == 200
