"""Projects, announcements, questions and the contact form."""

from datetime import datetime, timedelta, timezone

import pytest

from .conftest import AUTH

SAMPLES = {
    "projects": ({"title": "Harbour map", "team": "software", "stage": "building", "stack": ["Python"]}, {"stage": "shipped"}, "/projects"),
    "announcements": ({"title": "Finals week", "body": "No meetings."}, {"pinned": True}, "/news"),
    "faqs": ({"question": "Is it free?", "answer": "Yes."}, {"answer": "Always."}, "/contact"),
}


@pytest.mark.parametrize("path", SAMPLES)
def test_create_edit_delete(client, path):
    body, edit, page = SAMPLES[path]
    label = body.get("title") or body["question"]
    row = client.post(f"/api/admin/{path}", json=body, headers=AUTH)
    assert row.status_code == 201
    assert label in client.get(page).text
    url = f"/api/admin/{path}/{row.json()['id']}"
    changed = client.patch(url, json=edit, headers=AUTH).json()
    assert {**row.json(), **edit} == changed
    assert client.patch(url, json={"nope": 1}, headers=AUTH).status_code == 422
    assert client.delete(url, headers=AUTH).status_code == 204
    assert label not in client.get(page).text
    assert client.get("/api/admin/activity", headers=AUTH).json()[0]["subject"] == label


def test_unpublished_and_expired_items_are_hidden(client):
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    client.post("/api/admin/projects", json={"title": "Secret thing", "team": "rnd", "published": False}, headers=AUTH)
    client.post("/api/admin/announcements", json={"title": "Old news", "expires_at": yesterday}, headers=AUTH)
    client.post("/api/admin/announcements", json={"title": "Draft news", "published": False}, headers=AUTH)
    assert client.get("/api/projects").json() == [] and client.get("/api/announcements").json() == []
    home = client.get("/").text
    assert not any(t in home for t in ("Secret thing", "Old news", "Draft news"))


def test_pinned_announcements_come_first(client):
    for title, pinned in (("First", True), ("Second", False)):
        client.post("/api/admin/announcements", json={"title": title, "pinned": pinned}, headers=AUTH)
    assert [a["title"] for a in client.get("/api/announcements").json()] == ["First", "Second"]


def test_contact_reaches_the_inbox(client):
    body = {"name": "Sana Tariq", "email": "sana@example.com", "topic": "Sponsorship", "body": "We'd like to sponsor your hackathon."}
    assert client.post("/api/contact", json=body).status_code == 201
    row = client.get("/api/admin/messages?status=new", headers=AUTH).json()[0]
    assert row["name"] == "Sana Tariq"
    client.patch(f"/api/admin/messages/{row['id']}", json={"status": "done"}, headers=AUTH)
    assert client.get("/api/admin/messages?status=new", headers=AUTH).json() == []
    assert client.post("/api/contact", json={**body, "body": "hi"}).status_code == 422
    assert [client.post("/api/contact", json=body).status_code for _ in range(5)] == [201] * 4 + [429]


def test_markdown_cannot_carry_scripts_or_trackers(client):
    client.post("/api/admin/faqs", json={"question": "Is this safe?", "answer": "<iframe src=//evil></iframe> [a](javascript:alert(1)) ![x](https://evil.example/p.gif)"}, headers=AUTH)
    html = client.get("/contact").text
    assert "<iframe" not in html and 'href="javascript' not in html and "<img" not in html
