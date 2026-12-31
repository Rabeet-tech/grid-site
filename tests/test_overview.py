"""The dashboard's front page: right numbers, and only what each role may see."""

from .conftest import AUTH
from .test_api import apply
from .test_events import join, make
from .test_security import add_account, setup_president


def test_numbers_add_up(client):
    for i, teams in enumerate((["software"], ["software", "rnd"], ["comms"])):
        assert apply(client, email=f"a{i}@example.com", teams=teams).status_code == 201
    row = client.get("/api/admin/applications", headers=AUTH).json()[0]
    client.patch(f"/api/admin/applications/{row['id']}", json={"status": "accepted"}, headers=AUTH)
    e = make(client, capacity=10)
    join(client, e)
    d = client.get("/api/admin/overview", headers=AUTH).json()
    a = d["applications"]
    assert a["total"] == 3 and a["status"] == {"new": 2, "accepted": 1}
    assert a["teams"] == {"software": 2, "rnd": 1, "comms": 1}
    assert len(a["days"]) == 30 and a["days"][-1]["count"] == 3
    assert d["events"]["coming"][0]["taken"] == 1


def test_each_role_sees_its_own_part(app, client):
    head = setup_president(client)
    editor, _, _ = add_account(app, client, head, "editor", "editor@example.com")
    lead, _, _ = add_account(app, client, head, "lead", "lead@example.com")
    seen = [set(c.get("/api/admin/overview").json()) for c in (editor, lead, client)]
    assert "applications" not in seen[0] and "messages" not in seen[0]
    assert "applications" in seen[1] and "activity" not in seen[1]
    assert "activity" in seen[2]


def test_admin_page_is_an_empty_shell(client):
    apply(client)
    r = client.get("/admin")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "Ali Khan" not in r.text and "noindex" in r.text
