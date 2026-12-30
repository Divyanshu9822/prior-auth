"""Ready-made checklists, read from files so they can be updated without a new release.
A clinic starts from one, and still has to approve it like any other draft."""

import logging
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from prior_auth.api.context import Person, Shared, SignedIn
from prior_auth.checklists.drafts import (
    Heading,
    Limits,
    Name,
    PolicyVersion,
    Sentence,
    add_policy_version,
    changing,
    copy_newest,
    log,
    text,
    treatment_key,
)
from prior_auth.checklists.routes import Editor
from prior_auth.db import Conn, acting_as
from prior_auth.proof.rules import Check

logger = logging.getLogger(__name__)
router = APIRouter(tags=["checklists"])

Key = Annotated[str, Field(pattern=r"^[a-z0-9_-]{1,80}$")]


class LibraryPolicy(PolicyVersion):
    code: Annotated[str, text(40)]
    title: Annotated[str, text(200)]


class LibraryRule(BaseModel):
    key: Key
    section: Heading
    title: Heading
    wording: Sentence
    applies_to: Literal["first", "repeat", "both"]
    source: Annotated[str, text(40)]
    check: Check | None = None

    def saved(self) -> dict[str, Any]:
        check = {"check": self.check.model_dump(exclude_defaults=True)} if self.check else {}
        return {"source": self.source, "library": True, **check}


class LibraryChecklist(Limits):
    id: Key
    edition: Annotated[int, Field(ge=1)]
    name: Name
    payer: Name
    region: Name
    covers: Name
    policy: LibraryPolicy
    rules: Annotated[list[LibraryRule], Field(min_length=1)]


def read_library(folder: Path) -> dict[str, LibraryChecklist]:
    """A file with a mistake is left out, so it cannot take the others down."""
    found = {}
    for path in sorted(folder.glob("*.json")):
        try:
            checklist = LibraryChecklist.model_validate_json(path.read_bytes())
            found[checklist.id] = checklist
        except (OSError, ValidationError) as error:
            logger.error("Library file %s was skipped: %s", path.name, error)
    return found


@router.get("/checklist-library")
def list_library(shared: Shared, person: SignedIn) -> list[dict[str, Any]]:
    with acting_as(shared.pool, person.id) as conn:
        rows = conn.execute(
            """select c.library_id, c.id, max(v.library_edition) as edition
               from checklist c join checklist_version v on v.checklist_id = c.id
               where c.library_id is not null group by c.id"""
        ).fetchall()
    ours = {row["library_id"]: row for row in rows}
    return [
        {
            **item.model_dump(include={"id", "name", "payer", "region", "covers", "edition"}),
            "policy_code": item.policy.code,
            "rules": len(item.rules),
            "checklist_id": ours[item.id]["id"] if item.id in ours else None,
            "newer": item.id in ours and item.edition > ours[item.id]["edition"],
        }
        for item in read_library(shared.settings.library_dir).values()
    ]


@router.post("/checklist-library/{library_id}", status_code=201)
def use_library(library_id: Key, shared: Shared, person: Editor) -> dict[str, UUID]:
    """Starts a draft: a new checklist, or an update that keeps the rules the clinic added."""
    item = read_library(shared.settings.library_dir).get(library_id)
    if not item:
        raise HTTPException(404, "This checklist is not in the library.")
    draft = uuid4()
    try:
        with changing(shared, person) as conn:
            row = conn.execute(
                """select c.id, c.policy_id, max(v.library_edition) as edition
                   from checklist c join checklist_version v on v.checklist_id = c.id
                   where c.library_id = %s group by c.id""",
                [library_id],
            ).fetchone()
            if row and row["edition"] >= item.edition:
                raise HTTPException(409, "Your clinic already has this edition.")
            if row:
                checklist, policy = row["id"], row["policy_id"]
                copy_newest(conn, draft, checklist, person)
            else:
                checklist, policy = add_from_library(conn, item, draft, person)
            conn.execute(
                """update checklist_version set library_edition = %s, answer_days = %s,
                     approval_days = %s where id = %s""",
                [item.edition, item.answer_days, item.approval_days, draft],
            )
            write_rules(conn, item, draft, policy)
            action = "library_update_started" if row else "library_used"
            log(conn, shared, person, action, checklist)
    except UniqueViolation:
        raise HTTPException(
            409, "Finish the open draft first, or this treatment already has a checklist here."
        ) from None
    return {"id": checklist}


def add_from_library(
    conn: Conn, item: LibraryChecklist, draft: UUID, person: Person
) -> tuple[UUID, UUID]:
    checklist, policy = uuid4(), uuid4()
    known = conn.execute("select id from policy where code = %s", [item.policy.code]).fetchone()
    if known:
        policy = known["id"]
    else:
        conn.execute(
            """insert into policy (id, clinic_id, code, title, region)
               values (%s, %s, %s, %s, %s)""",
            [policy, person.clinic_id, item.policy.code, item.policy.title, item.region],
        )
    conn.execute(
        """insert into checklist (id, clinic_id, treatment, region, name, payer, policy_id, library_id)
           values (%s, %s, %s, %s, %s, %s, %s, %s)""",
        [
            checklist, person.clinic_id, treatment_key(item.name), item.region, item.name,
            item.payer, policy, item.id,
        ],
    )  # fmt: skip
    conn.execute(
        """insert into checklist_version
             (id, checklist_id, clinic_id, number, answer_days, approval_days, created_by)
           values (%s, %s, %s, 1, %s, %s, %s)""",
        [draft, checklist, person.clinic_id, item.answer_days, item.approval_days, person.id],
    )
    return checklist, policy


def write_rules(conn: Conn, item: LibraryChecklist, draft: UUID, policy: UUID) -> None:
    """Library rules follow the library. A rule the library dropped is retired, never removed."""
    policy_version = add_policy_version(conn, policy, item.policy)
    for position, rule in enumerate(item.rules, 1):
        conn.execute(
            """insert into checklist_item (version_id, item_key, position, section, title,
                 wording, applies_to, rule, policy_version_id)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (version_id, item_key) do update set section = excluded.section,
                 title = excluded.title, wording = excluded.wording,
                 applies_to = excluded.applies_to, rule = excluded.rule,
                 policy_version_id = excluded.policy_version_id""",
            [
                draft, rule.key, position, rule.section, rule.title, rule.wording, rule.applies_to,
                Jsonb(rule.saved()), policy_version,
            ],
        )  # fmt: skip
    conn.execute(
        """update checklist_item set retired = true
           where version_id = %s and (rule ->> 'library')::boolean and item_key <> all (%s)""",
        [draft, [rule.key for rule in item.rules]],
    )
