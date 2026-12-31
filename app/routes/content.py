"""Projects, announcements, questions and answers, and the contact inbox."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from sqlalchemy import Table, or_, select
from starlette.concurrency import run_in_threadpool

from ..auth import Admin, needs, record
from ..db import add, change, remove, rows
from ..limits import hit, limit
from ..schemas import AnnouncementIn, AnnouncementPatch, FaqIn, FaqPatch, MessageIn, MessagePatch, ProjectIn, ProjectPatch
from ..storage import read_image
from ..tables import announcements, faqs, messages, now, projects
from .admin import replace_photo

router = APIRouter(prefix="/api")
Editor = Annotated[Admin, Depends(needs("editor"))]
Lead = Annotated[Admin, Depends(needs("lead"))]


# ---------- what the public sees ----------
def list_projects(conn) -> list[dict]:
    return rows(conn, select(projects).where(projects.c.published).order_by(projects.c.sort, projects.c.id.desc()))


def list_announcements(conn) -> list[dict]:
    current = or_(announcements.c.expires_at.is_(None), announcements.c.expires_at > now())
    return rows(conn, select(announcements).where(announcements.c.published, current).order_by(announcements.c.pinned.desc(), announcements.c.id.desc()).limit(100))


def list_faqs(conn) -> list[dict]:
    return rows(conn, select(faqs).order_by(faqs.c.sort, faqs.c.id))


@router.get("/projects")
def get_projects(request: Request):
    with request.app.state.db.tx() as conn:
        return list_projects(conn)


@router.get("/announcements")
def get_announcements(request: Request):
    with request.app.state.db.tx() as conn:
        return list_announcements(conn)


@router.get("/faqs")
def get_faqs(request: Request):
    with request.app.state.db.tx() as conn:
        return list_faqs(conn)


@router.post("/contact", status_code=201, dependencies=[Depends(limit("contact", 20, 600))])
def contact(request: Request, body: MessageIn):
    hit(request.app.state.db, f"contact-email:{body.email}", 5, 3600)
    with request.app.state.db.tx() as conn:
        add(conn, messages, body.model_dump())
    return {"ok": True}


# ---------- editing: the same four routes for each kind of content ----------
def editable(path: str, table: Table, create: type, patch: type, what: str, label: str) -> None:
    order = [table.c.sort, table.c.id] if "sort" in table.c else [table.c.id.desc()]

    @router.get(f"/admin/{path}", name=f"list_{path}")
    def list_all(request: Request, _: Editor):
        with request.app.state.db.tx() as conn:
            return rows(conn, select(table).order_by(*order))

    @router.post(f"/admin/{path}", status_code=201, name=f"create_{path}")
    def create_one(request: Request, who: Editor, body: create):
        with request.app.state.db.tx() as conn:
            row = add(conn, table, body.model_dump())
            record(conn, who, f"Added {what}", row[label])
            return row

    @router.patch(f"/admin/{path}/{{id_}}", name=f"update_{path}")
    def update_one(request: Request, who: Editor, id_: int, body: patch):
        with request.app.state.db.tx() as conn:
            row = change(conn, table, id_, body.model_dump(exclude_unset=True), what.capitalize())
            record(conn, who, f"Edited {what}", row[label])
            return row

    @router.delete(f"/admin/{path}/{{id_}}", status_code=204, name=f"delete_{path}")
    def delete_one(request: Request, who: Editor, id_: int):
        with request.app.state.db.tx() as conn:
            row = remove(conn, table, id_, what.capitalize())
            record(conn, who, f"Deleted {what}", row[label])
        if row.get("photo"):
            request.app.state.storage.delete(row["photo"])


editable("projects", projects, ProjectIn, ProjectPatch, "project", "title")
editable("announcements", announcements, AnnouncementIn, AnnouncementPatch, "announcement", "title")
editable("faqs", faqs, FaqIn, FaqPatch, "question", "question")


@router.put("/admin/projects/{id_}/photo")
async def set_project_photo(request: Request, _: Editor, id_: int):
    data = await read_image(request)
    return await run_in_threadpool(replace_photo, request, projects, id_, data, "Project")


# ---------- inbox ----------
@router.get("/admin/messages")
def list_messages(request: Request, _: Lead, status: Literal["new", "done"] | None = None):
    stmt = select(messages).order_by(messages.c.id.desc()).limit(500)
    if status:
        stmt = stmt.where(messages.c.status == status)
    with request.app.state.db.tx() as conn:
        return rows(conn, stmt)


@router.patch("/admin/messages/{id_}")
def update_message(request: Request, who: Lead, id_: int, body: MessagePatch):
    with request.app.state.db.tx() as conn:
        row = change(conn, messages, id_, body.model_dump(), "Message")
        record(conn, who, f"Marked message as {row['status']}", row["name"])
        return row


@router.delete("/admin/messages/{id_}", status_code=204)
def delete_message(request: Request, who: Lead, id_: int):
    with request.app.state.db.tx() as conn:
        record(conn, who, "Deleted message", remove(conn, messages, id_, "Message")["name"])
