"""The public website."""

from typing import get_args

from fastapi import APIRouter, Request, Response
from sqlalchemy import select

from .. import events as rules
from .. import site
from ..db import rows
from ..schemas import Year
from ..tables import registrations
from ..web import base_url, render
from .public import list_log, list_members

router = APIRouter(include_in_schema=False)


@router.get("/")
def home(request: Request):
    with request.app.state.db.tx() as conn:
        coming, _ = rules.split(rules.listing(conn))
        return render(request, "home.html", site=site.load(conn), members=list_members(conn)[:5], log=list_log(conn)[:4], coming=coming[:4])


@router.get("/events")
def events(request: Request):
    with request.app.state.db.tx() as conn:
        coming, past = rules.split(rules.listing(conn))
        return render(request, "events.html", "Events", "Hackathons, workshops, talks and meetups by G.R.I.D at NUST PNEC.", site=site.load(conn), coming=coming, past=past, plan=rules.plan(coming))


@router.get("/hackathons")
def hackathons(request: Request):
    with request.app.state.db.tx() as conn:
        coming, past = rules.split(rules.listing(conn, kind="Hackathon"))
        return render(request, "hackathons.html", "Hackathons", "Upcoming hackathons by G.R.I.D, their tracks and prizes, and who won the last ones.", site=site.load(conn), coming=coming, past=past)


@router.get("/calendar.ics")
def calendar(request: Request):
    with request.app.state.db.tx() as conn:
        return _ics(rules.calendar(rules.listing(conn), base_url(request)), "grid-events.ics")


@router.get("/events/{slug}.ics")
def event_calendar(request: Request, slug: str):
    with request.app.state.db.tx() as conn:
        return _ics(rules.calendar([rules.by_slug(conn, slug)], base_url(request)), f"{slug}.ics")


def _ics(text: str, name: str) -> Response:
    return Response(text, media_type="text/calendar; charset=utf-8", headers={"content-disposition": f'attachment; filename="{name}"'})


@router.get("/events/{slug}")
def event(request: Request, slug: str):
    with request.app.state.db.tx() as conn:
        e = rules.by_slug(conn, slug)
        return render(request, "event.html", e["title"], e["summary"], site=site.load(conn), e=e)


@router.get("/ticket/{code}")
def ticket(request: Request, code: str):
    with request.app.state.db.tx() as conn:
        t = rules.ticket(conn, code)
        e = rules.listing(conn, drafts=True, id=t["event_id"])[0]
        crew = []
        if t["team_name"]:
            same = rows(conn, select(registrations.c.name, registrations.c.teammates).where(registrations.c.event_id == e["id"], registrations.c.team_name == t["team_name"], registrations.c.status != "cancelled").order_by(registrations.c.id))
            crew = [name for r in same for name in (r["name"], *(m["name"] for m in r["teammates"]))]
        ahead = 0
        if t["status"] == "waitlisted":
            ahead = len(rows(conn, select(registrations.c.id).where(registrations.c.event_id == e["id"], registrations.c.status == "waitlisted", registrations.c.id < t["id"])))
        return render(request, "ticket.html", "Your ticket", site=site.load(conn), private=True, t=t, e=e, crew=crew, ahead=ahead, link=f"{base_url(request)}/ticket/{t['code']}")


@router.get("/team")
def team(request: Request):
    with request.app.state.db.tx() as conn:
        return render(request, "team.html", "Team", "The people who run and build G.R.I.D.", site=site.load(conn), members=list_members(conn))


@router.get("/log")
def log(request: Request):
    with request.app.state.db.tx() as conn:
        return render(request, "log.html", "Log", "Everything G.R.I.D has finished, newest first.", site=site.load(conn), log=list_log(conn))


@router.get("/join")
def join(request: Request):
    with request.app.state.db.tx() as conn:
        return render(request, "join.html", "Join", "Apply to join G.R.I.D. Open to every department.", site=site.load(conn), years=get_args(Year))


@router.get("/status")
def status(request: Request):
    with request.app.state.db.tx() as conn:
        return render(request, "status.html", "Application status", "Check on your application to G.R.I.D.", site=site.load(conn))


@router.get("/privacy")
def privacy(request: Request):
    with request.app.state.db.tx() as conn:
        return render(request, "privacy.html", "Your data", "What this website stores about you, who can see it, and how to remove it.", site=site.load(conn))
