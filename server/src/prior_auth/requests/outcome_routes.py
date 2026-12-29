from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import Field, StringConstraints

from prior_auth.api.context import Shared
from prior_auth.requests import outcome
from prior_auth.requests.review_routes import Seen, Specialist, show

router = APIRouter(tags=["outcome"])


class Submission(Seen):
    method: Literal["portal", "fax", "mail", "esmd"]
    sent_on: date
    expedited: bool = False


class Decision(Seen):
    outcome: Literal["approved", "partly_approved", "not_approved", "rejected"]
    decided_on: date
    tracking_number: Annotated[
        str | None, StringConstraints(strip_whitespace=True, max_length=60)
    ] = None
    reasons: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=2000)] = None


class Again(Seen):
    items: Annotated[list[UUID], Field(max_length=100)]


class Planned(Seen):
    planned_on: date


class Closing(Seen):
    why: Literal["treated", "canceled", "not_needed", "started_by_mistake"]


@router.post("/requests/{request_id}/submission")
def mark_sent(
    request_id: UUID, sent: Submission, shared: Shared, person: Specialist
) -> dict[str, Any]:
    outcome.mark_sent(
        shared,
        person,
        request_id,
        sent.version,
        sent.method,
        sent.sent_on,
        expedited=sent.expedited,
    )
    return show(shared, person, request_id)


@router.post("/requests/{request_id}/decision")
def decide(request_id: UUID, sent: Decision, shared: Shared, person: Specialist) -> dict[str, Any]:
    outcome.record_answer(
        shared, person, request_id, sent.version, sent.outcome, sent.decided_on,
        sent.tracking_number or None, sent.reasons or None,
    )  # fmt: skip
    return show(shared, person, request_id)


@router.post("/requests/{request_id}/next-try", status_code=201)
def next_try(request_id: UUID, sent: Again, shared: Shared, person: Specialist) -> dict[str, UUID]:
    return {"id": outcome.next_try(shared, person, request_id, sent.version, sent.items)}


@router.post("/requests/{request_id}/planned-date")
def plan(request_id: UUID, sent: Planned, shared: Shared, person: Specialist) -> dict[str, Any]:
    outcome.plan(shared, person, request_id, sent.version, sent.planned_on)
    return show(shared, person, request_id)


@router.post("/requests/{request_id}/close")
def close(request_id: UUID, sent: Closing, shared: Shared, person: Specialist) -> dict[str, Any]:
    outcome.close(shared, person, request_id, sent.version, sent.why)
    return show(shared, person, request_id)
