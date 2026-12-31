"""The public website."""

from typing import get_args

from fastapi import APIRouter, Request

from .. import site
from ..schemas import Year
from ..web import render
from .public import list_log, list_members

router = APIRouter(include_in_schema=False)


@router.get("/")
def home(request: Request):
    with request.app.state.db.tx() as conn:
        return render(request, "home.html", site=site.load(conn), members=list_members(conn)[:5], log=list_log(conn)[:4])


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
