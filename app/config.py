"""Everything the app reads from the environment, in one place."""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", ""}


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _database_url() -> str:
    """Return an SQLAlchemy URL, or "" when a serverless deploy has no database yet."""
    raw = (os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or "").strip()
    if raw:
        parts = urlsplit(raw)
        if parts.scheme.split("+")[0] not in {"postgres", "postgresql"}:
            raise RuntimeError("DATABASE_URL must be a Postgres connection string")
        # Supabase and Vercel append hints that libpq does not understand.
        query = {k: v for k, v in parse_qsl(parts.query) if k not in {"pgbouncer", "supa", "connection_limit"}}
        if (parts.hostname or "") not in LOCAL_HOSTS:
            query.setdefault("sslmode", "require")
        return urlunsplit(("postgresql+psycopg", parts.netloc, parts.path, urlencode(query), ""))
    if os.environ.get("VERCEL"):
        return ""
    path = Path(os.environ.get("GRID_DB") or ROOT / "data" / "grid-dev.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path}"


@dataclass(frozen=True)
class Config:
    database_url: str
    secret: bytes
    on_vercel: bool
    trust_proxy: bool
    docs: bool
    site_url: str
    release: str
    photo_dir: Path
    supabase_url: str
    supabase_key: str
    supabase_bucket: str


def load() -> Config:
    url = _database_url()
    on_vercel = bool(os.environ.get("VERCEL"))
    # Used to pseudonymise IP addresses in the rate limiter. Falls back to values that are already secret.
    seed = os.environ.get("SECRET_KEY") or os.environ.get("ADMIN_TOKEN") or url
    return Config(
        database_url=url,
        secret=hashlib.sha256(f"grid:{seed}".encode()).digest(),
        on_vercel=on_vercel,
        trust_proxy=on_vercel or _flag("TRUST_PROXY"),
        docs=_flag("GRID_DOCS"),
        site_url=os.environ.get("SITE_URL", "").strip().rstrip("/"),
        release=os.environ.get("VERCEL_GIT_COMMIT_SHA", "")[:7] or "dev",
        photo_dir=Path(os.environ.get("GRID_PHOTO_DIR") or ROOT / "data" / "photos"),
        supabase_url=os.environ.get("SUPABASE_URL", "").strip().rstrip("/"),
        supabase_key=(os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip(),
        supabase_bucket=os.environ.get("SUPABASE_BUCKET", "grid-media").strip(),
    )


def admin_token() -> str:
    """Read on every call, so clearing the variable closes the admin API at once."""
    token = os.environ.get("ADMIN_TOKEN", "").strip()
    return token if len(token) >= 16 else ""
