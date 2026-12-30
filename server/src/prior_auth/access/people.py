"""Managing accounts. Every change needs the administrator's own password again."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from psycopg.errors import CheckViolation, InsufficientPrivilege, UniqueViolation
from pydantic import BaseModel, Field

from prior_auth.access.mail import send_password_link
from prior_auth.access.sign_in import WrongPassword, confirmed, new_link
from prior_auth.api.context import Person, Services, Shared, SignedIn, needs, note
from prior_auth.db import Conn, acting_as

router = APIRouter(tags=["people"])

Role = Literal["specialist", "manager", "administrator"]
Administrator = Annotated[Person, Depends(needs("administrator"))]


class Confirmed(BaseModel):
    """Any change to someone's access carries the administrator's password."""

    confirm: Annotated[str, Field(min_length=1, max_length=1000)]


class NewPerson(Confirmed):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    email: Annotated[str, Field(pattern=r"^[^@\s]+@[^@\s]+$", max_length=254)]
    roles: Annotated[list[Role], Field(min_length=1)]


class RoleChange(BaseModel):
    user_id: UUID
    role: Role
    give: bool


class RoleChanges(Confirmed):
    changes: Annotated[list[RoleChange], Field(min_length=1, max_length=200)]


class Active(Confirmed):
    active: bool


@contextmanager
def changing(shared: Services, admin: Person, password: str) -> Iterator[Conn]:
    """A transaction for one change to someone's access, with every refusal in plain words."""
    try:
        with confirmed(shared, admin, password) as conn:
            yield conn
    except WrongPassword:
        raise HTTPException(422, "That password is incorrect. Nothing was changed.") from None
    except CheckViolation:
        raise HTTPException(
            422, "A System Administrator cannot have another role. Nothing was changed."
        ) from None
    except InsufficientPrivilege:
        raise HTTPException(404, "This person is not in your clinic.") from None


@router.get("/people")
def list_people(shared: Shared, person: SignedIn) -> list[dict[str, object]]:
    """Everyone can see names, to know who owns a request. Only administrators see the rest."""
    with acting_as(shared.pool, person.id) as conn:
        rows = conn.execute(
            """select u.id, u.name, u.email, u.active,
                 array(select role from user_role where user_id = u.id order by role) as roles
               from app_user u order by u.name"""
        ).fetchall()
    if "administrator" in person.roles:
        return rows
    return [{"id": r["id"], "name": r["name"], "roles": r["roles"]} for r in rows if r["active"]]


@router.post("/people", status_code=201)
def add_person(
    new: NewPerson, background: BackgroundTasks, shared: Shared, admin: Administrator
) -> dict[str, UUID]:
    user_id = uuid4()
    try:
        with changing(shared, admin, new.confirm) as conn:
            conn.execute(
                "insert into app_user (id, clinic_id, name, email) values (%s, %s, %s, %s)",
                [user_id, admin.clinic_id, new.name.strip(), new.email.strip()],
            )
            for role in sorted(set(new.roles)):
                conn.execute("insert into user_role values (%s, %s)", [user_id, role])
            link = new_link(conn, new.email.strip())
            note(
                conn, shared, admin, "account", "person_added",
                target_kind="user", target_id=user_id,
            )  # fmt: skip
            for role in sorted(set(new.roles)):
                note(
                    conn, shared, admin, "account", f"role_given:{role}",
                    target_kind="user", target_id=user_id,
                )  # fmt: skip
    except UniqueViolation:
        raise HTTPException(409, "This email already has an account.") from None
    if link:
        background.add_task(send_password_link, shared.settings, *link)
    return {"id": user_id}


@router.post("/people/roles", status_code=204)
def change_roles(wanted: RoleChanges, shared: Shared, admin: Administrator) -> None:
    if any(change.user_id == admin.id for change in wanted.changes):
        raise HTTPException(403, "Another administrator must change your roles.")
    with changing(shared, admin, wanted.confirm) as conn:
        # Removals first, so swapping one role for another works in one save.
        for change in sorted(wanted.changes, key=lambda change: change.give):
            command = (
                "insert into user_role values (%s, %s) on conflict do nothing"
                if change.give
                else "delete from user_role where user_id = %s and role = %s"
            )
            if conn.execute(command, [change.user_id, change.role]).rowcount:
                action = "role_given" if change.give else "role_removed"
                note(
                    conn, shared, admin, "account", f"{action}:{change.role}",
                    target_kind="user", target_id=change.user_id,
                )  # fmt: skip


@router.post("/people/{user_id}/active", status_code=204)
def switch_account(user_id: UUID, wanted: Active, shared: Shared, admin: Administrator) -> None:
    if user_id == admin.id:
        raise HTTPException(403, "Another administrator must switch off your account.")
    with changing(shared, admin, wanted.confirm) as conn:
        done = conn.execute(
            "update app_user set active = %s where id = %s", [wanted.active, user_id]
        ).rowcount
        if not done:
            raise HTTPException(404, "This person is not in your clinic.")
        action = "account_on" if wanted.active else "account_off"
        note(conn, shared, admin, "account", action, target_kind="user", target_id=user_id)


@router.post("/people/{user_id}/password-link", status_code=202)
def send_link(
    user_id: UUID,
    wanted: Confirmed,
    background: BackgroundTasks,
    shared: Shared,
    admin: Administrator,
) -> dict[str, str]:
    with changing(shared, admin, wanted.confirm) as conn:
        row = conn.execute(
            "select email from app_user where id = %s and active", [user_id]
        ).fetchone()
        link = new_link(conn, row["email"]) if row else None
        if not link:
            raise HTTPException(404, "This person has no active account in your clinic.")
        note(
            conn, shared, admin, "account", f"password_link_sent:{link[1]}",
            target_kind="user", target_id=user_id,
        )  # fmt: skip
    background.add_task(send_password_link, shared.settings, *link)
    return {"message": "The link was sent to the person's own email."}
