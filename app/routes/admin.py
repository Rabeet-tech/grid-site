"""Endpoints for society leads. Every one of them needs the admin token."""

import csv
import io
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from .. import limits, site
from ..config import admin_token
from ..db import add, change, get, remove, rows
from ..schemas import ApplicationPatch, LogIn, LogPatch, MemberIn, MemberPatch, SettingsPatch
from ..storage import read_image
from ..tables import applications, log_entries, members
from .public import list_members, log_out, member_out


def require_admin(request: Request) -> None:
    expected = admin_token()
    if not expected:
        raise HTTPException(503, "Admin access is off. Set ADMIN_TOKEN (16 characters or more).")
    db, bucket = request.app.state.db, f"admin-fail:{limits.visitor(request)}"
    limits.check(db, bucket, 10, 900)
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(given.strip().encode(), expected.encode()):
        with_failure_counted(db, bucket)
        raise HTTPException(401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})


def with_failure_counted(db, bucket: str) -> None:
    limits.hit(db, bucket, 1_000_000, 900)


router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])


# ---------- applications ----------
@router.get("/applications")
def list_applications(request: Request, status: Literal["new", "accepted", "waitlist", "rejected"] | None = None):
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
def export_applications(request: Request):
    with request.app.state.db.tx() as conn:
        data = rows(conn, select(applications).order_by(applications.c.id))
    return csv_response("applications.csv", ["id", "name", "email", "department", "status", "created_at"], data)


@router.patch("/applications/{id_}")
def update_application(request: Request, id_: int, body: ApplicationPatch):
    with request.app.state.db.tx() as conn:
        return change(conn, applications, id_, body.model_dump(), "Application")


@router.delete("/applications/{id_}", status_code=204)
def delete_application(request: Request, id_: int):
    with request.app.state.db.tx() as conn:
        remove(conn, applications, id_, "Application")


# ---------- members ----------
@router.get("/members")
def all_members(request: Request):
    with request.app.state.db.tx() as conn:
        return list_members(conn)


@router.post("/members", status_code=201)
def create_member(request: Request, body: MemberIn):
    with request.app.state.db.tx() as conn:
        return member_out(add(conn, members, body.model_dump()))


@router.patch("/members/{id_}")
def update_member(request: Request, id_: int, body: MemberPatch):
    with request.app.state.db.tx() as conn:
        return member_out(change(conn, members, id_, body.model_dump(exclude_unset=True), "Member"))


@router.delete("/members/{id_}", status_code=204)
def delete_member(request: Request, id_: int):
    with request.app.state.db.tx() as conn:
        gone = remove(conn, members, id_, "Member")
    request.app.state.storage.delete(gone["photo"])


@router.put("/members/{id_}/photo")
async def set_member_photo(request: Request, id_: int):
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
def create_log(request: Request, body: LogIn):
    with request.app.state.db.tx() as conn:
        return log_out(add(conn, log_entries, body.model_dump()))


@router.patch("/log/{id_}")
def update_log(request: Request, id_: int, body: LogPatch):
    with request.app.state.db.tx() as conn:
        return log_out(change(conn, log_entries, id_, body.model_dump(exclude_unset=True), "Log entry"))


@router.delete("/log/{id_}", status_code=204)
def delete_log(request: Request, id_: int):
    with request.app.state.db.tx() as conn:
        remove(conn, log_entries, id_, "Log entry")


# ---------- settings ----------
@router.get("/settings")
def get_settings(request: Request):
    with request.app.state.db.tx() as conn:
        return site.load(conn)


@router.patch("/settings")
def patch_settings(request: Request, body: SettingsPatch):
    values = body.model_dump(exclude_unset=True)
    if not values:
        raise HTTPException(400, "Nothing to change.")
    with request.app.state.db.tx() as conn:
        return site.save(conn, values)
