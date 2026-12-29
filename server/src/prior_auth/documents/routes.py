from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import StringConstraints

from prior_auth.api.context import Person, Services, Shared, note
from prior_auth.db import Conn, acting_as
from prior_auth.documents.adding import LARGEST, NewFile, add_file
from prior_auth.requests.review import DOCUMENTS, patient_of
from prior_auth.requests.review_routes import Specialist
from prior_auth.requests.routes import Staff

router = APIRouter(tags=["documents"])

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]

PAGE = "/requests/{request_id}/documents/{document_id}/pages/{number}"


@router.get("/requests/{request_id}/documents")
def documents(request_id: UUID, shared: Shared, person: Staff) -> list[dict[str, Any]]:
    """Titles only. The screen asks again while a new file is being checked."""
    with acting_as(shared.pool, person.id) as conn:
        return conn.execute(DOCUMENTS, [patient_of(conn, request_id)]).fetchall()


@router.post("/requests/{request_id}/documents", status_code=201)
def add(
    request_id: UUID,
    shared: Shared,
    person: Specialist,
    file: Annotated[UploadFile, File()],
    title: Annotated[Line, Form()],
    written_on: Annotated[date, Form()],
    author: Annotated[str, Form(max_length=120)] = "",
    signed: Annotated[bool, Form()] = False,
) -> dict[str, UUID]:
    if shared.settings.mode == "demo":
        raise HTTPException(403, "The demo takes only its own sample files.")
    content = file.file.read(LARGEST + 1)
    new = NewFile(content, title, written_on, author.strip() or None, signed)
    return {"id": add_file(shared, person, request_id, new)}


def find_page(
    conn: Conn, shared: Services, person: Person, request_id: UUID, document: UUID, number: int,
    action: str,
) -> dict[str, Any]:  # fmt: skip
    """Every look at a page is recorded. A page of someone else opens only for a specialist."""
    patient = patient_of(conn, request_id)
    page = conn.execute(
        """select p.body, d.usable, f.object_key, f.key_name
           from document_page p join document d on d.id = p.document_id
           left join stored_file f on f.id = p.image_file_id and f.state = 'ready'
           where p.document_id = %s and p.number = %s and p.patient_id = %s""",
        [document, number, patient],
    ).fetchone()
    if not page:
        raise HTTPException(404, "This page does not exist.")
    if page["usable"] == "wrong_patient":
        if "specialist" not in person.roles:
            raise HTTPException(403, "Only a specialist can open a page of another patient.")
        action = f"other_{action}"
    note(
        conn, shared, person, "access", action,
        request_id=request_id, patient_id=patient, target_kind="document", target_id=document,
    )  # fmt: skip
    return page


@router.get(PAGE)
def open_page(
    request_id: UUID, document_id: UUID, number: int, shared: Shared, person: Staff
) -> dict[str, Any]:
    with acting_as(shared.pool, person.id) as conn:
        page = find_page(conn, shared, person, request_id, document_id, number, "page_opened")
    return {"body": page["body"], "has_picture": page["object_key"] is not None}


@router.get(PAGE + "/picture")
def open_picture(
    request_id: UUID, document_id: UUID, number: int, shared: Shared, person: Staff
) -> Response:
    """A picture made by the reader. The original file never reaches the browser."""
    with acting_as(shared.pool, person.id) as conn:
        page = find_page(conn, shared, person, request_id, document_id, number, "picture_opened")
    if page["object_key"] is None:
        raise HTTPException(404, "This page has no picture.")
    return Response(
        shared.files.read(page["object_key"], page["key_name"]), media_type="image/jpeg"
    )
