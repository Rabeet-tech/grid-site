"""Made-up sample content for trying the site locally: python -m app.cli demo"""

from datetime import timedelta

from sqlalchemy import delete

from . import site
from .db import Database, add
from .schemas import LogIn, MemberIn
from .tables import log_entries, members, now

PEOPLE = [
    ("Sample Ayesha", "software", "President", "Computer Science, 2027"),
    ("Sample Hamza", "rnd", "R&D lead", "Electrical Engineering, 2027"),
    ("Sample Mahnoor", "software", "Software lead", "Computer Science, 2028"),
    ("Sample Bilal", "comms", "Comms lead", "Naval Architecture, 2028"),
    ("Sample Zara", "software", "Member", "Computer Science, 2029"),
    ("Sample Usman", "rnd", "Member", "Mechanical Engineering, 2028"),
    ("Sample Iqra", "comms", "Member", "Electrical Engineering, 2029"),
]
LOG = [
    (12, "Project", "Sample: society website goes live", "Repo"),
    (48, "Event", "Sample: first general meeting, 60 people", ""),
    (75, "Hackathon", "Sample: second place at a city hackathon", "Write-up"),
    (130, "Research", "Sample: survey of low-cost sonar submitted", "Paper"),
]


def fill(db: Database) -> None:
    today = now()
    with db.tx() as conn:
        for table in (members, log_entries):
            conn.execute(delete(table))
        site.save(conn, {"handle": "@sample_handle", "contact_email": "sample@example.com"})
        for i, (name, team, role, dept) in enumerate(PEOPLE):
            add(conn, members, MemberIn(name=name, team=team, role=role, dept=dept, sort=i, links={"github": "https://github.com"} if i % 2 else {}).model_dump())
        for days, kind, title, label in LOG:
            entry = LogIn(date=(today - timedelta(days=days)).date(), kind=kind, title=title, result_label=label, result_url="https://github.com" if label else "")
            add(conn, log_entries, entry.model_dump())
