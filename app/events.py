"""Rules for events: what phase one is in, who gets a seat, and calendar files."""

import re
import unicodedata
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import Connection, func, select, update

from . import codes
from .db import Row, add, change, one, rows
from .tables import events, now, registrations

PKT = timezone(timedelta(hours=5), "PKT")  # Pakistan has no daylight saving


def slug_for(conn: Connection, title: str) -> str:
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60].strip("-") or "event"
    slug, n = base, 2
    while one(conn, select(events.c.id).where(events.c.slug == slug)):
        slug, n = f"{base}-{n}", n + 1
    return slug


def _taken(conn: Connection, event_id: int) -> int:
    return conn.execute(
        select(func.count()).select_from(registrations).where(registrations.c.event_id == event_id, registrations.c.status == "confirmed")
    ).scalar_one()


def describe(event: Row, taken: int, moment: datetime | None = None) -> Row:
    """Add everything a page needs to know about where this event stands right now."""
    moment = moment or now()
    phase = "past" if event["ends_at"] <= moment else "live" if event["starts_at"] <= moment else "upcoming"
    left = None if event["capacity"] is None else max(0, event["capacity"] - taken)
    closes = event["closes_at"] or event["ends_at"]
    if not event["registration"]:
        entry = "none"
    elif phase == "past" or closes <= moment:
        entry = "closed"
    else:
        entry = "waitlist" if left == 0 else "open"
    start, end = event["starts_at"].astimezone(PKT), event["ends_at"].astimezone(PKT)
    return {**event, "phase": phase, "entry": entry, "taken": taken, "left": left, "start": start, "end": end, "when": _when(start, end)}


def _when(start: datetime, end: datetime) -> str:
    clock = lambda d: f"{d:%I:%M %p}".lstrip("0").replace(":00", "")
    if start.date() == end.date():
        return f"{start:%A} {start.day} {start:%B}, {clock(start)} to {clock(end)}"
    return f"{start:%a} {start.day} {start:%b}, {clock(start)} to {end:%a} {end.day} {end:%b}, {clock(end)}"


def listing(conn: Connection, drafts: bool = False, **where) -> list[Row]:
    counts = (
        select(registrations.c.event_id, func.count().label("taken"))
        .where(registrations.c.status == "confirmed").group_by(registrations.c.event_id).subquery()
    )
    stmt = select(events, func.coalesce(counts.c.taken, 0).label("taken")).outerjoin(counts, counts.c.event_id == events.c.id)
    if not drafts:
        stmt = stmt.where(events.c.published)
    for key, value in where.items():
        stmt = stmt.where(events.c[key] == value)
    moment = now()
    return [describe(e, e["taken"], moment) for e in rows(conn, stmt.order_by(events.c.starts_at))]


def split(found: list[Row]) -> tuple[list[Row], list[Row]]:
    """(live and upcoming, soonest first) and (past, newest first)."""
    return [e for e in found if e["phase"] != "past"], [e for e in reversed(found) if e["phase"] == "past"]


def by_slug(conn: Connection, slug: str) -> Row:
    found = listing(conn, slug=slug)
    if not found:
        raise HTTPException(404, "Event not found.")
    return found[0]


# ---------- seats ----------
def lock(conn: Connection, event_id: int) -> Row:
    """Hold this event until the transaction ends, so two people can't take the last seat.

    An update takes the row lock on Postgres and the write lock on SQLite.
    """
    row = conn.execute(update(events).where(events.c.id == event_id).values(id=events.c.id).returning(events)).mappings().first()
    if not row:
        raise HTTPException(404, "Event not found.")
    return dict(row)


def register(conn: Connection, event_id: int, person: Row) -> Row:
    event = lock(conn, event_id)
    state = describe(event, _taken(conn, event_id))
    if not event["published"] or state["entry"] in {"none", "closed"}:
        raise HTTPException(403, "Registration is closed for this event.")
    before = one(conn, select(registrations).where(registrations.c.event_id == event_id, registrations.c.email == person["email"]))
    if before and before["status"] != "cancelled":
        raise HTTPException(409, "This email is already registered. Use the ticket link you were given.")
    person = _check_team(conn, event, person)
    values = {**person, "event_id": event_id, "code": codes.ticket(), "status": "waitlisted" if state["entry"] == "waitlist" else "confirmed", "created_at": now()}
    if before:
        # Someone who cancelled goes to the back of the line, not back to their old place.
        conn.execute(registrations.delete().where(registrations.c.id == before["id"]))
    return add(conn, registrations, values)


