"""Rate limiting that works across serverless instances.

Counters live in the database, so ten Vercel instances share one limit. Each limit is a sliding
window: the current window plus a weighted share of the previous one, which removes the double
burst a plain fixed window allows at its edge.
"""

import hashlib
import hmac
import ipaddress
import random
import time

from fastapi import HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.dialects import postgresql, sqlite

from .db import Database
from .tables import rate_limits as t


def client_ip(request: Request) -> str:
    """The visitor's address. Forwarded headers are only believed behind a proxy that rewrites them."""
    ip = request.client.host if request.client else ""
    if request.app.state.config.trust_proxy:
        forwarded = request.headers.get("x-real-ip") or request.headers.get("x-forwarded-for", "").split(",")[0]
        ip = forwarded.strip() or ip
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip or "unknown"
    # One IPv6 customer controls a whole /64, so count that as one visitor.
    return str(ipaddress.ip_network(f"{addr}/64", strict=False)) if addr.version == 6 else ip


def visitor(request: Request) -> str:
    """A keyed hash of the address: enough to count requests, useless as a record of who visited."""
    return hmac.new(request.app.state.config.secret, client_ip(request).encode(), hashlib.sha256).hexdigest()[:24]


def _used(conn, bucket: str, window: int, current: int | None = None) -> tuple[float, int]:
    clock = time.time()
    start = int(clock // window * window)
    found = dict(
        conn.execute(
            select(t.c.window_start, t.c.hits).where(t.c.bucket == bucket, t.c.window_start.in_([start, start - window]))
        ).all()
    )
    now_hits = found.get(start, 0) if current is None else current
    carried = found.get(start - window, 0) * (1 - (clock - start) / window)
    return now_hits + carried, max(1, int(start + window - clock))


def _refuse(retry: int) -> HTTPException:
    wait = f"{retry} seconds" if retry < 90 else f"{round(retry / 60)} minutes"
    return HTTPException(429, f"Too many attempts. Try again in {wait}.", headers={"Retry-After": str(retry)})


def check(db: Database, bucket: str, limit: int, window: int) -> None:
    """Refuse if the bucket is already full, without counting this request."""
    with db.tx() as conn:
        used, retry = _used(conn, bucket, window)
    if used >= limit:
        raise _refuse(retry)


def count(db: Database, bucket: str, window: int) -> tuple[float, int]:
    """Count one request. Returns how full the bucket is and how long until it frees up."""
    start = int(time.time() // window * window)
    dialect = sqlite if db.is_sqlite else postgresql
    stmt = dialect.insert(t).values(bucket=bucket, window_start=start, hits=1)
    stmt = stmt.on_conflict_do_update(index_elements=[t.c.bucket, t.c.window_start], set_={"hits": t.c.hits + 1})
    with db.tx() as conn:
        hits = conn.execute(stmt.returning(t.c.hits)).scalar_one()
        used, retry = _used(conn, bucket, window, hits)
        if random.random() < 0.01:
            conn.execute(delete(t).where(t.c.window_start < start - 172800))
    return used, retry


def hit(db: Database, bucket: str, limit: int, window: int) -> None:
    """Count this request, then refuse if it went over."""
    used, retry = count(db, bucket, window)
    if used > limit:
        raise _refuse(retry)


def limit(name: str, most: int, window: int):
    """Route dependency: at most `most` requests per `window` seconds from one visitor."""

    def dependency(request: Request) -> None:
        hit(request.app.state.db, f"{name}:{visitor(request)}", most, window)

    return dependency
