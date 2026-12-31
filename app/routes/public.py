"""Endpoints anyone can call."""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .. import site
from ..db import add, rows
from ..limits import limit
from ..schemas import ApplicationIn, Team
from ..tables import applications, log_entries, members

router = APIRouter(prefix="/api")


def member_out(m: dict) -> dict:
    return {k: m[k] for k in ("id", "name", "team", "role", "dept", "links", "photo", "sort")}


def log_out(e: dict) -> dict:
    keys = ("id", "date", "kind", "title", "result_label", "result_url")
    return {**{k: e[k] for k in keys}, "when": f"{e['date']:%b %Y}"}


def list_members(conn, team: str | None = None) -> list[dict]:
    stmt = select(members).order_by(members.c.sort, members.c.id)
    if team:
        stmt = stmt.where(members.c.team == team)
    return [member_out(m) for m in rows(conn, stmt)]


def list_log(conn) -> list[dict]:
    return [log_out(e) for e in rows(conn, select(log_entries).order_by(log_entries.c.date.desc(), log_entries.c.id.desc()))]


@router.get("/health")
def health(request: Request):
    with request.app.state.db.tx() as conn:
        conn.execute(select(1))
    return {"ok": True}


@router.get("/site")
def get_site(request: Request):
    with request.app.state.db.tx() as conn:
        return site.load(conn)


@router.get("/members")
def get_members(request: Request, team: Team | None = None):
    with request.app.state.db.tx() as conn:
        return list_members(conn, team)


@router.get("/log")
def get_log(request: Request):
    with request.app.state.db.tx() as conn:
        return list_log(conn)


@router.post("/applications", status_code=201, dependencies=[Depends(limit("apply", 5, 600))])
def apply(request: Request, body: ApplicationIn):
    try:
        with request.app.state.db.tx() as conn:
            current = site.load(conn)
            if not current["applications_open"]:
                raise HTTPException(403, "Applications are closed.")
            if body.department not in current["departments"]:
                raise HTTPException(422, "Pick a department from the list.")
            add(conn, applications, body.model_dump())
    except IntegrityError:
        raise HTTPException(409, "This email has already applied.") from None
    return {"ok": True}
