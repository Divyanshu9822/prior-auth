"""After the checklist: what was sent, what the payer answered, and what happens next."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from psycopg.errors import RestrictViolation

from prior_auth.api.context import Person, Services, note
from prior_auth.db import Conn, acting_as
from prior_auth.packages.contents import package_of

SENT = """select s.method, s.expedited, s.sent_on, u.name as recorded_by
  from submission s join app_user u on u.id = s.recorded_by where s.request_id = %s"""
DECIDED = """select d.outcome, d.tracking_number, d.decided_on, d.last_valid_day, d.reasons,
    u.name as recorded_by
  from decision d join app_user u on u.id = d.recorded_by where d.request_id = %s"""


def answer_to(conn: Conn, request_id: UUID) -> dict[str, Any]:
    links = conn.execute(
        """select r.previous_request_id as before,
             (select n.id from request n where n.previous_request_id = r.id) as after
           from request r where r.id = %s""",
        [request_id],
    ).fetchone() or {"before": None, "after": None}
    before = links["before"]
    earlier = conn.execute(DECIDED, [before]).fetchone() if before else None
    return {
        "submission": conn.execute(SENT, [request_id]).fetchone(),
        "decision": conn.execute(DECIDED, [request_id]).fetchone(),
        "previous": earlier and earlier | {"id": before},
        "next_id": links["after"],
    }


@dataclass(frozen=True, slots=True)
class Step:
    conn: Conn
    patient: UUID
    today: date


@contextmanager
def step(
    shared: Services,
    person: Person,
    request_id: UUID,
    seen: int,
    during: tuple[str, ...],
    action: str,
) -> Iterator[Step]:
    """One recorded step on a request nobody else changed since this person opened it."""
    try:
        with acting_as(shared.pool, person.id) as conn:
            row = conn.execute(
                "select patient_id, status, version from request where id = %s for update",
                [request_id],
            ).fetchone()
            if not row:
                raise HTTPException(404, "This request does not exist.")
            if row["version"] != seen or row["status"] not in during:
                raise HTTPException(409, "This request was changed. Refresh to see it.")
            yield Step(conn, row["patient_id"], person.today)
            note(
                conn, shared, person, "request", action,
                request_id=request_id, patient_id=row["patient_id"],
            )  # fmt: skip
    except RestrictViolation:
        raise HTTPException(
            409, "This step is not available for this request now. Refresh to see it."
        ) from None


def move(conn: Conn, request_id: UUID, status: str) -> None:
    conn.execute(
        "update request set status = %s, version = version + 1 where id = %s", [status, request_id]
    )


def mark_sent(
    shared: Services, person: Person, request_id: UUID, seen: int, method: str, sent_on: date,
    *, expedited: bool,
) -> None:  # fmt: skip
    with step(shared, person, request_id, seen, ("ready",), f"sent:{method}") as now:
        package = package_of(now.conn, request_id)
        if not package:
            raise HTTPException(409, "Build the package first.")
        if not package["current"]:
            raise HTTPException(
                409, "The checklist changed after this package was built. Build it again."
            )
        if not person.day_of(package["built_at"]) <= sent_on <= now.today:
            raise HTTPException(422, "Choose a day between building the package and today.")
        now.conn.execute(
            """insert into submission (request_id, clinic_id, package_id, method, expedited, sent_on, recorded_by)
               values (%s, %s, %s, %s, %s, %s, %s)""",
            [request_id, person.clinic_id, package["id"], method, expedited, sent_on, person.id],
        )
        move(now.conn, request_id, "sent")


def record_answer(
    shared: Services, person: Person, request_id: UUID, seen: int, outcome: str, decided_on: date,
    number: str | None, reasons: str | None,
) -> None:  # fmt: skip
    if outcome != "rejected" and not number:
        raise HTTPException(422, "Add the tracking number from the payer's letter.")
    if outcome != "approved" and not reasons:
        raise HTTPException(422, "Add the reason from the payer's letter.")
    with step(shared, person, request_id, seen, ("sent",), f"decided:{outcome}") as now:
        sent = now.conn.execute(SENT, [request_id]).fetchone()
        if not sent or not sent["sent_on"] <= decided_on <= now.today:
            raise HTTPException(422, "Choose a day between sending the request and today.")
        now.conn.execute(
            """insert into decision (request_id, clinic_id, outcome, tracking_number, decided_on, reasons, recorded_by)
               values (%s, %s, %s, %s, %s, %s, %s)""",
            [request_id, person.clinic_id, outcome, number, decided_on, reasons, person.id],
        )
        move(now.conn, request_id, outcome)


def next_try(
    shared: Services, person: Person, request_id: UUID, seen: int, reopen: list[UUID]
) -> UUID:
    refused = ("not_approved", "rejected")
    with step(shared, person, request_id, seen, refused, "next_try_started") as now:
        known = now.conn.execute(
            "select count(*) as n from item_result where request_id = %s and item_id = any (%s)",
            [request_id, reopen],
        ).fetchone()
        if not known or known["n"] != len(set(reopen)):
            raise HTTPException(422, "Choose items from this checklist.")
        made = now.conn.execute(
            "select start_next_try(%s, %s::uuid[]) as id", [request_id, reopen]
        ).fetchone()
        assert made  # noqa: S101
        new: UUID = made["id"]
        note(
            now.conn, shared, person, "request", "request_retried",
            request_id=new, patient_id=now.patient,
        )  # fmt: skip
    return new


OPEN_STATUSES = (
    "new", "searching", "needs_review", "waiting_for_doctor", "ready", "sent", "approved",
    "partly_approved", "not_approved", "rejected",
)  # fmt: skip


def plan(shared: Services, person: Person, request_id: UUID, seen: int, day: date) -> None:
    if day < person.today:
        raise HTTPException(422, "The treatment date has passed.")
    with step(shared, person, request_id, seen, OPEN_STATUSES, "date_changed") as now:
        now.conn.execute(
            "update request set planned_on = %s, version = version + 1 where id = %s",
            [day, request_id],
        )


def close(shared: Services, person: Person, request_id: UUID, seen: int, why: str) -> None:
    with step(shared, person, request_id, seen, OPEN_STATUSES, f"closed:{why}") as now:
        move(now.conn, request_id, "closed")
