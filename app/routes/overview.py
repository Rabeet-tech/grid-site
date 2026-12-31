"""One request that fills the dashboard's front page, limited to what each role may see."""

from collections import Counter
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select

from .. import events as rules
from ..auth import ROLES, Admin, needs
from ..db import rows
from ..tables import activity, applications, members, messages, now, projects
from .events import event_out

router = APIRouter(prefix="/api/admin")
DAYS = 30


@router.get("/overview")
def overview(request: Request, who: Annotated[Admin, Depends(needs("editor"))]):
    level = ROLES[who.role]
    with request.app.state.db.tx() as conn:
        count = lambda table: conn.execute(select(func.count()).select_from(table)).scalar_one()
        coming, past = rules.split(rules.listing(conn, drafts=True))
        out = {
            "members": count(members),
            "projects": count(projects),
            "events": {"coming": [event_out(e) for e in coming[:6]], "past": len(past)},
        }
        if level >= ROLES["lead"]:
            a = applications.c
            found = rows(conn, select(a.status, a.department, a.teams, a.year, a.created_at))
            today = now().astimezone(rules.PKT).date()
            per_day = Counter(r["created_at"].astimezone(rules.PKT).date() for r in found)
            days = [today - timedelta(days=n) for n in range(DAYS - 1, -1, -1)]
            out["applications"] = {
                "total": len(found),
                "status": Counter(r["status"] for r in found),
                "teams": Counter(t for r in found for t in r["teams"]),
                "departments": Counter(r["department"] for r in found).most_common(8),
                "days": [{"date": d.isoformat(), "count": per_day[d]} for d in days],
            }
            out["messages"] = conn.execute(select(func.count()).select_from(messages).where(messages.c.status == "new")).scalar_one()
        if level >= ROLES["president"]:
            out["activity"] = rows(conn, select(activity).order_by(activity.c.id.desc()).limit(8))
    return out
