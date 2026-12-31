"""Events: the public API, tickets, and what leads need to run one."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, update
from starlette.concurrency import run_in_threadpool

from .. import events as rules
from ..auth import Admin, needs, record
from ..db import add, change, get, remove, rows
from ..limits import hit, limit
from ..schemas import CheckIn, EventIn, EventPatch, MatchIn, RegistrationIn, RegistrationPatch
from ..storage import read_image
from ..tables import events, now, registrations
from .admin import csv_response, replace_photo

router = APIRouter(prefix="/api")
Editor = Annotated[Admin, Depends(needs("editor"))]
Lead = Annotated[Admin, Depends(needs("lead"))]


def event_out(e: dict) -> dict:
    return {k: v for k, v in e.items() if k not in {"start", "end"}}


# ---------- public ----------
@router.get("/events")
def list_events(request: Request):
    with request.app.state.db.tx() as conn:
        return [event_out(e) for e in rules.listing(conn)]


@router.post("/events/{slug}/register", status_code=201, dependencies=[Depends(limit("register", 60, 600))])
def register(request: Request, slug: str, body: RegistrationIn):
    hit(request.app.state.db, f"register-email:{body.email}", 10, 3600)
    with request.app.state.db.tx() as conn:
        event = rules.by_slug(conn, slug)
        row = rules.register(conn, event["id"], body.model_dump(exclude={"consent"}))
    return {"code": row["code"], "status": row["status"]}


@router.post("/tickets/{code}/cancel", dependencies=[Depends(limit("ticket", 30, 600))])
def cancel_ticket(request: Request, code: str):
    with request.app.state.db.tx() as conn:
        rules.cancel(conn, code)
    return {"ok": True}


# ---------- running events ----------
def _check(event: dict) -> None:
    if event["team_max"] < event["team_min"]:
        raise HTTPException(422, "The largest team size can't be below the smallest.")
    if event["ends_at"] <= event["starts_at"]:
        raise HTTPException(422, "The event has to end after it starts.")
    if event["closes_at"] and event["closes_at"] > event["ends_at"]:
        raise HTTPException(422, "Registration has to close before the event ends.")


@router.get("/admin/events")
def all_events(request: Request, _: Editor):
    with request.app.state.db.tx() as conn:
        return [event_out(e) for e in reversed(rules.listing(conn, drafts=True))]


@router.post("/admin/events", status_code=201)
def create_event(request: Request, who: Editor, body: EventIn):
    values = body.model_dump()
    _check(values)
    with request.app.state.db.tx() as conn:
        row = add(conn, events, {**values, "slug": rules.slug_for(conn, body.title)})
        record(conn, who, "Added event", body.title)
        return event_out(rules.describe(row, 0))


@router.patch("/admin/events/{id_}")
def update_event(request: Request, who: Editor, id_: int, body: EventPatch):
    values = body.model_dump(exclude_unset=True)
    with request.app.state.db.tx() as conn:
        _check({**rules.lock(conn, id_), **values})
        row = change(conn, events, id_, values, "Event")
        rules.fill_seats(conn, row)
        record(conn, who, "Edited event", row["title"])
        return event_out(rules.listing(conn, drafts=True, id=id_)[0])


@router.delete("/admin/events/{id_}", status_code=204)
def delete_event(request: Request, who: Lead, id_: int):
    with request.app.state.db.tx() as conn:
        gone = remove(conn, events, id_, "Event")
        record(conn, who, "Deleted event and its registrations", gone["title"])
    request.app.state.storage.delete(gone["photo"])


@router.put("/admin/events/{id_}/photo")
async def set_event_photo(request: Request, _: Editor, id_: int):
    data = await read_image(request)
    return await run_in_threadpool(replace_photo, request, events, id_, data, "Event")


@router.get("/admin/events/{id_}/registrations")
def list_registrations(request: Request, _: Lead, id_: int):
    with request.app.state.db.tx() as conn:
        get(conn, events, id_, "Event")
        return rows(conn, select(registrations).where(registrations.c.event_id == id_).order_by(registrations.c.id))


@router.get("/admin/events/{id_}/registrations.csv")
def export_registrations(request: Request, who: Lead, id_: int):
    with request.app.state.db.tx() as conn:
        event = get(conn, events, id_, "Event")
        data = rows(conn, select(registrations).where(registrations.c.event_id == id_).order_by(registrations.c.id))
        record(conn, who, "Exported registrations", event["title"])
    for row in data:
        row["teammates"] = "; ".join(f"{m['name']} ({m['reg_no']})" for m in row["teammates"])
    columns = ["code", "status", "name", "email", "phone", "reg_no", "department", "team_name", "teammates", "track", "needs_team", "checked_in_at", "created_at"]
    return csv_response(f"{event['slug']}.csv", columns, data)


@router.post("/admin/events/{id_}/match")
def match_team(request: Request, who: Lead, id_: int, body: MatchIn):
    """Put people who asked for a team together. Each keeps their own ticket."""
    with request.app.state.db.tx() as conn:
        event = rules.lock(conn, id_)
        waiting = select(registrations).where(
            registrations.c.event_id == id_, registrations.c.id.in_(body.registrations), registrations.c.needs_team, registrations.c.status != "cancelled",
        )
        if len(rows(conn, waiting)) != len(body.registrations):
            raise HTTPException(409, "Someone in that list has cancelled or already has a team. Reload and try again.")
        if len(body.registrations) > event["team_max"]:
            raise HTTPException(422, f"Teams can have at most {event['team_max']} people.")
        names = rows(conn, select(registrations.c.team_name).where(registrations.c.event_id == id_))
        if body.team_name.casefold() in {n["team_name"].casefold() for n in names}:
            raise HTTPException(409, "Another team already has that name.")
        conn.execute(update(registrations).where(registrations.c.id.in_(body.registrations)).values(team_name=body.team_name, needs_team=False))
        record(conn, who, "Matched a team", f"{body.team_name}, {event['title']}")
    return {"ok": True}


@router.patch("/admin/registrations/{id_}")
def update_registration(request: Request, who: Lead, id_: int, body: RegistrationPatch):
    """Leads can move people by hand, which may go over capacity on purpose."""
    with request.app.state.db.tx() as conn:
        event = rules.lock(conn, get(conn, registrations, id_, "Registration")["event_id"])
        row = change(conn, registrations, id_, body.model_dump(exclude_unset=True), "Registration")
        if row["status"] == "cancelled":
            rules.fill_seats(conn, event)
        record(conn, who, f"Set registration to {row['status']}", f"{row['name']}, {event['title']}")
        return row


@router.post("/admin/checkin")
def check_in(request: Request, who: Lead, body: CheckIn):
    """Takes a ticket code or the whole link a phone camera reads from the QR code."""
    with request.app.state.db.tx() as conn:
        found = rules.ticket(conn, body.code.rstrip("/").rsplit("/", 1)[-1])
        event = rules.lock(conn, found["event_id"])
        row = rules.ticket(conn, found["code"])
        if body.event_id and body.event_id != event["id"]:
            raise HTTPException(409, f"This ticket is for {event['title']}.")
        if row["status"] != "confirmed":
            raise HTTPException(409, f"{row['name']} is {row['status']}, not confirmed.")
        if row["checked_in_at"]:
            raise HTTPException(409, f"{row['name']} already checked in at {row['checked_in_at'].astimezone(rules.PKT):%H:%M}.")
        row = change(conn, registrations, row["id"], {"checked_in_at": now()})
        record(conn, who, "Checked in", f"{row['name']}, {event['title']}")
        return {"name": row["name"], "event": event["title"], "department": row["department"], "team": row["team_name"], "people": 1 + len(row["teammates"]), "id": row["id"]}


@router.delete("/admin/registrations/{id_}/checkin", status_code=204)
def undo_check_in(request: Request, who: Lead, id_: int):
    with request.app.state.db.tx() as conn:
        row = change(conn, registrations, id_, {"checked_in_at": None}, "Registration")
        record(conn, who, "Undid check-in", row["name"])
