"""Signing in, first-time setup, and managing who has admin access."""

import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

from ..auth import (
    Admin,
    check_owner_token,
    close_all_sessions,
    close_session,
    hash_password,
    needs,
    open_session,
    record,
    sign_in,
    signed_in,
    verify_password,
)
from ..config import admin_token
from ..db import add, change, get, one, remove, rows
from ..schemas import AccountIn, AccountPatch, LoginIn, PasswordChange, SetupIn
from ..tables import admins, now

router = APIRouter(prefix="/api")
President = Annotated[Admin, Depends(needs("president"))]
Me = Annotated[Admin, Depends(signed_in)]


def _me(admin: dict | Admin, csrf: str = "") -> dict:
    a = admin if isinstance(admin, dict) else admin.__dict__
    return {**{k: a[k] for k in ("id", "name", "email", "role", "must_change")}, "csrf": csrf or a.get("csrf", "")}


# ---------- setup ----------
@router.get("/auth/setup")
def setup_state(request: Request):
    """What still has to be done before the first sign-in."""
    if not request.app.state.db.ready:
        return {"step": "database"}
    if not admin_token():
        return {"step": "token"}
    try:
        with request.app.state.db.tx() as conn:
            count = conn.execute(select(func.count()).select_from(admins)).scalar_one()
    except ProgrammingError:
        return {"step": "account"}  # tables are created together with the first account
    except OperationalError:
        return {"step": "database"}
    return {"step": "done" if count else "account"}


@router.post("/auth/setup")
def setup(request: Request, response: Response, body: SetupIn):
    """Create the tables and the first president, or reset an existing admin's password.

    Both need the owner token from the environment, so only whoever runs the deployment can do this.
    """
    db = request.app.state.db
    if db.ready and not db.is_sqlite:
        # The attempt limiter needs its table, so the very first call has to create it before counting.
        try:
            check_owner_token(request, body.token)
        except ProgrammingError:
            if not secrets.compare_digest(body.token.encode(), (admin_token() or secrets.token_hex()).encode()):
                raise HTTPException(401, "That owner token is not right.") from None
        db.migrate()
    else:
        check_owner_token(request, body.token)
    with db.tx() as conn:
        existing = one(conn, select(admins).where(admins.c.email == body.email))
        anyone = conn.execute(select(func.count()).select_from(admins)).scalar_one()
        secret = {"password_hash": hash_password(body.password), "must_change": False, "active": True, "last_login": now()}
        if existing:
            close_all_sessions(conn, existing["id"])
            row = change(conn, admins, existing["id"], secret)
            action = "Reset a password with the owner token"
        elif anyone:
            raise HTTPException(409, "Setup is finished. Ask the president for an account, or use an existing admin's email to reset it.")
        else:
            row = add(conn, admins, {"name": body.name, "email": body.email, "role": "president", **secret})
            action = "Created the first account"
        record(conn, Admin(None, "Owner token", "", "president"), action, row["email"])
        open_session(request, response, conn, row["id"])
    return {"ok": True}


# ---------- session ----------
@router.post("/auth/login")
def login(request: Request, response: Response, body: LoginIn):
    found = sign_in(request, body.email, body.password)
    with request.app.state.db.tx() as conn:
        conn.execute(update(admins).where(admins.c.id == found["id"]).values(last_login=now()))
        open_session(request, response, conn, found["id"])
    return {"ok": True}


@router.get("/auth/me")
def me(admin: Me):
    return _me(admin)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, admin: Me):
    with request.app.state.db.tx() as conn:
        close_session(request, response, conn, admin)


@router.post("/auth/password")
def change_password(request: Request, admin: Me, body: PasswordChange):
    if admin.id is None:
        raise HTTPException(400, "The owner token has no password.")
    with request.app.state.db.tx() as conn:
        row = get(conn, admins, admin.id)
    if not verify_password(body.current, row["password_hash"]):
        raise HTTPException(422, "Your current password is not right.")
    if body.new == body.current:
        raise HTTPException(422, "Pick a password you haven't used here.")
    with request.app.state.db.tx() as conn:
        change(conn, admins, admin.id, {"password_hash": hash_password(body.new), "must_change": False})
        close_all_sessions(conn, admin.id, keep=admin.session)
        record(conn, admin, "Changed their password")
    return {"ok": True}


# ---------- accounts ----------
def _account_out(row: dict) -> dict:
    return {k: row[k] for k in ("id", "name", "email", "role", "active", "must_change", "last_login", "created_at")}


def _temporary_password() -> str:
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(5)) for _ in range(4))


def _keep_one_president(conn) -> None:
    left = conn.execute(select(func.count()).select_from(admins).where(admins.c.role == "president", admins.c.active)).scalar_one()
    if not left:
        raise HTTPException(409, "There has to be at least one active president.")


def _lock_accounts(conn) -> None:
    """Serialise account changes, so two presidents can't demote each other at the same moment."""
    conn.execute(update(admins).values(role=admins.c.role))


@router.get("/admin/accounts")
def list_accounts(request: Request, _: President):
    with request.app.state.db.tx() as conn:
        return [_account_out(r) for r in rows(conn, select(admins).order_by(admins.c.id))]


@router.post("/admin/accounts", status_code=201)
def create_account(request: Request, who: President, body: AccountIn):
    password = _temporary_password()
    try:
        with request.app.state.db.tx() as conn:
            row = add(conn, admins, {**body.model_dump(), "password_hash": hash_password(password), "must_change": True})
            record(conn, who, f"Added {body.role} account", body.email)
    except IntegrityError:
        raise HTTPException(409, "That email already has an account.") from None
    return {**_account_out(row), "temporary_password": password}


@router.patch("/admin/accounts/{id_}")
def update_account(request: Request, who: President, id_: int, body: AccountPatch):
    with request.app.state.db.tx() as conn:
        _lock_accounts(conn)
        row = change(conn, admins, id_, body.model_dump(exclude_unset=True), "Account")
        _keep_one_president(conn)
        if body.role is not None or body.active is not None:
            close_all_sessions(conn, id_, keep=who.session)
        record(conn, who, "Changed account", f"{row['email']} ({row['role']}{'' if row['active'] else ', off'})")
        return _account_out(row)


@router.post("/admin/accounts/{id_}/reset")
def reset_account(request: Request, who: President, id_: int):
    password = _temporary_password()
    with request.app.state.db.tx() as conn:
        row = change(conn, admins, id_, {"password_hash": hash_password(password), "must_change": True}, "Account")
        close_all_sessions(conn, id_)
        record(conn, who, "Reset password for", row["email"])
    return {"temporary_password": password}


@router.delete("/admin/accounts/{id_}", status_code=204)
def delete_account(request: Request, who: President, id_: int):
    with request.app.state.db.tx() as conn:
        _lock_accounts(conn)
        close_all_sessions(conn, id_)
        row = remove(conn, admins, id_, "Account")
        _keep_one_president(conn)
        record(conn, who, "Deleted account", row["email"])
