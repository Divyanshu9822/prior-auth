from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from prior_auth.api.context import Person, Shared, needs, note
from prior_auth.db import acting_as
from prior_auth.requests.overview import overview
from prior_auth.requests.worklist import find_work

router = APIRouter(tags=["requests"])

Staff = Annotated[Person, Depends(needs("specialist", "manager"))]
Manager = Annotated[Person, Depends(needs("manager"))]


class After(BaseModel):
    due: date
    id: UUID


class Search(BaseModel):
    view: Literal["todo", "waiting", "approved", "all"] = "todo"
    mine: bool = False
    text: Annotated[str | None, Field(max_length=100)] = None
    after: After | None = None


class Assignee(BaseModel):
    user_id: UUID
    version: int


@router.post("/requests/search")
def search(wanted: Search, shared: Shared, person: Staff) -> dict[str, Any]:
    """A POST, so a patient's name never ends up in an address or a server log."""
    text = (wanted.text or "").strip() or None
    with acting_as(shared.pool, person.id) as conn:
        found = find_work(
            conn,
            today=person.today,
            view=wanted.view,
            owner=person.id if wanted.mine else None,
            search=text,
            after=(wanted.after.due, wanted.after.id) if wanted.after else None,
        )
        note(conn, shared, person, "access", "patients_searched" if text else "work_list_viewed")
    return found


@router.get("/overview")
def show_overview(shared: Shared, manager: Manager) -> dict[str, Any]:
    with acting_as(shared.pool, manager.id) as conn:
        found = overview(conn, manager.today)
        note(conn, shared, manager, "access", "overview_viewed")
    return found


@router.patch("/requests/{request_id}/assignee", status_code=204)
def assign(request_id: UUID, wanted: Assignee, shared: Shared, manager: Manager) -> None:
    with acting_as(shared.pool, manager.id) as conn:
        able = conn.execute(
            """select from app_user u join user_role r on r.user_id = u.id
               where u.id = %s and u.active and r.role = 'specialist'""",
            [wanted.user_id],
        ).fetchone()
        if able is None:
            raise HTTPException(422, "Requests can only be assigned to an active specialist.")
        row = conn.execute(
            """update request set assigned_to = %s, version = version + 1
               where id = %s and version = %s returning patient_id""",
            [wanted.user_id, request_id, wanted.version],
        ).fetchone()
        if row is None:
            raise HTTPException(409, "Someone else changed this request. Refresh and try again.")
        note(
            conn, shared, manager, "request", "assigned",
            request_id=request_id, patient_id=row["patient_id"],
            target_kind="user", target_id=wanted.user_id,
        )  # fmt: skip
