"""Admin accounts: passwords, sessions, roles and the activity record."""

import base64
import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import Connection, delete, select, update

from . import limits
from .config import admin_token
from .db import add, one
from .tables import activity, admin_sessions, admins, now

ROLES = {"editor": 1, "lead": 2, "president": 3}
SESSION_DAYS = 7
IDLE_HOURS = 24
SCRYPT = {"n": 2**15, "r": 8, "p": 3}  # OWASP's 32 MB setting


@dataclass(frozen=True)
class Admin:
    id: int | None
    name: str
    email: str
    role: str
    must_change: bool = False
    csrf: str = ""
    session: str = ""


# ---------- passwords ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, maxmem=2**26, dklen=32, **SCRYPT)
    parts = [str(SCRYPT["n"]), str(SCRYPT["r"]), str(SCRYPT["p"]), base64.b64encode(salt).decode(), base64.b64encode(key).decode()]
    return "scrypt$" + "$".join(parts)


def verify_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, key = stored.split("$")
    given = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), maxmem=2**26, dklen=32)
    return secrets.compare_digest(given, base64.b64decode(key))


_NOBODY = hash_password(secrets.token_hex(16))


# ---------- sessions ----------
def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _is_https(request: Request) -> bool:
    if request.app.state.config.trust_proxy:
        return request.headers.get("x-forwarded-proto", "https").split(",")[0].strip() == "https"
    return request.url.scheme == "https"


def _cookie_name(request: Request) -> str:
    # The __Host- prefix makes browsers refuse the cookie unless it is Secure and locked to this exact host.
    return "__Host-grid_session" if _is_https(request) else "grid_session"


def open_session(request: Request, response: Response, conn: Connection, admin_id: int) -> None:
    token = secrets.token_urlsafe(32)
    moment = now()
    conn.execute(delete(admin_sessions).where(admin_sessions.c.expires_at < moment))
    add(conn, admin_sessions, {
        "token_hash": _digest(token),
        "admin_id": admin_id,
        "csrf": secrets.token_urlsafe(24),
        "device": request.headers.get("user-agent", "")[:200],
        "last_seen": moment,
        "expires_at": moment + timedelta(days=SESSION_DAYS),
    })
    response.set_cookie(
        _cookie_name(request), token, max_age=SESSION_DAYS * 86400, path="/",
        httponly=True, samesite="strict", secure=_is_https(request),
    )


def close_session(request: Request, response: Response, conn: Connection, admin: Admin) -> None:
    conn.execute(delete(admin_sessions).where(admin_sessions.c.token_hash == admin.session))
    response.delete_cookie(_cookie_name(request), path="/", httponly=True, samesite="strict", secure=_is_https(request))


def close_all_sessions(conn: Connection, admin_id: int, keep: str = "") -> None:
    conn.execute(delete(admin_sessions).where(admin_sessions.c.admin_id == admin_id, admin_sessions.c.token_hash != keep))


# ---------- who is asking ----------
def _from_token(request: Request, header: str) -> Admin:
    """The owner token, for scripts and for getting back in when every password is lost."""
    expected = admin_token()
    if not expected:
        raise HTTPException(503, "Token access is off. Set ADMIN_TOKEN (16 characters or more).")
    scheme, _, given = header.partition(" ")
    check_owner_token(request, given.strip() if scheme.lower() == "bearer" else "")
    return Admin(None, "Owner token", "", "president")


def check_owner_token(request: Request, given: str) -> None:
    expected = admin_token()
    if not expected:
        raise HTTPException(503, "Set ADMIN_TOKEN (16 characters or more) in the environment first.")
    db, bucket = request.app.state.db, f"token-fail:{limits.visitor(request)}"
    limits.check(db, bucket, 10, 900)
    if not secrets.compare_digest(given.encode(), expected.encode()):
        limits.count(db, bucket, 900)
        raise HTTPException(401, "That owner token is not right.", headers={"WWW-Authenticate": "Bearer"})


def _from_cookie(request: Request) -> Admin | None:
    token = request.cookies.get(_cookie_name(request))
    if not token:
        return None
    s, moment = admin_sessions.c, now()
    with request.app.state.db.tx() as conn:
        found = one(conn, select(admins, s.token_hash, s.csrf, s.last_seen).join(admin_sessions, s.admin_id == admins.c.id).where(
            s.token_hash == _digest(token), s.expires_at > moment, s.last_seen > moment - timedelta(hours=IDLE_HOURS), admins.c.active,
        ))
        if found and moment - found["last_seen"] > timedelta(minutes=5):
            conn.execute(update(admin_sessions).where(s.token_hash == found["token_hash"]).values(last_seen=moment))
    if not found:
        return None
    return Admin(found["id"], found["name"], found["email"], found["role"], found["must_change"], found["csrf"], found["token_hash"])


def signed_in(request: Request) -> Admin:
    header = request.headers.get("authorization")
    if header:
        return _from_token(request, header)
    admin = _from_cookie(request)
    if not admin:
        raise HTTPException(401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})
    if request.method not in {"GET", "HEAD"}:
        given = request.headers.get("x-csrf-token", "")
        if not secrets.compare_digest(given.encode(), admin.csrf.encode()):
            raise HTTPException(403, "This page is out of date. Reload it and try again.")
    return admin


def needs(role: str):
    """Route dependency: signed in, past any forced password change, and at least this role."""

    def dependency(admin: Admin = Depends(signed_in)) -> Admin:
        if admin.must_change:
            raise HTTPException(403, "Choose a new password first.")
        if ROLES[admin.role] < ROLES[role]:
            raise HTTPException(403, f"This needs the {role} role.")
        return admin

    return dependency


def sign_in(request: Request, email: str, password: str) -> dict:
    """Check a password. Wrong email and wrong password look and take the same."""
    db = request.app.state.db
    who = limits.visitor(request)
    # One slot per person per network, plus wider ones, so a shared campus address does not lock everyone out.
    buckets = [(f"login:{who}:{email}", 8), (f"login-net:{who}", 60), (f"login-acct:{email}", 40)]
    for bucket, most in buckets:
        limits.check(db, bucket, most, 900)
    with db.tx() as conn:
        found = one(conn, select(admins).where(admins.c.email == email))
    good = verify_password(password, found["password_hash"] if found else _NOBODY)
    if not found or not good or not found["active"]:
        for bucket, _ in buckets:
            limits.count(db, bucket, 900)
        raise HTTPException(401, "That email and password don't match.")
    return found


def record(conn: Connection, admin: Admin, action: str, subject: str = "") -> None:
    """Goes in the same transaction as the change, so neither can exist without the other."""
    add(conn, activity, {"actor": admin.name, "action": action, "subject": subject[:200]})
