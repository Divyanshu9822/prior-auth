from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import StringConstraints

from prior_auth.api.context import ONE_LINE, Person, Services, Shared, note
from prior_auth.db import acting_as
from prior_auth.documents.adding import LARGEST, NewFile, add_file
from prior_auth.requests.review import patient_of
from prior_auth.requests.review_routes import Specialist
from prior_auth.requests.routes import Staff

router = APIRouter(tags=["documents"])

Line = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=ONE_LINE)
]

PAGE = "/requests/{request_id}/documents/{document_id}/pages/{number}"


@router.get("/requests/{request_id}/documents")
def documents(request_id: UUID, shared: Shared, person: Staff) -> list[dict[str, Any]]:
    """Only how far each check got. The screen asks this often, so it carries nothing about the patient."""
    with acting_as(shared.pool, person.id) as conn:
        return conn.execute(
            "select id, usable from document where patient_id = %s", [patient_of(conn, request_id)]
        ).fetchall()


@router.post("/requests/{request_id}/documents", status_code=201)
def add(
    request_id: UUID,
    shared: Shared,
    person: Specialist,
    file: Annotated[UploadFile, File()],
    title: Annotated[Line, Form()],
    written_on: Annotated[date, Form()],
    author: Annotated[str, Form(max_length=120, pattern=ONE_LINE)] = "",
    signed: Annotated[bool, Form()] = False,
) -> dict[str, UUID]:
    if shared.settings.mode == "demo":
        raise HTTPException(403, "The demo takes only its own sample files.")
    content = file.file.read(LARGEST + 1)
    new = NewFile(content, title, written_on, author.strip() or None, signed)
    return {"id": add_file(shared, person, request_id, new)}


def find_page(
    shared: Services, person: Person, request_id: UUID, document: UUID, number: int, action: str
) -> dict[str, Any]:
    """Every look is recorded, and so is every refusal. A page that does not name the patient may be
    about someone else, so it opens only for a specialist."""
    with acting_as(shared.pool, person.id) as conn:
        patient = patient_of(conn, request_id)
        page = conn.execute(
            """select p.body, p.cleared and d.usable = 'yes' as cleared, f.object_key, f.key_name, f.sha256
               from document_page p join document d on d.id = p.document_id
               left join stored_file f on f.id = p.image_file_id and f.state = 'ready'
               where p.document_id = %s and p.number = %s and p.patient_id = %s""",
            [document, number, patient],
        ).fetchone()
        if not page:
            raise HTTPException(404, "This page does not exist.")
        allowed = page["cleared"] or "specialist" in person.roles
        note(
            conn, shared, person, "access", action if page["cleared"] else f"other_{action}",
            request_id=request_id, patient_id=patient, target_kind="document",
            target_id=document, result="ok" if allowed else "refused",
        )  # fmt: skip
    if not allowed:
        raise HTTPException(403, "Only a specialist can open a page of another patient.")
    return page


@router.get(PAGE)
def open_page(
    request_id: UUID, document_id: UUID, number: int, shared: Shared, person: Staff
) -> dict[str, Any]:
    page = find_page(shared, person, request_id, document_id, number, "page_opened")
    return {"body": page["body"], "has_picture": page["object_key"] is not None}


@router.get(PAGE + "/picture")
def open_picture(
    request_id: UUID, document_id: UUID, number: int, shared: Shared, person: Staff
) -> Response:
    """A picture made by the reader. The original file never reaches the browser."""
    page = find_page(shared, person, request_id, document_id, number, "picture_opened")
    if page["object_key"] is None:
        raise HTTPException(404, "This page has no picture.")
    picture = shared.files.read(page["object_key"], page["key_name"], page["sha256"])
    return Response(picture, media_type="image/jpeg")
