"""Team events: sizes, duplicates, matching and winners."""

import pytest

from .conftest import AUTH
from .test_events import join, make, person, status


def hack(client, **over):
    return make(client, title="Tidebreak", kind="Hackathon", hours=24, **{"team_min": 2, "team_max": 3, "tracks": [{"name": "Sea"}], **over})


def team(n=1, mates=1, **over):
    return {**person(n), "team_name": f"Team {n}", "track": "Sea", "teammates": [{"name": f"Mate {i}", "reg_no": f"9{n}0{i}"} for i in range(mates)], **over}


def enter(client, event, body):
    return client.post(f"/api/events/{event['slug']}/register", json=body)


def test_a_team_gets_one_ticket_with_everyone_on_it(client):
    e = hack(client)
    r = enter(client, e, team(1, mates=2))
    assert r.status_code == 201
    html = client.get(f"/ticket/{r.json()['code']}").text
    assert "Team 1: Student 1, Mate 0, Mate 1" in html and "Sea" in html


@pytest.mark.parametrize("over,why", [
    ({"teammates": []}, "2 to 3 people"),
    ({"teammates": [{"name": "M M", "reg_no": f"900{i}"} for i in range(3)]}, "2 to 3 people"),
    ({"team_name": ""}, "team a name"),
    ({"track": "Space"}, "track"),
    ({"teammates": [{"name": "Me Again", "reg_no": "40001"}]}, "own CMS ID"),
])
def test_team_rules(client, over, why):
    r = enter(client, hack(client), team(1, **over))
    assert r.status_code == 422 and why in r.json()["detail"]


def test_nobody_can_be_on_two_teams(client):
    e = hack(client)
    enter(client, e, team(1))
    assert "already registered" in enter(client, e, team(2, teammates=[{"name": "Mate Zero", "reg_no": "9100"}])).json()["detail"]
    assert "that name" in enter(client, e, team(3, team_name="TEAM 1")).json()["detail"]


def test_matching_people_without_a_team(client):
    e = hack(client)
    codes = [enter(client, e, {**person(n), "track": "Sea", "needs_team": True}).json()["code"] for n in (1, 2)]
    enter(client, e, team(3))
    people = client.get(f"/api/admin/events/{e['id']}/registrations", headers=AUTH).json()
    solo = [p["id"] for p in people if p["needs_team"]]
    match = lambda ids, name="Fresh Start": client.post(f"/api/admin/events/{e['id']}/match", json={"team_name": name, "registrations": ids}, headers=AUTH)
    assert match([*solo, people[2]["id"]]).status_code == 409  # one of them has a team
    assert match(solo, "team 3").status_code == 409
    assert match(solo).status_code == 200
    assert all("Fresh Start: Student 1, Student 2" in client.get(f"/ticket/{c}").text for c in codes)


def test_ordinary_events_ignore_team_details(client):
    e = make(client)
    join(client, e, 1, team_name="Sneaky", needs_team=True)
    row = client.get(f"/api/admin/events/{e['id']}/registrations", headers=AUTH).json()[0]
    assert row["team_name"] == "" and row["needs_team"] is False


def test_hackathon_page_shows_what_matters(client):
    hack(client, prizes=[{"place": "First", "reward": "A drone"}])
    make(client, title="Old One", kind="Hackathon", days=-9, winners=[{"place": "First", "team": "Null Pointers", "project": "Tide app"}])
    make(client, title="Just a talk", kind="Talk")
    html = client.get("/hackathons").text
    assert "A drone" in html and "Null Pointers" in html and "Just a talk" not in html


def test_team_sizes_must_make_sense(client):
    e = hack(client)
    assert client.patch(f"/api/admin/events/{e['id']}", json={"team_max": 1}, headers=AUTH).status_code == 422
    assert status(client, enter(client, e, team(1)).json()["code"]) == "confirmed"
