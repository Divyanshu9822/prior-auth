"""What the checklist screens and the library share: drafts, policies and their history entries."""

import hashlib
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from psycopg.errors import CheckViolation, InsufficientPrivilege, RestrictViolation
from pydantic import BaseModel, Field, StringConstraints

from prior_auth.api.context import ONE_LINE, Person, Services, note
from prior_auth.db import Conn, acting_as

BY_HAND = "Added by staff. The policy's own text was not copied."


def text(longest: int, pattern: str | None = ONE_LINE) -> Any:
    return StringConstraints(
        strip_whitespace=True, min_length=1, max_length=longest, pattern=pattern
    )


Name = Annotated[str, text(120)]
Heading = Annotated[str, text(80)]
Sentence = Annotated[str, text(2000, None)]


class PolicyVersion(BaseModel):
    label: Annotated[str, text(40)]
    effective_from: date
    source_url: Annotated[str, Field(pattern=r"^https://[^\s]+$", max_length=500)]


class Limits(BaseModel):
    answer_days: Annotated[int, Field(ge=1, le=365)]
    approval_days: Annotated[int, Field(ge=1, le=3650)]


def treatment_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or name


@contextmanager
def changing(shared: Services, person: Person) -> Iterator[Conn]:
    try:
        with acting_as(shared.pool, person.id) as conn:
            yield conn
    except RestrictViolation:
        raise HTTPException(
            409, "This version can no longer be changed, or has no rules yet."
        ) from None
    except CheckViolation, InsufficientPrivilege:
        raise HTTPException(403, "Someone else must approve what you wrote.") from None


def log(conn: Conn, shared: Services, person: Person, action: str, checklist: UUID) -> None:
    note(
        conn, shared, person, "checklist", action, target_kind="checklist", target_id=checklist
    )  # fmt: skip


def add_policy_version(conn: Conn, policy_id: UUID, new: PolicyVersion) -> UUID:
    """Returns the one already saved when it is the same."""
    same = f"{new.label}\n{new.effective_from}\n{new.source_url}"
    digest = hashlib.sha256(same.encode()).digest()
    known = conn.execute(
        "select id from policy_version where policy_id = %s and content_sha256 = %s",
        [policy_id, digest],
    ).fetchone()
    version: UUID = known["id"] if known else uuid4()
    if known:
        return version
    conn.execute(
        """insert into policy_version
             (id, policy_id, label, effective_from, content, content_sha256, source_url)
           values (%s, %s, %s, %s, %s, %s, %s)""",
        [
            version, policy_id, new.label, new.effective_from, BY_HAND,
            digest, new.source_url,
        ],
    )  # fmt: skip
    return version


def newest_policy(conn: Conn, checklist: UUID) -> UUID:
    row = conn.execute(
        """select v.id from policy_version v join checklist c on c.policy_id = v.policy_id
           where c.id = %s order by v.fetched_at desc, v.id desc limit 1""",
        [checklist],
    ).fetchone()
    assert row  # noqa: S101
    found: UUID = row["id"]
    return found


def open_version(conn: Conn, version: UUID, *states: str) -> UUID:
    """Returns the checklist, or explains why this version cannot be changed."""
    row = conn.execute(
        "select checklist_id, state from checklist_version where id = %s for update", [version]
    ).fetchone()
    if not row:
        raise HTTPException(404, "This version cannot be changed.")
    if row["state"] not in states:
        raise HTTPException(409, "Someone already moved this version on. Refresh to see it.")
    found: UUID = row["checklist_id"]
    return found


def copy_newest(conn: Conn, draft: UUID, checklist: UUID, person: Person) -> None:
    """Starts a draft from the newest version, with all of its rules."""
    conn.execute(
        """insert into checklist_version
             (id, checklist_id, clinic_id, number, based_on_id, library_edition, answer_days,
              approval_days, created_by)
           select %s, checklist_id, clinic_id, number + 1, id, library_edition, answer_days,
             approval_days, %s
           from checklist_version where checklist_id = %s order by number desc limit 1""",
        [draft, person.id, checklist],
    )
    conn.execute(
        """insert into checklist_item
             (version_id, item_key, position, section, title, wording, applies_to, rule, policy_version_id,
              policy_quote, retired)
           select v.id, i.item_key, i.position, i.section, i.title, i.wording, i.applies_to, i.rule,
             i.policy_version_id, i.policy_quote, i.retired
           from checklist_version v join checklist_item i on i.version_id = v.based_on_id
           where v.id = %s""",
        [draft],
    )