def _check_team(conn: Connection, event: Row, person: Row) -> Row:
    """Team rules for team events; for everything else, drop any team details."""
    person = {**person, "teammates": list(person.get("teammates") or [])}
    if event["team_max"] == 1:
        return {**person, "team_name": "", "teammates": [], "track": "", "needs_team": False}
    if event["tracks"] and person.get("track") not in {t["name"] for t in event["tracks"]}:
        raise HTTPException(422, "Pick a track from the list.")
    if person.get("needs_team"):
        person.update(team_name="", teammates=[])
    else:
        size = 1 + len(person["teammates"])
        if not event["team_min"] <= size <= event["team_max"]:
            sizes = str(event["team_min"]) if event["team_min"] == event["team_max"] else f"{event['team_min']} to {event['team_max']}"
            raise HTTPException(422, f"Teams need {sizes} people including you. You entered {size}.")
        if len(person.get("team_name", "")) < 2:
            raise HTTPException(422, "Give your team a name.")
    ids = [person["reg_no"].upper(), *(m["reg_no"].upper() for m in person["teammates"])]
    if len(set(ids)) < len(ids):
        raise HTTPException(422, "Each person needs their own CMS ID.")
    others = rows(conn, select(registrations).where(
        registrations.c.event_id == event["id"], registrations.c.status != "cancelled", registrations.c.email != person["email"],
    ))
    taken = {r["reg_no"].upper() for r in others} | {m["reg_no"].upper() for r in others for m in r["teammates"]}
    if clash := taken.intersection(ids):
        raise HTTPException(409, f"CMS ID {min(clash)} is already registered for this event.")
    if person.get("team_name") and person["team_name"].casefold() in {r["team_name"].casefold() for r in others}:
        raise HTTPException(409, "Another team already has that name.")
    return person


def fill_seats(conn: Connection, event: Row) -> int:
    """Give free seats to the waitlist, first come first served. Call with the event locked."""
    waiting = select(registrations.c.id).where(registrations.c.event_id == event["id"], registrations.c.status == "waitlisted").order_by(registrations.c.id)
    if event["capacity"] is not None:
        free = event["capacity"] - _taken(conn, event["id"])
        if free <= 0:
            return 0
        waiting = waiting.limit(free)
    ids = list(conn.execute(waiting).scalars())
    if ids:
        conn.execute(update(registrations).where(registrations.c.id.in_(ids)).values(status="confirmed"))
    return len(ids)


def ticket(conn: Connection, code: str) -> Row:
    row = one(conn, select(registrations).where(registrations.c.code == code.strip().upper()))
    if not row:
        raise HTTPException(404, "No ticket has that code.")
    return row


def cancel(conn: Connection, code: str) -> None:
    found = ticket(conn, code)
    event = lock(conn, found["event_id"])
    current = ticket(conn, code)
    if current["status"] == "cancelled":
        return
    if current["checked_in_at"] or event["ends_at"] <= now():
        raise HTTPException(409, "This ticket has already been used or the event is over.")
    change(conn, registrations, current["id"], {"status": "cancelled"})
    fill_seats(conn, event)


# ---------- the plan: twelve weeks as a drawing ----------
def plan(upcoming: list[Row], weeks: int = 12) -> Row | None:
    today = now().astimezone(PKT).replace(hour=0, minute=0, second=0, microsecond=0)
    monday = today - timedelta(days=today.weekday())
    span = weeks * 7
    lanes: list[float] = []
    bars = []
    for e in upcoming:
        start = (e["start"] - monday).total_seconds() / 86400
        end = (e["end"] - monday).total_seconds() / 86400
        if start >= span:
            continue
        left, width = max(0.0, start) / span * 100, max(1.2, (end - max(0.0, start)) / span * 100)
        room = left + max(width, 24)  # keep space for the name beside the bar
        lane = next((i for i, used in enumerate(lanes) if used <= left), len(lanes))
        lanes[lane:lane + 1] = [room]
        bars.append({"event": e, "left": round(left, 2), "width": round(min(width, 100 - left), 2), "lane": lane, "flip": left > 74})
    if not bars:
        return None
    marks = [monday + timedelta(weeks=i) for i in range(weeks)]
    return {"bars": bars, "lanes": len(lanes), "weeks": marks, "today": round((today - monday).days / span * 100, 2)}


# ---------- calendar files ----------
def _ics_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Calendar lines may be 75 bytes at most; longer ones continue after a space."""
    out, raw = [], line.encode()
    while len(raw) > 73:
        cut = 73
        while raw[cut] & 0xC0 == 0x80:
            cut -= 1
        out.append(raw[:cut])
        raw = b" " + raw[cut:]
    return b"\r\n".join([*out, raw]).decode()


def calendar(found: list[Row], base: str) -> str:
    stamp = lambda d: f"{d.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//G.R.I.D//Events//EN", "CALSCALE:GREGORIAN", "X-WR-CALNAME:G.R.I.D events"]
    for e in found:
        lines += [
            "BEGIN:VEVENT", f"UID:event-{e['id']}@grid-pnec", f"DTSTAMP:{stamp(e['created_at'])}", f"DTSTART:{stamp(e['starts_at'])}", f"DTEND:{stamp(e['ends_at'])}",
            f"SUMMARY:{_ics_text(e['title'])}", f"LOCATION:{_ics_text(e['venue'])}", f"DESCRIPTION:{_ics_text(e['summary'])}", f"URL:{base}/events/{e['slug']}", "END:VEVENT",
        ]
    return "\r\n".join(_fold(line) for line in [*lines, "END:VCALENDAR"]) + "\r\n"
