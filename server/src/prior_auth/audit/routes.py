"""Reading the history. The database decides which rows a role can see, and looking is recorded."""

import csv
import io
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response

from prior_auth.api.context import Person, Shared, needs, note
from prior_auth.audit.chain import Area
from prior_auth.db import acting_as

router = APIRouter(tags=["activity"])

PAGE = 50
EXPORT_DAYS = 90

Reader = Annotated[Person, Depends(needs("manager", "administrator"))]
Manager = Annotated[Person, Depends(needs("manager"))]

ENTRIES = """
select e.id, e.at, e.area, e.action, e.result, e.actor_kind, a.name as actor, coalesce(t.name, k.name, i.title) as target,
  p.name as patient, p.mrn, e.source
from audit_event e
left join app_user a on e.actor_kind = 'user' and a.id = e.actor_id
left join app_user t on e.target_kind = 'user' and t.id = e.target_id
left join checklist k on e.target_kind = 'checklist' and k.id = e.target_id
left join checklist_item i on e.target_kind = 'item' and i.id = e.target_id
left join patient p on p.id = e.patient_id
"""


@router.get("/activity")
def activity(
    shared: Shared,
    reader: Reader,
    area: Area | None = None,
    before: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, Any]:
    with acting_as(shared.pool, reader.id) as conn:
        if before is None:
            note(conn, shared, reader, "account", "activity_viewed")
        rows = conn.execute(
            ENTRIES
            + """where (%(area)s::text is null or e.area = %(area)s)
                   and (%(before)s::bigint is null or e.id < %(before)s)
                 order by e.id desc limit %(limit)s""",
            {"area": area, "before": before, "limit": PAGE + 1},
        ).fetchall()
    return {"entries": rows[:PAGE], "next": rows[PAGE - 1]["id"] if len(rows) > PAGE else None}


def safe_cell(value: object) -> str:
    """Stops a spreadsheet from running a cell that looks like a formula."""
    text = "" if value is None else str(value)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.get("/activity/export")
def export(shared: Shared, manager: Manager) -> Response:
    """Record numbers, no patient names."""
    with acting_as(shared.pool, manager.id) as conn:
        note(conn, shared, manager, "account", "activity_exported")
        rows = conn.execute(
            ENTRIES + "where e.at > now() - make_interval(days => %s) order by e.id desc",
            [EXPORT_DAYS],
        )
        names = ["at", "actor", "area", "action", "result", "target", "mrn", "source"]
        text = "".join(_lines([names, *([row[name] for name in names] for row in rows)]))
    headers = {"Content-Disposition": 'attachment; filename="activity.csv"'}
    return Response(text, media_type="text/csv", headers=headers)


def _lines(rows: list[list[Any]]) -> Iterator[str]:
    for row in rows:
        line = io.StringIO()
        csv.writer(line).writerow([safe_cell(cell) for cell in row])
        yield line.getvalue()
