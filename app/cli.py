"""Command line: python -m app.cli <token|migrate|seed|demo>"""

import argparse
import json
import secrets
from pathlib import Path

from sqlalchemy import delete

from . import config, site
from .db import Database, add
from .schemas import LogIn, MemberIn, SettingsPatch
from .tables import log_entries, members


def seed(db: Database, path: Path, replace: bool) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    with db.tx() as conn:
        if replace:
            conn.execute(delete(members))
            conn.execute(delete(log_entries))
        if data.get("settings"):
            site.save(conn, SettingsPatch(**data["settings"]).model_dump(exclude_unset=True))
        for m in data.get("members", []):
            add(conn, members, MemberIn(**m).model_dump())
        for e in data.get("log", []):
            add(conn, log_entries, LogIn(**e).model_dump())


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("token", help="print a random ADMIN_TOKEN")
    sub.add_parser("migrate", help="create or update the tables in DATABASE_URL")
    s = sub.add_parser("seed", help="load settings, members and log entries from a JSON file")
    s.add_argument("file", type=Path)
    s.add_argument("--replace", action="store_true", help="delete existing members and log entries first")
    sub.add_parser("demo", help="fill the local SQLite database with made-up sample content")
    args = parser.parse_args()

    if args.command == "token":
        print(secrets.token_urlsafe(32))
        return
    db = Database(config.load())
    if args.command == "migrate":
        done = db.migrate()
        print("\n".join(f"applied {name}" for name in done) or "Already up to date.")
    elif args.command == "demo":
        if not db.is_sqlite:
            parser.error("demo only writes to the local SQLite database, never to Supabase")
        from . import demo

        demo.fill(db)
        print("Sample content loaded. Every person and event in it is made up.")
    else:
        seed(db, args.file, args.replace)
        print(f"Loaded {args.file}.")


if __name__ == "__main__":
    main()
