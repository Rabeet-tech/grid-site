"""Database access: Supabase Postgres in production, SQLite for local work."""

import contextlib
from collections.abc import Iterator
from typing import Any

from fastapi import HTTPException
from sqlalchemy import Connection, Table, create_engine, delete, event, inspect, insert, select, update
from sqlalchemy.schema import CreateColumn

from .config import ROOT, Config
from .tables import metadata

MIGRATIONS = ROOT / "supabase" / "migrations"
Row = dict[str, Any]


class Database:
    def __init__(self, config: Config):
        self.ready = bool(config.database_url)
        if not self.ready:
            return
        self.is_sqlite = config.database_url.startswith("sqlite")
        if self.is_sqlite:
            self.engine = create_engine(config.database_url, connect_args={"timeout": 10}, hide_parameters=True)
            event.listen(self.engine, "connect", _sqlite_pragmas)
            metadata.create_all(self.engine)
            self._add_missing_columns()
        else:
            # A serverless instance should hold very few connections. prepare_threshold=None turns off
            # prepared statements, which Supabase's transaction pooler (port 6543) does not support.
            self.engine = create_engine(
                config.database_url,
                pool_size=2,
                max_overflow=3,
                pool_timeout=8,
                pool_recycle=240,
                pool_pre_ping=True,
                hide_parameters=True,  # keep names and emails out of the logs
                connect_args={"prepare_threshold": None, "connect_timeout": 8},
            )

    @contextlib.contextmanager
    def tx(self) -> Iterator[Connection]:
        """One transaction: commits when the block ends, rolls back if it raises."""
        if not self.ready:
            raise HTTPException(503, "The database is not connected yet.")
        with self.engine.begin() as conn:
            yield conn

    def migrate(self) -> list[str]:
        """Apply new files from supabase/migrations in order. Safe to run again."""
        if not self.ready:
            raise RuntimeError("DATABASE_URL is not set")
        if self.is_sqlite:
            return []
        done = []
        with self.engine.begin() as conn:
            cur = conn.connection.cursor()
            cur.execute("select pg_advisory_xact_lock(724613)")
            cur.execute(
                "create table if not exists grid_migrations (name text primary key, applied_at timestamptz not null default now())"
            )
            cur.execute("alter table grid_migrations enable row level security")
            cur.execute("select name from grid_migrations")
            applied = {r[0] for r in cur.fetchall()}
            for path in sorted(MIGRATIONS.glob("*.sql")):
                if path.name not in applied:
                    cur.execute(path.read_text())
                    cur.execute("insert into grid_migrations (name) values (%s)", (path.name,))
                    done.append(path.name)
        return done

    def _add_missing_columns(self) -> None:
        """Keep an existing local SQLite file usable after new columns are added."""
        have = inspect(self.engine)
        with self.engine.begin() as conn:
            for table in metadata.sorted_tables:
                names = {c["name"] for c in have.get_columns(table.name)}
                for col in table.columns:
                    if col.name not in names:
                        ddl = str(CreateColumn(col).compile(self.engine)).replace(" UNIQUE", "")
                        if col.server_default is None:
                            ddl = ddl.replace(" NOT NULL", "")
                        conn.exec_driver_sql(f'ALTER TABLE "{table.name}" ADD COLUMN {ddl}')


def _sqlite_pragmas(conn, _record) -> None:
    cur = conn.cursor()
    cur.execute("pragma journal_mode=wal")
    cur.execute("pragma foreign_keys=on")
    cur.close()


# ---------- small query helpers ----------
def rows(conn: Connection, stmt) -> list[Row]:
    return [dict(r) for r in conn.execute(stmt).mappings()]


def one(conn: Connection, stmt) -> Row | None:
    r = conn.execute(stmt).mappings().first()
    return dict(r) if r else None


def get(conn: Connection, table: Table, id_: int, what: str = "Item") -> Row:
    row = one(conn, select(table).where(table.c.id == id_))
    if not row:
        raise HTTPException(404, f"{what} not found.")
    return row


def add(conn: Connection, table: Table, values: Row) -> Row:
    return dict(conn.execute(insert(table).values(**values).returning(table)).mappings().one())


def change(conn: Connection, table: Table, id_: int, values: Row, what: str = "Item") -> Row:
    if not values:
        raise HTTPException(400, "Nothing to change.")
    row = conn.execute(update(table).where(table.c.id == id_).values(**values).returning(table)).mappings().first()
    if not row:
        raise HTTPException(404, f"{what} not found.")
    return dict(row)


def remove(conn: Connection, table: Table, id_: int, what: str = "Item") -> Row:
    row = conn.execute(delete(table).where(table.c.id == id_).returning(table)).mappings().first()
    if not row:
        raise HTTPException(404, f"{what} not found.")
    return dict(row)
