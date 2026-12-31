"""Made-up sample content for trying the site locally: python -m app.cli demo"""

from datetime import timedelta

from sqlalchemy import delete

from . import codes, site
from . import events as rules
from .db import Database, add
from .schemas import AnnouncementIn, EventIn, FaqIn, LogIn, MemberIn, ProjectIn
from .tables import announcements, applications, events, faqs, log_entries, members, messages, now, projects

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

AGENDA = [{"time": "2:00 PM", "title": "Doors and setup"}, {"time": "2:30 PM", "title": "First half"}, {"time": "4:00 PM", "title": "Break"}, {"time": "4:20 PM", "title": "Build something"}]
BODY = """This is sample text for trying out the page.

### What to bring

- A laptop with a charger
- Curiosity

Leads can format this with **bold**, lists and [links](https://example.com)."""
# title, kind, starts in days, hours long, venue, capacity, extra
EVENTS = [
    ("Sample: Tidebreak 24", "Hackathon", 19, 24, "Main library", 30, {
        "agenda": AGENDA, "team_min": 2, "team_max": 4, "rules": "- Start from scratch when the clock starts\n- Libraries and open APIs are fine\n- One submission per team",
        "tracks": [{"name": "Sea", "about": "Anything that helps ships, ports or the people on them."}, {"name": "Campus", "about": "Fix something that annoys you every single day."}, {"name": "Wild card", "about": "Make the judges laugh, then make them think."}],
        "prizes": [{"place": "First", "reward": "Sample prize A"}, {"place": "Second", "reward": "Sample prize B"}, {"place": "Best first-timers", "reward": "Sample prize C"}],
    }),
    ("Sample: Hack the Harbour", "Hackathon", -64, 12, "Main library", 30, {
        "recap": "A sample recap of a past hackathon.", "team_max": 4,
        "winners": [{"place": "First", "team": "Null Pointers", "project": "Tide predictor from phone sensors", "url": "https://example.com"}, {"place": "Second", "team": "Sample Squad", "project": "Canteen queue camera"}],
    }),
    ("Sample: Git without tears", "Workshop", 6, 3, "Computer lab 2", 40, {"agenda": AGENDA}),
    ("Sample: Sonar signals talk", "Talk", 13, 2, "Main auditorium", None, {"registration": False}),
    ("Sample: Intro to embedded Rust", "Workshop", 27, 4, "Electronics lab", 2, {}),
    ("Sample: Build night", "Meetup", 41, 4, "Student centre", 60, {}),
    ("Sample: Arduino crash course", "Workshop", -30, 3, "Electronics lab", 30, {"recap": "Thirty people, thirty blinking lights. This is a sample recap."}),
]

PROJECTS = [
    ("Sample: Harbour AIS map", "software", "testing", "Live ship positions near Karachi on one map.", ["Python", "PostGIS"]),
    ("Sample: Hull crack detector", "rnd", "building", "A small vision model that spots cracks in dry-dock photos.", ["PyTorch", "OpenCV"]),
    ("Sample: Semester in one page", "comms", "shipped", "Every society event as a printable poster.", ["Figma"]),
]
FAQS = [
    ("Sample: Do I need to know how to code?", "No. Two of the three teams don't need it, and the third teaches it."),
    ("Sample: Can I join more than one team?", "Yes. Pick as many as you like when you apply."),
]


def fill(db: Database) -> None:
    today = now().astimezone(rules.PKT).replace(hour=14, minute=0, second=0, microsecond=0)
    with db.tx() as conn:
        for table in (members, log_entries, events, projects, announcements, faqs, applications, messages):
            conn.execute(delete(table))
        site.save(conn, {"handle": "@sample_handle", "contact_email": "sample@example.com"})
        for i, (name, team, role, dept) in enumerate(PEOPLE):
            add(conn, members, MemberIn(name=name, team=team, role=role, dept=dept, sort=i, links={"github": "https://github.com"} if i % 2 else {}).model_dump())
        for days, kind, title, label in LOG:
            entry = LogIn(date=(today - timedelta(days=days)).date(), kind=kind, title=title, result_label=label, result_url="https://github.com" if label else "")
            add(conn, log_entries, entry.model_dump())
        for title, kind, days, hours, venue, capacity, extra in EVENTS:
            start = today + timedelta(days=days)
            event = EventIn(
                title=title, kind=kind, summary="A made-up event that shows how this page looks.", body=BODY, venue=venue,
                starts_at=start, ends_at=start + timedelta(hours=hours), capacity=capacity, published=True, **extra,
            )
            row = add(conn, events, {**event.model_dump(), "slug": rules.slug_for(conn, title)})
            if capacity and event.team_max == 1:
                for n in range(min(capacity, 23)):
                    if days > 0:
                        rules.register(conn, row["id"], {"name": f"Sample Student {n + 1}", "email": f"student{n + 1}@example.com", "reg_no": f"4000{n:02}", "phone": "", "department": "Computer Science"})
        for title, team, stage, summary, stack in PROJECTS:
            add(conn, projects, ProjectIn(title=title, team=team, stage=stage, summary=summary, stack=stack, people="Sample Ayesha, Sample Hamza", repo_url="https://github.com").model_dump())
        for question, answer in FAQS:
            add(conn, faqs, FaqIn(question=question, answer=answer).model_dump())
        add(conn, announcements, AnnouncementIn(title="Sample: Tidebreak 24 registration is open", body="Made-up news. **Bold** works here too.", link_url="https://example.com", link_label="Register", pinned=True).model_dump())
        departments, teams = site.DEFAULTS["departments"], [["software"], ["rnd"], ["software", "rnd"], ["comms"], ["software"]]
        for n in range(37):
            add(conn, applications, {
                "name": f"Sample Applicant {n + 1}", "email": f"applicant{n + 1}@example.com", "reg_no": f"4100{n:02}", "phone": "", "department": departments[(n * n) % 4],
                "year": f"{('1st', '2nd', '3rd', '4th')[n % 4]} year", "teams": teams[n % 5], "skills": "Python, soldering" if n % 3 else "", "link": "",
                "why": "This is made-up text. I'd like to build something that works outside a lab, and I learn faster with other people around.",
                "status": ("new", "new", "interview", "accepted", "new", "waitlist", "rejected")[n % 7], "reference": codes.reference(),
                "created_at": now() - timedelta(days=(n * 7) % 29, hours=n % 5),
            })
        for topic in ("Sponsorship", "Question"):
            add(conn, messages, {"name": "Sample Sender", "email": "sender@example.com", "topic": topic, "body": "A made-up message to show how the inbox looks."})
