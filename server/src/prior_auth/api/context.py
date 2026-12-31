"""What every request needs: the services, who is asking, and where from."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from ipaddress import ip_address
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Cookie, Depends, Header, HTTPException, Request

from prior_auth.access.passwords import token_hash
from prior_auth.audit.chain import Area, Entry, Result, record
from prior_auth.config import Settings
from prior_auth.db import Conn, Pool, acting_as, become, nobody
from prior_auth.documents.files import FileStore

SESSION_COOKIE = "prior_auth_session"

# For names and titles. A line break in one could make a page of the package impossible to lay out.
ONE_LINE = r"^[^\r\n]*$"


@dataclass(frozen=True, slots=True)
class Services:
    settings: Settings
    pool: Pool
    files: FileStore


@dataclass(frozen=True, slots=True)
class Person:
    id: UUID
    clinic_id: UUID
    clinic: str
    time_zone: str
    name: str
    email: str
    roles: frozenset[str]
    session: bytes
    source: str | None

    @property
    def today(self) -> date:
        return self.day_of(datetime.now(UTC))

    def day_of(self, moment: datetime) -> date:
        """The day it was at the clinic."""
        return moment.astimezone(ZoneInfo(self.time_zone)).date()


def reads_ehr(conn: Conn, settings: Settings) -> bool:
    """Whether this person's clinic has an EHR, set up on the screen or on the server."""
    if settings.reads_ehr:
        return True
    row = conn.execute("select has_ehr() as found").fetchone()
    return bool(row and row["found"])


def services(request: Request) -> Services:
    found: Services = request.app.state.services
    return found


def source_of(request: Request) -> str | None:
    """The computer the request came from, when it is a real address."""
    try:
        return str(ip_address(request.client.host)) if request.client else None
    except ValueError:
        return None


Shared = Annotated[Services, Depends(services)]
Source = Annotated[str | None, Depends(source_of)]
Token = Annotated[str | None, Cookie(alias=SESSION_COOKIE)]


def find_person(
    shared: Services, token: str | None, source: str | None, *, active: bool = True
) -> Person | None:
    if not token:
        return None
    session = token_hash(token)
    with nobody(shared.pool) as conn:
        row = conn.execute("select find_session(%s, %s) as id", [session, active]).fetchone()
        if not row or not row["id"]:
            return None
        become(conn, row["id"])
        found = conn.execute(
            """select u.id, u.clinic_id, c.name as clinic, c.time_zone, u.name, u.email,
                 array(select role from user_role where user_id = u.id) as roles
               from app_user u join clinic c on c.id = u.clinic_id where u.id = my_id()"""
        ).fetchone()
    if not found:
        return None
    return Person(**{**found, "roles": frozenset(found["roles"])}, session=session, source=source)


def signed_in(
    shared: Shared,
    source: Source,
    token: Token = None,
    by_itself: Annotated[str | None, Header(alias="X-By-Itself")] = None,
) -> Person:
    """A screen that asks by itself does not count as someone using it, so the session still ends."""
    person = find_person(shared, token, source, active=by_itself is None)
    if not person:
        raise HTTPException(401, "Sign in to continue.")
    return person


SignedIn = Annotated[Person, Depends(signed_in)]


def needs(*roles: str) -> Callable[[Services, Person], Person]:
    """The database checks roles too. This gives a clear answer and records the refusal."""

    def check(shared: Shared, person: SignedIn) -> Person:
        if person.roles.isdisjoint(roles):
            with acting_as(shared.pool, person.id) as conn:
                note(conn, shared, person, "account", "refused_by_role", result="refused")
            raise HTTPException(403, "Your role does not allow this.")
        return person

    return check


def note(
    conn: Conn,
    shared: Services,
    person: Person,
    area: Area,
    action: str,
    *,
    target_kind: str | None = None,
    target_id: UUID | None = None,
    patient_id: UUID | None = None,
    request_id: UUID | None = None,
    result: Result = "ok",
) -> None:
    """Adds a history entry in this person's name."""
    entry = Entry(
        area=area,
        action=action,
        clinic_id=person.clinic_id,
        actor_id=person.id,
        target_kind=target_kind,
        target_id=target_id,
        patient_id=patient_id,
        request_id=request_id,
        source=person.source,
        result=result,
    )
    record(conn, shared.settings.history_key, entry)
