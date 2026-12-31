"""Events: seats, waitlists, tickets, check-in and calendar files."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app import events as rules
from app.config import ROOT

from .conftest import AUTH


def make(client, days=3, hours=2, **over):
    start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=days)
    body = {"title": "Git Workshop", "kind": "Workshop", "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=hours)).isoformat(), "published": True, **over}
    r = client.post("/api/admin/events", json=body, headers=AUTH)
    assert r.status_code == 201, r.text
    return r.json()


def person(n=1, **over):
    return {"name": f"Student {n}", "email": f"s{n}@example.com", "reg_no": f"4000{n}", "department": "Computer Science", "consent": True, **over}


def join(client, event, n=1, **over):
    return client.post(f"/api/events/{event['slug']}/register", json=person(n, **over))


def status(client, code):
    html = client.get(f"/ticket/{code}").text
    return "waitlisted" if "line</b>" in html else "cancelled" if ">Cancelled<" in html else "confirmed"


def test_event_pages(client):
    e = make(client, summary="Learn git", body="**Bold** <script>alert(1)</script> [x](javascript:alert(1))", agenda=[{"time": "2 PM", "title": "Start"}])
    html = client.get(f"/events/{e['slug']}").text
    assert "<strong>Bold</strong>" in html and "<script>alert" not in html and 'href="javascript' not in html
    assert "Git Workshop" in client.get("/events").text and "Git Workshop" in client.get("/").text
    assert client.get("/events/none").status_code == 404


def test_drafts_are_invisible(client):
    e = make(client, published=False)
    assert client.get(f"/events/{e['slug']}").status_code == 404
    assert client.get("/api/events").json() == []
    assert join(client, e).status_code == 404
    assert len(client.get("/api/admin/events", headers=AUTH).json()) == 1


def test_same_title_gets_its_own_address(client):
    assert [make(client)["slug"] for _ in range(3)] == ["git-workshop", "git-workshop-2", "git-workshop-3"]


@pytest.mark.parametrize("bad", [{"ends_at": "2020-01-01T00:00:00Z"}, {"starts_at": "2027-01-01T10:00:00"}, {"capacity": 0}, {"kind": "Party"}])
def test_event_validation(client, bad):
    start = datetime.now(timezone.utc) + timedelta(days=1)
    body = {"title": "Talk", "kind": "Talk", "starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=1)).isoformat(), **bad}
    assert client.post("/api/admin/events", json=body, headers=AUTH).status_code == 422


def test_a_partial_edit_cannot_put_the_end_before_the_start(client):
    e = make(client)
    assert client.patch(f"/api/admin/events/{e['id']}", json={"ends_at": "2020-01-01T00:00:00Z"}, headers=AUTH).status_code == 422


def test_waitlist_moves_up_in_order(client):
    e = make(client, capacity=2)
    codes = [join(client, e, n).json()["code"] for n in range(1, 5)]
    assert [status(client, c) for c in codes] == ["confirmed", "confirmed", "waitlisted", "waitlisted"]
    assert client.post(f"/api/tickets/{codes[0]}/cancel").status_code == 200
    assert [status(client, c) for c in codes] == ["cancelled", "confirmed", "confirmed", "waitlisted"]
    client.patch(f"/api/admin/events/{e['id']}", json={"capacity": 5}, headers=AUTH)
    assert status(client, codes[3]) == "confirmed"


def test_one_registration_per_email_and_rejoining_goes_to_the_back(client):
    e = make(client, capacity=1)
    first = join(client, e, 1).json()["code"]
    assert join(client, e, 1, email="S1@Example.com").status_code == 409
    join(client, e, 2)
    client.post(f"/api/tickets/{first}/cancel")
    assert join(client, e, 1).json()["status"] == "waitlisted"
    assert client.get(f"/ticket/{first}").status_code == 404  # the old ticket is dead


def test_the_last_seat_goes_to_one_person(app, client):
    e = make(client, capacity=3)

    def attempt(n):
        with app.state.db.tx() as conn:
            return rules.register(conn, e["id"], {k: v for k, v in person(n).items() if k != "consent"})["status"]

    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(attempt, range(12)))
    assert got.count("confirmed") == 3 and got.count("waitlisted") == 9


def test_registration_rules(client):
    assert join(client, make(client, registration=False)).status_code == 403
    assert join(client, make(client, days=-3)).status_code == 403
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert join(client, make(client, closes_at=past)).status_code == 403
    assert join(client, make(client), consent=False).status_code == 422


def test_check_in_once_by_code_or_link(client):
    e, other = make(client, capacity=1), make(client)
    code = join(client, e, 1).json()["code"]
    waiting = join(client, e, 2).json()["code"]
    go = lambda c, **kw: client.post("/api/admin/checkin", json={"code": c, **kw}, headers=AUTH)
    assert go(code, event_id=other["id"]).status_code == 409
    assert go(waiting).status_code == 409
    r = go(f"https://grid.example/ticket/{code.lower()}", event_id=e["id"])
    assert r.status_code == 200 and r.json()["name"] == "Student 1"
    assert go(code).status_code == 409 and "already" in go(code).json()["detail"]
    assert client.post(f"/api/tickets/{code}/cancel").status_code == 409
    assert client.delete(f"/api/admin/registrations/{r.json()['id']}/checkin", headers=AUTH).status_code == 204
    assert go(code).status_code == 200


def test_ticket_pages_are_private(client):
    r = client.get(f"/ticket/{join(client, make(client)).json()['code']}")
    assert r.headers["cache-control"] == "no-store" and "vercel-cdn-cache-control" not in r.headers
    assert 'name="robots" content="noindex"' in r.text and "<svg" in r.text


def test_deleting_an_event_deletes_its_registrations(client):
    e = make(client)
    code = join(client, e).json()["code"]
    assert client.delete(f"/api/admin/events/{e['id']}", headers=AUTH).status_code == 204
    assert client.get(f"/ticket/{code}").status_code == 404


def test_calendar_file(client):
    e = make(client, title="Talk; part 1, sonar " + "é" * 60, summary="line")
    text = client.get(f"/events/{e['slug']}.ics").content
    assert text.startswith(b"BEGIN:VCALENDAR\r\n") and text.endswith(b"END:VCALENDAR\r\n")
    assert all(len(line) <= 75 for line in text.split(b"\r\n"))
    assert "SUMMARY:Talk\\; part 1\\, sonar " in text.decode()
    text.replace(b"\r\n ", b"").decode()  # folding never splits a character
    assert client.get("/calendar.ics").text.count("BEGIN:VEVENT") == 1


def test_times_read_naturally_in_pakistan():
    d = lambda s: datetime.fromisoformat(s)
    base = {"capacity": None, "closes_at": None, "registration": True}
    e = rules.describe({**base, "starts_at": d("2027-01-15T09:00:00+00:00"), "ends_at": d("2027-01-15T12:30:00+00:00")}, 0)
    assert e["when"] == "Friday 15 January, 2 PM to 5:30 PM"


def test_public_events_do_not_leak_registrations(client):
    e = make(client)
    join(client, e)
    for path in ("/api/events", f"/events/{e['slug']}", "/events"):
        assert "s1@example.com" not in client.get(path).text


def test_no_seat_without_a_real_event(app):
    with pytest.raises(HTTPException), app.state.db.tx() as conn:
        rules.lock(conn, 999)
    assert (ROOT / "supabase" / "migrations").is_dir()
