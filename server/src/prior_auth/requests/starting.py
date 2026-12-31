"""Starting a request by hand, for an order the EHR did not show or a clinic without a connected EHR."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints

from prior_auth.api.context import ONE_LINE, Shared, note, reads_ehr
from prior_auth.db import acting_as
from prior_auth.requests.review_routes import Specialist
from prior_auth.requests.searching import fill_checklist, start_search

router = APIRouter(tags=["requests"])

Line = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=ONE_LINE)
]


class NewRequest(BaseModel):
    name: Line
    born: date
    mrn: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9-]{1,30}$")]
    checklist_id: UUID
    round: Literal["first", "repeat"]
    planned_on: date | None = None


@router.post("/requests", status_code=201)
def start(new: NewRequest, shared: Shared, person: Specialist) -> dict[str, UUID]:
    if new.born > person.today:
        raise HTTPException(422, "The birth date is in the future.")
    if new.planned_on and new.planned_on < person.today:
        raise HTTPException(422, "The treatment date has passed. Approval must come first.")
    with acting_as(shared.pool, person.id) as conn:
        version = conn.execute(
            """select v.id, k.treatment, k.region from checklist_version v join checklist k on k.id = v.checklist_id
               where k.id = %s and v.state = 'approved' and v.effective_from <= %s
               order by v.effective_from desc limit 1""",
            [new.checklist_id, new.planned_on or person.today],
        ).fetchone()
        if not version:
            raise HTTPException(422, "This treatment has no approved checklist for that date.")
        found = conn.execute(
            "select id, name, born from patient where mrn = %s", [new.mrn]
        ).fetchone()
        if found and (found["name"].lower(), found["born"]) != (new.name.lower(), new.born):
            raise HTTPException(
                409, "This record number belongs to a patient with another name or birth date."
            )
        patient, request = found["id"] if found else uuid4(), uuid4()
        if not found:
            made = conn.execute(
                """insert into patient (id, clinic_id, ehr_id, mrn, name, born)
                   values (%s, %s, %s, %s, %s, %s)
                   on conflict (clinic_id, mrn) do nothing returning id""",
                [patient, person.clinic_id, f"by-hand-{patient}", new.mrn, new.name, new.born],
            ).fetchone()
            if not made:
                raise HTTPException(409, "Someone just added this record number. Try again.")
        has_pages = (
            found
            and conn.execute(
                "select from document where patient_id = %s limit 1", [patient]
            ).fetchone()
            is not None
        )
        settings = shared.settings
        searching = reads_ehr(conn, settings) or (settings.searches and has_pages)
        conn.execute(
            """insert into request (id, clinic_id, patient_id, treatment, region, round, planned_on,
                 approval_needed, approval_reason, status, checklist_version_id, assigned_to)
               values (%s, %s, %s, %s, %s, %s, %s, 'yes', 'Started by the authorization team', %s, %s, %s)""",
            [
                request, person.clinic_id, patient, version["treatment"], version["region"],
                new.round, new.planned_on, "searching" if searching else "needs_review", version["id"], person.id,
            ],
        )  # fmt: skip
        fill_checklist(
            conn, person, request, patient, version["id"], new.round,
            "could_not_check" if searching else "missing",
        )  # fmt: skip
        if searching:
            start_search(conn, shared, person, request, patient)
        note(
            conn, shared, person, "request", "request_started",
            request_id=request, patient_id=patient,
        )  # fmt: skip
    return {"id": request}
