"""Signing in and out, and one-time password links."""

import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal

from prior_auth.access.passwords import hash_password, matches, token_hash
from prior_auth.api.context import Person, Services, note
from prior_auth.audit.chain import Entry, Result, record
from prior_auth.db import Conn, acting_as, become, nobody


class WrongPassword(Exception):
    """One message for every reason, so it does not reveal which accounts exist."""


def _find(conn: Conn, email: str) -> dict[str, Any] | None:
    """Locks the account until the transaction ends, so tries are counted one at a time."""
    return conn.execute("select * from find_login(%s)", [email]).fetchone()


def _count_failure(conn: Conn, account: dict[str, Any]) -> Result:
    if account["paused_until"] and not account["password_hash"]:
        return "refused"
    conn.execute("select sign_in_failed(%s)", [account["user_id"]])
    return "failed"


def sign_in(shared: Services, email: str, password: str, source: str | None) -> str:
    """Returns the session token for the browser's cookie."""
    key = shared.settings.history_key
    with nobody(shared.pool) as conn:
        account = _find(conn, email)
        stored = account["password_hash"] if account else None
        if account and stored and matches(stored, password):
            token = secrets.token_urlsafe(32)
            become(conn, account["user_id"])
            conn.execute("select start_session(%s)", [token_hash(token)])
            entry = Entry(
                area="account",
                action="sign_in",
                clinic_id=account["clinic_id"],
                actor_id=account["user_id"],
                source=source,
            )
            record(conn, key, entry)
            return token
        entry = Entry(
            area="account",
            action="sign_in",
            actor_kind="system",
            clinic_id=account["clinic_id"] if account else None,
            target_kind="user" if account else None,
            target_id=account["user_id"] if account else None,
            source=source,
            result=_count_failure(conn, account) if account else "failed",
        )
        record(conn, key, entry)
    if not stored:
        # Takes as long as a real check, so the time does not reveal which accounts exist.
        matches(None, password)
    raise WrongPassword


def sign_out(shared: Services, person: Person, reason: Literal["button", "lock", "idle"]) -> None:
    with acting_as(shared.pool, person.id) as conn:
        conn.execute("select end_session(%s)", [person.session])
        note(conn, shared, person, "account", f"sign_out:{reason}")


@contextmanager
def confirmed(shared: Services, person: Person, password: str) -> Iterator[Conn]:
    """A transaction that may change someone's access, once the person's own password is checked."""
    with acting_as(shared.pool, person.id) as conn:
        account = _find(conn, person.email)
        stored = account["password_hash"] if account else None
        right = bool(stored) and matches(stored, password)
        if right:
            conn.execute("select password_confirmed(%s)", [person.session])
            yield conn
        elif account:
            result = _count_failure(conn, account)
            note(conn, shared, person, "account", "confirm_password", result=result)
    if not right:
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
        person = _find(conn, email) if link else None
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
