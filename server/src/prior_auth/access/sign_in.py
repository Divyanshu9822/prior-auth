"""Signing in and out, and one-time password links."""

import secrets
from typing import Literal
from uuid import UUID

from prior_auth.access.passwords import hash_password, matches, token_hash
from prior_auth.api.context import Person, Services, note
from prior_auth.audit.chain import Entry, Result, record
from prior_auth.db import Conn, acting_as, become, nobody


class WrongPassword(Exception):
    """One message for every reason, so it does not reveal which accounts exist."""


def _check(shared: Services, email: str, password: str) -> tuple[UUID, UUID] | None:
    """Returns the person and clinic, or records the failure."""
    with nobody(shared.pool) as conn:
        row = conn.execute("select * from find_login(%s)", [email]).fetchone()
    if matches(row["password_hash"] if row else None, password) and row:
        return row["user_id"], row["clinic_id"]
    return None


def _record_failure(shared: Services, email: str, source: str | None) -> None:
    with nobody(shared.pool) as conn:
        row = conn.execute("select * from find_login(%s)", [email]).fetchone()
        paused = bool(row and row["paused_until"] and not row["password_hash"])
        result: Result = "refused" if paused else "failed"
        if row and not paused:
            conn.execute("select sign_in_failed(%s)", [row["user_id"]])
        record(
            conn,
            shared.settings.history_key,
            Entry(
                area="account",
                action="sign_in",
                actor_kind="system",
                clinic_id=row["clinic_id"] if row else None,
                target_kind="user" if row else None,
                target_id=row["user_id"] if row else None,
                source=source,
                result=result,
            ),
        )


def sign_in(shared: Services, email: str, password: str, source: str | None) -> str:
    """Returns the session token for the browser's cookie."""
    found = _check(shared, email, password)
    if not found:
        _record_failure(shared, email, source)
        raise WrongPassword
    user_id, clinic_id = found
    token = secrets.token_urlsafe(32)
    with acting_as(shared.pool, user_id) as conn:
        conn.execute("select start_session(%s)", [token_hash(token)])
        entry = Entry(
            area="account", action="sign_in", clinic_id=clinic_id, actor_id=user_id, source=source
        )
        record(conn, shared.settings.history_key, entry)
    return token


def sign_out(shared: Services, person: Person, reason: Literal["button", "lock", "idle"]) -> None:
    with acting_as(shared.pool, person.id) as conn:
        conn.execute("select end_session(%s)", [person.session])
        note(conn, shared, person, "account", f"sign_out:{reason}")


def confirm_password(shared: Services, person: Person, password: str) -> None:
    """Asks for the signed-in person's own password again before a sensitive change."""
    found = _check(shared, person.email, password)
    if not found or found[0] != person.id:
        with acting_as(shared.pool, person.id) as conn:
            conn.execute("select sign_in_failed(%s)", [person.id])
            note(conn, shared, person, "account", "confirm_password", result="failed")
        raise WrongPassword


def new_link(conn: Conn, email: str) -> tuple[str, Literal["invite", "reset"], str] | None:
    """Returns the address, purpose and token to send, or nothing if no link may be made."""
    token = secrets.token_urlsafe(32)
    row = conn.execute(
        "select * from make_password_link(%s, %s)", [email, token_hash(token)]
    ).fetchone()
    return (row["email"], row["purpose"], token) if row else None


def ask_for_link(
    shared: Services, email: str, source: str | None
) -> tuple[str, Literal["invite", "reset"], str] | None:
    with nobody(shared.pool) as conn:
        link = new_link(conn, email)
        person = conn.execute("select * from find_login(%s)", [email]).fetchone() if link else None
        record(
            conn,
            shared.settings.history_key,
            Entry(
                area="account",
                action="password_link_asked",
                actor_kind="system",
                clinic_id=person["clinic_id"] if person else None,
                target_kind="user" if person else None,
                target_id=person["user_id"] if person else None,
                source=source,
                result="ok" if link else "refused",
            ),
        )
    return link


def set_password(shared: Services, token: str, password: str, source: str | None) -> bool:
    """Uses up the link. Everyone signed in as this person is signed out."""
    new_hash = hash_password(password)
    with nobody(shared.pool) as conn:
        row = conn.execute(
            "select use_password_link(%s, %s) as id", [token_hash(token), new_hash]
        ).fetchone()
        if not row or not row["id"]:
            return False
        become(conn, row["id"])
        clinic = conn.execute("select my_clinic() as id").fetchone()
        entry = Entry(
            area="account",
            action="password_set",
            clinic_id=clinic["id"] if clinic else None,
            actor_id=row["id"],
            source=source,
        )
        record(conn, shared.settings.history_key, entry)
    return True
