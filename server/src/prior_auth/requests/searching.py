"""Asks the worker to read the record and look for proof. The screen never waits for it."""

from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import Field

from prior_auth.api.context import Person, Services, Shared, note, reads_ehr
from prior_auth.db import Conn, acting_as
from prior_auth.requests.review import BEING_WORKED_ON, patient_of, still_working
from prior_auth.requests.review_routes import Seen, Specialist, show
from prior_auth.requests.routes import Staff
from prior_auth.worker.queue import add_job

router = APIRouter(tags=["requests"])


class Look(Seen):
    """The items to look for."""

    items: Annotated[list[UUID], Field(min_length=1, max_length=50)]


class Needed(Seen):
    round: Literal["first", "repeat"]


def start_search(
    conn: Conn, shared: Services, person: Person, request: UUID, patient: UUID, **details: Any
) -> bool:
    """Reads the EHR first when there is one. The search for proof follows it."""
    settings = shared.settings
    has_ehr = reads_ehr(conn, settings)
    kind = "fetch_record" if has_ehr else "find_proof"
    return (has_ehr or settings.searches) and add_job(
        conn, kind, f"{kind}:{request}:{uuid4()}", clinic_id=person.clinic_id,
        patient_id=patient, request_id=request, **details,
    )  # fmt: skip


def fill_checklist(
    conn: Conn, person: Person, request: UUID, patient: UUID, version: UUID, round: str, status: str
) -> None:
    conn.execute(
        """insert into item_result
             (request_id, patient_id, clinic_id, checklist_version_id, item_id, status)
           select %s, %s, %s, version_id, id, %s from checklist_item
           where version_id = %s and not retired and applies_to in ('both', %s)""",
        [request, patient, person.clinic_id, status, version, round],
    )


@router.get("/requests/{request_id}/progress")
def progress(request_id: UUID, shared: Shared, person: Staff) -> dict[str, bool]:
    """The screen asks this often, so it says nothing about the patient."""
    with acting_as(shared.pool, person.id) as conn:
        patient_of(conn, request_id)
        return {"working": still_working(conn, request_id)}


@router.post("/requests/{request_id}/look-again")
def look_again(request_id: UUID, sent: Look, shared: Shared, person: Specialist) -> dict[str, Any]:
    """For a doctor's new note, and for a record that could not be read or searched the first time."""
    with acting_as(shared.pool, person.id) as conn:
        if not (shared.settings.searches or reads_ehr(conn, shared.settings)):
            raise HTTPException(409, "No EHR or AI is connected. Add the note as a file.")
        patient = patient_of(conn, request_id)
        current = conn.execute(
            "select status from request where id = %s and version = %s for update",
            [request_id, sent.version],
        ).fetchone()
        if not current or current["status"] not in BEING_WORKED_ON:
            raise HTTPException(409, "This request was changed or sent. Refresh to see it.")
        known = conn.execute(
            """select count(*) as n from item_result
               where request_id = %s and item_id = any (%s) and settled_by is null""",
            [request_id, sent.items],
        ).fetchone()
        if not known or known["n"] != len(set(sent.items)):
            raise HTTPException(422, "Choose open items from this checklist.")
        if not still_working(conn, request_id):
            start_search(
                conn, shared, person, request_id, patient, items=[str(i) for i in sent.items]
            )
            note(
                conn, shared, person, "request", "new_notes_asked",
                request_id=request_id, patient_id=patient,
            )  # fmt: skip
    return show(shared, person, request_id)


@router.post("/requests/{request_id}/approval-needed")
def approval_needed(
    request_id: UUID, sent: Needed, shared: Shared, person: Specialist
) -> dict[str, Any]:
    """An order from the EHR whose insurance was not clear. The record is read only after this."""
    with acting_as(shared.pool, person.id) as conn:
        patient = patient_of(conn, request_id)
        row = conn.execute(
            """update request set version = version + 1, status = 'searching', round = %s,
                 approval_needed = 'yes', approval_reason = 'Confirmed by the authorization team',
                 assigned_to = coalesce(assigned_to, %s)
               where id = %s and version = %s and status = 'new' and checklist_version_id is not null
               returning checklist_version_id as version""",
            [sent.round, person.id, request_id, sent.version],
        ).fetchone()
        if not row:
            raise HTTPException(409, "This request was changed. Refresh to see it.")
        fill_checklist(
            conn, person, request_id, patient, row["version"], sent.round, "could_not_check"
        )
        if not start_search(conn, shared, person, request_id, patient):
            conn.execute("update request set status = 'needs_review' where id = %s", [request_id])
        note(
            conn, shared, person, "request", "approval_needed",
            request_id=request_id, patient_id=patient,
        )  # fmt: skip
    return show(shared, person, request_id)
