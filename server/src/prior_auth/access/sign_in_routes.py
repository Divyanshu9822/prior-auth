from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response
from pydantic import BaseModel, Field

from prior_auth.access.mail import send_password_link
from prior_auth.access.passwords import problem_with
from prior_auth.access.sign_in import WrongPassword, ask_for_link, set_password, sign_in, sign_out
from prior_auth.api.context import (
    SESSION_COOKIE,
    Person,
    Shared,
    SignedIn,
    Source,
    Token,
    find_person,
    reads_ehr,
)
from prior_auth.db import acting_as
from prior_auth.demo.people import DEMO_PASSWORD, PEOPLE

router = APIRouter(tags=["sign in"])

Email = Annotated[str, Field(min_length=3, max_length=254)]
Password = Annotated[str, Field(min_length=1, max_length=1000)]


class Login(BaseModel):
    email: Email
    password: Password


class LinkRequest(BaseModel):
    email: Email


class NewPassword(BaseModel):
    token: Annotated[str, Field(min_length=20, max_length=200)]
    password: Password


def describe(person: Person) -> dict[str, object]:
    return {
        "id": person.id,
        "name": person.name,
        "email": person.email,
        "clinic": person.clinic,
        "roles": sorted(person.roles),
        "today": person.today,
    }


@router.get("/session")
def who_am_i(shared: Shared, source: Source, token: Token = None) -> dict[str, object]:
    """Also keeps the session alive while someone is reading a page."""
    person = find_person(shared, token, source)
    settings = shared.settings
    answer: dict[str, object] = {"mode": settings.mode, "person": None}
    if person:
        answer["person"] = describe(person)
        with acting_as(shared.pool, person.id) as conn:
            answer |= {"reads_ehr": reads_ehr(conn, settings), "searches": settings.searches}
    elif settings.mode == "demo":
        answer["demo"] = {
            "password": DEMO_PASSWORD,
            "people": [{"name": p.name, "email": p.email, "roles": p.roles} for p in PEOPLE],
        }
    return answer


@router.post("/session", status_code=204)
def start(login: Login, response: Response, shared: Shared, source: Source) -> None:
    try:
        token = sign_in(shared, login.email.strip(), login.password, source)
    except WrongPassword:
        raise HTTPException(
            401,
            "The email or password is incorrect. Try again. After several tries, wait a few minutes.",
        ) from None
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=shared.settings.secure_cookies,
        samesite="strict",
        path="/",
    )


@router.delete("/session", status_code=204)
def end(
    response: Response,
    shared: Shared,
    person: SignedIn,
    reason: Literal["button", "lock", "idle"] = "button",
) -> None:
    sign_out(shared, person, reason)
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.post("/password-links", status_code=202)
def forgot(
    ask: LinkRequest, background: BackgroundTasks, shared: Shared, source: Source
) -> dict[str, str]:
    """The work happens after the answer, so its speed does not reveal whether the email exists."""

    def send() -> None:
        if link := ask_for_link(shared, ask.email.strip(), source):
            send_password_link(shared.settings, *link)

    background.add_task(send)
    return {"message": "If this email has an account, a link is on its way."}


@router.post("/password", status_code=204)
def choose_password(new: NewPassword, shared: Shared, source: Source) -> None:
    if problem := problem_with(new.password):
        raise HTTPException(422, problem)
    if not set_password(shared, new.token, new.password, source):
        raise HTTPException(410, "This link was already used or has expired. Ask for a new one.")
