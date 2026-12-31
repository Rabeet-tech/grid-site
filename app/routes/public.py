"""Endpoints anyone can call."""

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .. import site
from ..db import add, one, remove, rows
from ..limits import hit, limit
from ..schemas import ApplicationIn, ApplicationLookup, Team
from ..tables import applications, log_entries, members

router = APIRouter(prefix="/api")
ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # no 0/O, 1/I/L or U, so codes survive being read aloud


def code(length: int) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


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


# A whole campus can share one public address, so the per-network limit has to fit a busy
# recruitment day. The per-email limit is what stops one person from hammering the form.
@router.post("/applications", status_code=201, dependencies=[Depends(limit("apply", 40, 600))])
def apply(request: Request, body: ApplicationIn):
    hit(request.app.state.db, f"apply-email:{body.email}", 5, 3600)
    reference = f"GRID-{code(4)}-{code(4)}"
    try:
        with request.app.state.db.tx() as conn:
            current = site.load(conn)
            if not current["applications_open"]:
                raise HTTPException(403, "Applications are closed.")
            if body.department not in current["departments"]:
                raise HTTPException(422, "Pick a department from the list.")
            add(conn, applications, {**body.model_dump(exclude={"consent"}), "reference": reference})
    except IntegrityError:
        raise HTTPException(409, "This email has already applied. Use your reference code to check on it.") from None
    return {"reference": reference, "name": body.name}


def _find_application(conn, body: ApplicationLookup) -> dict:
    row = one(conn, select(applications).where(applications.c.reference == body.reference, applications.c.email == body.email))
    if not row:
        raise HTTPException(404, "No application matches that code and email.")
    return row


@router.post("/applications/status", dependencies=[Depends(limit("status", 30, 600))])
def application_status(request: Request, body: ApplicationLookup):
    with request.app.state.db.tx() as conn:
        row = _find_application(conn, body)
    return {k: row[k] for k in ("reference", "name", "status", "department", "teams", "created_at")}


@router.post("/applications/withdraw", dependencies=[Depends(limit("status", 30, 600))])
def withdraw_application(request: Request, body: ApplicationLookup):
    """Deletes the application and everything in it."""
    with request.app.state.db.tx() as conn:
        remove(conn, applications, _find_application(conn, body)["id"], "Application")
    return {"ok": True}
