"""Sample files for the demo, so nobody adds a real record to it by mistake."""

from datetime import timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from prior_auth.api.context import Shared
from prior_auth.db import acting_as
from prior_auth.demo.pdf import one_page, scanned
from prior_auth.documents.adding import NewFile, add_file
from prior_auth.requests.review_routes import Specialist

router = APIRouter(tags=["demo"])

MADE_UP = "Demo document. Made up, not a real patient record."


class Sample(BaseModel):
    kind: Literal["note", "other_patient", "scan", "unreadable"]


@router.post("/requests/{request_id}/sample-files", status_code=201)
def add_sample(
    request_id: UUID, sample: Sample, shared: Shared, person: Specialist
) -> dict[str, UUID]:
    with acting_as(shared.pool, person.id) as conn:
        patient = conn.execute(
            """select p.name, p.born, p.mrn from request r join patient p on p.id = r.patient_id
               where r.id = %s""",
            [request_id],
        ).fetchone()
    if not patient:
        raise HTTPException(404, "This request does not exist.")
    day = person.today - timedelta(days=2)
    who = f"Patient: {patient['name']}    Born: {patient['born']:%m/%d/%Y}"
    if sample.kind == "other_patient":
        who = "Patient: Pat Elsewhere    Born: 01/02/1948"
    lines = [
        "Placeholder Family Clinic", "", who, f"Visit: {day:%m/%d/%Y}", "",
        "Reviewed with the patient today: migraine on 12 days a month, headache on 18 days a month. "
        "HIT-6 score today is 64.", "",
        "Two medicines were tried for 12 weeks each at full dose. Neither helped.", "",
        "Signed by R. Imaginary, MD", "", MADE_UP,
    ]  # fmt: skip
    match sample.kind:
        case "scan":
            content = scanned(lines)
        case "unreadable":
            content = one_page([])
        case _:
            content = one_page(lines)
    new = NewFile(content, "Faxed clinic note", day, "R. Imaginary, MD", signed=True)
    # The made-up search knows only the samples, so it leaves the findings that are already there.
    return {"id": add_file(shared, person, request_id, new, only_missing=True)}
