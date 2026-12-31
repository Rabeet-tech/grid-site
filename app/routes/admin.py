"""Endpoints for society leads. Every one of them needs the admin token."""

import csv
import io
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from .. import site
from ..auth import Admin, needs, record
from ..db import add, change, get, remove, rows
from ..schemas import ApplicationPatch, ApplicationStatus, LogIn, LogPatch, MemberIn, MemberPatch, SettingsPatch
from ..storage import read_image
from ..tables import activity, applications, log_entries, members
from .public import list_members, log_out, member_out


router = APIRouter(prefix="/api/admin")
Editor = Annotated[Admin, Depends(needs("editor"))]
Lead = Annotated[Admin, Depends(needs("lead"))]
President = Annotated[Admin, Depends(needs("president"))]


# ---------- applications ----------
@router.get("/applications")
def list_applications(request: Request, _: Lead, status: ApplicationStatus | None = None):
    stmt = select(applications).order_by(applications.c.created_at.desc(), applications.c.id.desc())
    if status:
        stmt = stmt.where(applications.c.status == status)
    with request.app.state.db.tx() as conn:
        return rows(conn, stmt)


def safe_cell(value) -> str:
    """Stop spreadsheets from running a cell that starts like a formula."""
    text = "" if value is None else str(value)
    return f"'{text}" if text.lstrip()[:1] in {"=", "+", "-", "@"} or text[:1] in {"\t", "\r"} else text


def csv_response(filename: str, columns: list[str], data: list[dict]) -> Response:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(columns)
    writer.writerows([safe_cell(row.get(c)) for c in columns] for row in data)
    return Response(
        "\ufeff" + out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"content-disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/applications.csv")
def export_applications(request: Request, who: Lead):
    with request.app.state.db.tx() as conn:
        record(conn, who, "Exported applications")
        data = rows(conn, select(applications).order_by(applications.c.id))
    for row in data:
        row["teams"] = ", ".join(row["teams"])
    columns = ["reference", "status", "name", "email", "phone", "reg_no", "department", "year", "teams", "skills", "why", "link", "notes", "reviewed_by", "created_at"]
    return csv_response("applications.csv", columns, data)


@router.patch("/applications/{id_}")
def update_application(request: Request, who: Lead, id_: int, body: ApplicationPatch):
    with request.app.state.db.tx() as conn:
        values = body.model_dump(exclude_unset=True)
        if "status" in values:
            values["reviewed_by"] = who.name
        row = change(conn, applications, id_, values, "Application")
        record(conn, who, f"Set application to {row['status']}" if "status" in values else "Edited notes on application", row["name"])
        return row


@router.delete("/applications/{id_}", status_code=204)
def delete_application(request: Request, who: President, id_: int):
    with request.app.state.db.tx() as conn:
        row = remove(conn, applications, id_, "Application")
        record(conn, who, "Deleted application", row["name"])


# ---------- members ----------
@router.get("/members")
def all_members(request: Request, _: Editor):
    with request.app.state.db.tx() as conn:
        return list_members(conn)


@router.post("/members", status_code=201)
def create_member(request: Request, who: Editor, body: MemberIn):
    with request.app.state.db.tx() as conn:
        record(conn, who, "Added member", body.name)
        return member_out(add(conn, members, body.model_dump()))


@router.patch("/members/{id_}")
def update_member(request: Request, who: Editor, id_: int, body: MemberPatch):
    with request.app.state.db.tx() as conn:
        row = change(conn, members, id_, body.model_dump(exclude_unset=True), "Member")
        record(conn, who, "Edited member", row["name"])
        return member_out(row)


@router.delete("/members/{id_}", status_code=204)
def delete_member(request: Request, who: Editor, id_: int):
    with request.app.state.db.tx() as conn:
        gone = remove(conn, members, id_, "Member")
        record(conn, who, "Removed member", gone["name"])
    request.app.state.storage.delete(gone["photo"])


@router.put("/members/{id_}/photo")
async def set_member_photo(request: Request, _: Editor, id_: int):
    data = await read_image(request)
    return await run_in_threadpool(replace_photo, request, members, id_, data, "Member")


def replace_photo(request: Request, table, id_: int, data: bytes, what: str) -> dict:
    db, storage = request.app.state.db, request.app.state.storage
    with db.tx() as conn:
        old = get(conn, table, id_, what)["photo"]
    photo = storage.save(data)
    try:
        with db.tx() as conn:
            change(conn, table, id_, {"photo": photo}, what)
    except Exception:
        storage.delete(photo)
        raise
    storage.delete(old)
    return {"photo": photo}


# ---------- log ----------
@router.post("/log", status_code=201)
def create_log(request: Request, who: Editor, body: LogIn):
    with request.app.state.db.tx() as conn:
        record(conn, who, "Added log entry", body.title)
        return log_out(add(conn, log_entries, body.model_dump()))


@router.patch("/log/{id_}")
def update_log(request: Request, who: Editor, id_: int, body: LogPatch):
    with request.app.state.db.tx() as conn:
        row = change(conn, log_entries, id_, body.model_dump(exclude_unset=True), "Log entry")
        record(conn, who, "Edited log entry", row["title"])
        return log_out(row)


@router.delete("/log/{id_}", status_code=204)
def delete_log(request: Request, who: Editor, id_: int):
    with request.app.state.db.tx() as conn:
        row = remove(conn, log_entries, id_, "Log entry")
        record(conn, who, "Deleted log entry", row["title"])


# ---------- settings ----------
@router.get("/settings")
def get_settings(request: Request, _: Editor):
    with request.app.state.db.tx() as conn:
        return site.load(conn)


@router.patch("/settings")
def patch_settings(request: Request, who: President, body: SettingsPatch):
    values = body.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(400, "Nothing to change.")
    with request.app.state.db.tx() as conn:
        record(conn, who, "Changed settings", ", ".join(values))
        return site.save(conn, values)


# ---------- activity ----------
@router.get("/activity")
def get_activity(request: Request, _: President, before: int | None = None):
    stmt = select(activity).order_by(activity.c.id.desc()).limit(100)
    if before:
        stmt = stmt.where(activity.c.id < before)
    with request.app.state.db.tx() as conn:
        return rows(conn, stmt)
