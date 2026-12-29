"""The manager's overview. Every number comes from the same open requests as the work list."""

from datetime import date
from typing import Any

from prior_auth.db import Conn
from prior_auth.requests.worklist import OPEN, ROWS

SOON = 7
WEEKS = 6
NEXT = 5

TO_SEND = "status not in ('sent', 'approved', 'partly_approved')"

FIGURES = f"""
select
  count(*) filter (where view = 'todo') as todo,
  count(*) filter (where view = 'waiting') as waiting,
  count(*) filter (where {TO_SEND} and due <= %(today)s + {SOON}) as due_soon,
  count(*) filter (where ends_too_early) as ends_too_early
from work
"""  # noqa: S608

BY_WEEK = f"""
select week::date as week,
  count(*) filter (where w.view = 'approved') as approved,
  count(*) filter (where w.view <> 'approved') as not_yet
from generate_series(0, {WEEKS - 1}) n
cross join lateral (select date_trunc('week', %(today)s::date)::date + n * 7 as week) s
left join work w on w.planned_on >= week and w.planned_on < week + 7
group by week order by week
"""  # noqa: S608

BY_PERSON = f"""
select u.id, u.name,
  count(w.id) filter (where w.view = 'todo') as todo,
  count(w.id) filter (where w.view = 'waiting') as waiting,
  count(w.id) filter (where {TO_SEND} and w.due <= %(today)s + {SOON}) as due_soon
from app_user u
left join work w on w.assigned_to = u.id
where w.id is not null or (u.active and exists (
  select from user_role r where r.user_id = u.id and r.role = 'specialist'
))
group by u.id, u.name order by u.name
"""  # noqa: S608

NEXT_TO_SEND = ROWS.replace("where (%(view)s", f"where {TO_SEND} and (%(view)s")


def overview(conn: Conn, today: date) -> dict[str, Any]:
    values: dict[str, Any] = {
        "today": today,
        "view": "all",
        "limit": NEXT,
        "owner": None,
        "name": None,
        "born": None,
        "after_due": None,
        "after_id": None,
    }
    return {
        "figures": conn.execute(OPEN + FIGURES, values).fetchone(),
        "weeks": conn.execute(OPEN + BY_WEEK, values).fetchall(),
        "people": conn.execute(OPEN + BY_PERSON, values).fetchall(),
        "next": conn.execute(OPEN + NEXT_TO_SEND, values).fetchall(),
    }
