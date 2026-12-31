"""Table definitions. Postgres gets the same shape from supabase/migrations/*.sql."""

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    Text,
    TypeDecorator,
    UniqueConstraint,
    false,
    true,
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


def flag(name: str, default: bool = False):
    return Column(name, Boolean, nullable=False, default=default, server_default=true() if default else false())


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
    text("reference", unique=True),
    text("reg_no"),
    text("phone"),
    text("year"),
    Column("teams", Json, nullable=False, default=list, server_default="[]"),
    text("skills"),
    text("why"),
    text("link"),
    text("notes"),
    text("reviewed_by"),
    created(),
)

rate_limits = Table(
    "rate_limits", metadata,
    Column("bucket", Text, primary_key=True),
    Column("window_start", BigInteger, primary_key=True),
    Column("hits", Integer, nullable=False),
)

admins = Table(
    "admins", metadata,
    pk(),
    text("name"),
    text("email", unique=True),
    text("role", default="editor"),
    text("password_hash"),
    flag("must_change"),
    flag("active", True),
    Column("last_login", UTC),
    created(),
)

admin_sessions = Table(
    "admin_sessions", metadata,
    Column("token_hash", Text, primary_key=True),
    Column("admin_id", Id, ForeignKey("admins.id", ondelete="CASCADE"), nullable=False, index=True),
    text("csrf"),
    text("device"),
    Column("last_seen", UTC, nullable=False),
    Column("expires_at", UTC, nullable=False),
    created(),
)

activity = Table(
    "activity", metadata,
    pk(),
    text("actor"),
    text("action"),
    text("subject"),
    created(),
)

events = Table(
    "events", metadata,
    pk(),
    text("slug", unique=True),
    text("title"),
    text("kind"),
    text("summary"),
    text("body"),
    text("venue"),
    Column("starts_at", UTC, nullable=False),
    Column("ends_at", UTC, nullable=False),
    Column("capacity", Integer),
    flag("registration", True),
    Column("closes_at", UTC),
    Column("agenda", Json, nullable=False, default=list, server_default="[]"),
    text("recap"),
    Column("team_min", Integer, nullable=False, default=1, server_default="1"),
    Column("team_max", Integer, nullable=False, default=1, server_default="1"),
    Column("tracks", Json, nullable=False, default=list, server_default="[]"),
    Column("prizes", Json, nullable=False, default=list, server_default="[]"),
    text("rules"),
    Column("winners", Json, nullable=False, default=list, server_default="[]"),
    text("photo"),
    flag("published"),
    created(),
)

registrations = Table(
    "registrations", metadata,
    pk(),
    Column("event_id", Id, ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
    text("code", unique=True),
    text("name"),
    text("email"),
    text("reg_no"),
    text("phone"),
    text("department"),
    text("status", default="confirmed"),
    text("team_name"),
    Column("teammates", Json, nullable=False, default=list, server_default="[]"),
    text("track"),
    flag("needs_team"),
    Column("checked_in_at", UTC),
    created(),
    UniqueConstraint("event_id", "email"),
)

projects = Table(
    "projects", metadata,
    pk(),
    text("title"),
    text("summary"),
    text("team"),
    text("stage", default="idea"),
    Column("stack", Json, nullable=False, default=list, server_default="[]"),
    text("people"),
    text("repo_url"),
    text("demo_url"),
    text("photo"),
    Column("sort", Integer, nullable=False, default=0, server_default="0"),
    flag("published", True),
    created(),
)

announcements = Table(
    "announcements", metadata,
    pk(),
    text("title"),
    text("body"),
    text("link_url"),
    text("link_label"),
    flag("pinned"),
    Column("expires_at", UTC),
    flag("published", True),
    created(),
)

faqs = Table(
    "faqs", metadata,
    pk(),
    text("question"),
    text("answer"),
    Column("sort", Integer, nullable=False, default=0, server_default="0"),
    created(),
)

messages = Table(
    "messages", metadata,
    pk(),
    text("name"),
    text("email"),
    text("topic"),
    text("body"),
    text("status", default="new"),
    created(),
)
