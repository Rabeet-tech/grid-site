"""Table definitions. Postgres gets the same shape from supabase/migrations/*.sql."""

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    Table,
    Text,
    TypeDecorator,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()
Id = BigInteger().with_variant(Integer, "sqlite")
Json = JSON().with_variant(JSONB, "postgresql")


def now() -> datetime:
    return datetime.now(timezone.utc)


class UTC(TypeDecorator):
    """Timezone-aware datetimes on both databases (SQLite drops the zone on its own)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime")
        value = value.astimezone(timezone.utc)
        return value.replace(tzinfo=None) if dialect.name == "sqlite" else value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def pk():
    return Column("id", Id, primary_key=True, autoincrement=True)


def text(name: str, default: str = "", **kw):
    return Column(name, Text, nullable=False, default=default, server_default=default, **kw)


def created():
    return Column("created_at", UTC, nullable=False, default=now)


settings = Table(
    "settings", metadata,
    Column("key", Text, primary_key=True),
    Column("value", Json, nullable=False),
)

members = Table(
    "members", metadata,
    pk(),
    text("name"),
    text("team"),
    text("role"),
    text("dept"),
    Column("links", Json, nullable=False, default=dict, server_default="{}"),
    text("photo"),
    Column("sort", Integer, nullable=False, default=0, server_default="0"),
    created(),
)

log_entries = Table(
    "log_entries", metadata,
    pk(),
    Column("date", Date, nullable=False),
    text("kind"),
    text("title"),
    text("result_label"),
    text("result_url"),
    created(),
)

applications = Table(
    "applications", metadata,
    pk(),
    text("name"),
    text("email", unique=True),
    text("department"),
    text("status", default="new"),
    created(),
)

rate_limits = Table(
    "rate_limits", metadata,
    Column("bucket", Text, primary_key=True),
    Column("window_start", BigInteger, primary_key=True),
    Column("hits", Integer, nullable=False),
)
