from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from prior_auth.api.context import Person, Services, Shared, needs, note
from prior_auth.audit.routes import ENTRIES
from prior_auth.db import acting_as
from prior_auth.requests.review import Review, load, patient_of, reviewing
from prior_auth.requests.routes import Staff

router = APIRouter(tags=["review"])

Specialist = Annotated[Person, Depends(needs("specialist"))]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Seen(BaseModel):
    """The version on the person's screen."""

    version: int


class Confirmed(Seen):
    proof_id: UUID | None = None


class Wrong(Seen):
    why: Literal["not_supported", "newer_note", "other_topic", "other_patient"]


class NotNeeded(Seen):
    reason: Short


class NewProof(Seen):
    document_id: UUID
    page: Annotated[int, Field(ge=1)]
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
    value: Short


class Question(Seen):
    wording: Long
    items: Annotated[list[UUID], Field(min_length=1, max_length=50)]


class Ended(Seen):
    outcome: Literal["cannot_confirm", "withdrawn"]


def show(shared: Services, person: Person, request_id: UUID) -> dict[str, Any]:
    with acting_as(shared.pool, person.id) as conn:
        return load(conn, person, request_id)


@router.get("/requests/{request_id}")
def open_request(request_id: UUID, shared: Shared, person: Staff) -> dict[str, Any]:
    with acting_as(shared.pool, person.id) as conn:
        found = load(conn, person, request_id)
        note(
            conn, shared, person, "access", "request_opened",
            request_id=request_id, patient_id=patient_of(conn, request_id),
        )  # fmt: skip
    return found


@router.get("/requests/{request_id}/history")
def history(request_id: UUID, shared: Shared, person: Staff) -> list[dict[str, Any]]:
    """Specialists see the work done. Managers also see who looked."""
    with acting_as(shared.pool, person.id) as conn:
        patient_of(conn, request_id)
        conn.execute("select set_config('app.request_id', %s, true)", [str(request_id)])
        return conn.execute(
            ENTRIES + "where e.request_id = %s order by e.id desc limit 500", [request_id]
        ).fetchall()


@router.get("/requests/{request_id}/documents/{document_id}/pages/{number}")
def open_page(
    request_id: UUID, document_id: UUID, number: int, shared: Shared, person: Staff
) -> dict[str, Any]:
    with acting_as(shared.pool, person.id) as conn:
        patient = patient_of(conn, request_id)
        page = conn.execute(
            """select p.body, d.usable from document_page p join document d on d.id = p.document_id
               where p.document_id = %s and p.number = %s and p.patient_id = %s""",
            [document_id, number, patient],
        ).fetchone()
        if not page:
            raise HTTPException(404, "This page does not exist.")
        elses = page["usable"] == "wrong_patient"
        if elses and "specialist" not in person.roles:
            raise HTTPException(403, "Only a specialist can open a page of another patient.")
        note(
            conn, shared, person, "access", "other_page_opened" if elses else "page_opened",
            request_id=request_id, patient_id=patient,
            target_kind="document", target_id=document_id,
        )  # fmt: skip
    return {"body": page["body"]}


def change(
    shared: Services, person: Person, request_id: UUID, seen: Seen, act: Any
) -> dict[str, Any]:
    with reviewing(shared, person, request_id, seen.version) as review:
        act(review)
    return show(shared, person, request_id)


ITEM = "/requests/{request_id}/items/{item_id}"


@router.post(ITEM + "/confirm")
def confirm(
    request_id: UUID, item_id: UUID, sent: Confirmed, shared: Shared, person: Specialist
) -> dict[str, Any]:
    def act(review: Review) -> None:
        review.confirm(item_id, sent.proof_id)

    return change(shared, person, request_id, sent, act)


@router.post(ITEM + "/reject")
def reject(
    request_id: UUID, item_id: UUID, sent: Wrong, shared: Shared, person: Specialist
) -> dict[str, Any]:
    def act(review: Review) -> None:
        review.reject(item_id, sent.why)

    return change(shared, person, request_id, sent, act)


@router.post(ITEM + "/reopen")
def reopen(
    request_id: UUID, item_id: UUID, sent: Seen, shared: Shared, person: Specialist
) -> dict[str, Any]:
    def act(review: Review) -> None:
        review.reopen(item_id)

    return change(shared, person, request_id, sent, act)


@router.post(ITEM + "/not-needed")
def not_needed(
    request_id: UUID, item_id: UUID, sent: NotNeeded, shared: Shared, person: Specialist
) -> dict[str, Any]:
    def act(review: Review) -> None:
        review.not_needed(item_id, sent.reason)

    return change(shared, person, request_id, sent, act)


@router.post(ITEM + "/proof")
def add_proof(
    request_id: UUID, item_id: UUID, sent: NewProof, shared: Shared, person: Specialist
) -> dict[str, Any]:
    def act(review: Review) -> None:
        review.add_proof(item_id, sent.document_id, sent.page, sent.quote, sent.value)

    return change(shared, person, request_id, sent, act)


@router.post(ITEM + "/end-question")
def end_question(
    request_id: UUID, item_id: UUID, sent: Ended, shared: Shared, person: Specialist
) -> dict[str, Any]:
    def act(review: Review) -> None:
        review.end_question(item_id, sent.outcome)

    return change(shared, person, request_id, sent, act)


@router.post("/requests/{request_id}/questions")
def ask(request_id: UUID, sent: Question, shared: Shared, person: Specialist) -> dict[str, Any]:
    def act(review: Review) -> None:
        review.ask(sent.items, sent.wording)

    return change(shared, person, request_id, sent, act)
