"""What runs in the background, so staff can leave a page and still see how far each request is."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from prior_auth.api.context import Shared, note
from prior_auth.db import Conn, acting_as
from prior_auth.requests.routes import Staff
from prior_auth.worker.queue import AI_KINDS, OUTSIDE_KINDS

router = APIRouter(tags=["requests"])

type Step = Literal["read", "check", "search", "orders", "suggest"]

# In the order they happen, so a request shows the first one that is not done.
STEPS: dict[str, Step] = {
    "fetch_record": "read",
    "read_document": "check",
    "find_proof": "search",
    "find_orders": "orders",
    "suggest_changes": "suggest",
}

NOT_DONE = """
select kind, request_id, bool_or(state = 'running') as running,
  bool_or(state = 'waiting' and attempt > 0) as again,
  count(*) as left_over, min(created_at) as since, min(run_after) as place
from job where state in ('waiting', 'running') group by kind, request_id
order by min(run_after), min(id::text)
"""

# Files of one reading are added together, so the ones already checked have the same time or a later one.
FILES = """
select count(*) as n from job
where request_id = %s and kind = 'read_document' and created_at >= %s
"""

# A failure stays until someone has worked on the request. A finished one is only news for an hour.
ENDED = """
select j.request_id, j.state = 'failed' as failed, j.ended_at
from (
  select distinct on (request_id) request_id, state, ended_at from job
  where ended_at > now() - interval '1 day' and request_id is not null
    and kind in ('fetch_record', 'read_document', 'find_proof')
  order by request_id, ended_at desc
) j join request r on r.id = j.request_id
where case when j.state = 'failed' then r.status = 'needs_review'
  else r.status in ('needs_review', 'waiting_for_doctor', 'ready') and j.ended_at > now() - interval '1 hour' end
order by j.ended_at desc limit 20
"""

USUAL = """
select extract(epoch from percentile_cont(0.5) within group (order by time_used))::float as seconds
from (
  select time_used from job where kind = 'find_proof' and state = 'done'
    and ended_at > now() - interval '30 days' order by ended_at desc limit 20
) lately
"""


class Running(BaseModel):
    request_id: UUID | None
    step: Step
    state: Literal["waiting", "running", "again"]
    ahead: int = 0
    done: int = 0
    total: int = 0


class Ended(BaseModel):
    request_id: UUID
    failed: bool
    ended_at: datetime


class Background(BaseModel):
    running: list[Running]
    ended: list[Ended]
    usual_seconds: float | None


def background(conn: Conn) -> Background:
    rows = conn.execute(NOT_DONE).fetchall()
    shown: dict[Any, Running] = {}
    for row in sorted(rows, key=lambda row: list(STEPS).index(row["kind"]) if row["kind"] in STEPS else 9):  # fmt: skip
        step = STEPS.get(row["kind"])
        key = row["request_id"] or row["kind"]
        if step and key not in shown:
            shown[key] = _running(conn, step, row, rows)
    ended = [Ended(**row) for row in conn.execute(ENDED) if row["request_id"] not in shown]
    searching = any(one.step == "search" for one in shown.values())
    usual = conn.execute(USUAL).fetchone() if searching else None
    return Background(
        running=list(shown.values()), ended=ended, usual_seconds=usual["seconds"] if usual else None
    )


def _running(
    conn: Conn, step: Step, row: dict[str, Any], rows: list[dict[str, Any]]
) -> Running:  # fmt: skip
    state: Any = "running" if row["running"] else "again" if row["again"] else "waiting"
    one = Running(request_id=row["request_id"], step=step, state=state)
    if step == "check":
        files = conn.execute(FILES, [row["request_id"], row["since"]]).fetchone()
        one.total = files["n"] if files else row["left_over"]
        one.done = one.total - row["left_over"]
    elif state == "waiting":
        line = AI_KINDS if row["kind"] in AI_KINDS else OUTSIDE_KINDS
        same = [other for other in rows if other["kind"] in line and other is not row]
        one.ahead = sum(other["running"] or other["place"] < row["place"] for other in same)
    return one


@router.get("/background")
def show_background(shared: Shared, person: Staff) -> Background:
    """The screen asks this often, so it says nothing about any patient."""
    with acting_as(shared.pool, person.id) as conn:
        return background(conn)


@router.get("/background/patients")
def show_patients(shared: Shared, person: Staff) -> dict[UUID, str]:
    """The names, asked for only when someone opens the list."""
    with acting_as(shared.pool, person.id) as conn:
        now = background(conn)
        wanted = [one.request_id for one in now.running] + [one.request_id for one in now.ended]
        names = conn.execute(
            """select r.id, p.name from request r join patient p on p.id = r.patient_id
               where r.id = any (%s)""",
            [wanted],
        ).fetchall()
        note(conn, shared, person, "access", "background_viewed")
    return {row["id"]: row["name"] for row in names}
