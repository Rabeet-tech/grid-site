"""The public pages: they render, stay cacheable, and never trust stored text."""

import re

import pytest

from app.config import ROOT

from .conftest import AUTH

PAGES = ["/", "/events", "/hackathons", "/projects", "/news", "/contact", "/team", "/log", "/join", "/status", "/privacy"]


@pytest.mark.parametrize("path", PAGES)
def test_pages_render_empty_and_are_cacheable(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "max-age=30" in r.headers["vercel-cdn-cache-control"]
    assert "set-cookie" not in r.headers
    assert len(re.findall(r"<h1[ >]", r.text)) == 1


def test_no_inline_scripts_or_styles_that_the_policy_would_block(client):
    policy = client.get("/").headers["content-security-policy"]
    assert "script-src 'self';" in policy and "'unsafe-eval'" not in policy
    for template in (ROOT / "app" / "templates").glob("*.html"):
        html = template.read_text(encoding="utf-8")
        assert not re.search(r"<script(?![^>]*(\bsrc=|application/ld\+json))", html), template.name
        assert not re.search(r"\son[a-z]+=", html), template.name
        assert "<style" not in html, template.name


def test_stored_text_is_escaped(client):
    client.post("/api/admin/members", json={"name": "<img src=x onerror=alert(1)>", "team": "rnd"}, headers=AUTH)
    assert "<img src=x" not in client.get("/team").text
    assert "&lt;img src=x" in client.get("/team").text


def test_errors_are_pages_for_people_and_json_for_scripts(client):
    page = client.get("/nope")
    assert page.status_code == 404 and "Nothing on this sheet" in page.text and "no-store" in page.headers["cache-control"]
    assert client.get("/api/nope").json() == {"detail": "Not Found"}


def test_every_asset_a_page_links_to_exists(client):
    for path in PAGES:
        for asset in set(re.findall(r'(?:src|href)="(/assets/[^"?]+|/favicon[^"?]+)', client.get(path).text)):
            assert client.get(asset).status_code == 200, asset


def test_a_deploy_without_a_database_shows_a_page(monkeypatch):
    from fastapi.testclient import TestClient

    for name in ("DATABASE_URL", "POSTGRES_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VERCEL", "1")
    from app.main import create_app

    r = TestClient(create_app()).get("/")
    assert r.status_code == 503 and "Almost ready" in r.text


def test_search_engines_get_public_pages_only(client):
    from .test_events import make

    make(client, title="Open Night")
    make(client, title="Secret Draft", published=False)
    text = client.get("/sitemap.xml").text
    assert "http://testserver/events/open-night" in text and "secret-draft" not in text and "/admin" not in text
    assert "Disallow: /admin" in client.get("/robots.txt").text


def test_event_data_for_search_engines_cannot_break_out(client):
    from .test_events import make

    e = make(client, title="</script><script>alert(1)</script>")
    assert "<script>alert(1)" not in client.get(f"/events/{e['slug']}").text


def test_share_images_exist(client):
    for name in ("/share.png", "/touch-icon.png"):
        assert client.get(name).content.startswith(b"\x89PNG")
