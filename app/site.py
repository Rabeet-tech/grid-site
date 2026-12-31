"""Site settings: defaults here, changes saved in the settings table."""

from sqlalchemy import Connection, delete, insert, select

from .tables import settings as t

DEFAULTS = {
    "applications_open": True,
    "applications_label": "Applications open",
    "handle": "",
    "contact_email": "",
    "departments": ["Computer Science", "Electrical Engineering", "Mechanical Engineering", "Naval Architecture"],
}


def load(conn: Connection) -> dict:
    saved = {k: v for k, v in conn.execute(select(t.c.key, t.c.value)).all() if k in DEFAULTS}
    return {**DEFAULTS, **saved}


def save(conn: Connection, values: dict) -> dict:
    for key, value in values.items():
        conn.execute(delete(t).where(t.c.key == key))
        conn.execute(insert(t).values(key=key, value=value))
    return load(conn)
