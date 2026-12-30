"""Treatments and their checklists. Staff write them on screen, and a second person approves.
An approved version never changes. A new draft starts as a copy of the newest one."""

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from prior_auth.api.context import Person, Shared, SignedIn, needs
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
    newest_policy,
    open_version,
    text,
    treatment_key,
)
from prior_auth.db import acting_as
from prior_auth.policies.changes import undecided

router = APIRouter(tags=["checklists"])

Editor = Annotated[Person, Depends(needs("specialist", "manager"))]
Manager = Annotated[Person, Depends(needs("manager"))]


class NewChecklist(Limits):
    name: Name
    payer: Name
    region: Name
    policy_code: Annotated[str, text(40)]
    policy_title: Annotated[str, text(200)]
    policy: PolicyVersion


class NewDraft(BaseModel):
    """Carries the policy when the payer published a new one."""

    policy: PolicyVersion | None = None


class Rule(BaseModel):
    section: Heading
    title: Heading
    wording: Sentence
    policy_quote: Sentence | None = None
    applies_to: Literal["first", "repeat", "both"]


class ChangedRule(Rule):
    retired: bool = False


class Approval(BaseModel):
    effective_from: date


@router.get("/checklists")
def list_checklists(shared: Shared, person: SignedIn) -> list[dict[str, Any]]:
    with acting_as(shared.pool, person.id) as conn:
        return conn.execute(
            """select c.id, c.name, c.payer, c.region, p.code as policy_code,
                 now.number as in_use, now.effective_from, next.state as open_state,
                 next.number as open_number, c.order_codes <> '{}' as has_order_codes
               from checklist c
               join policy p on p.id = c.policy_id
               left join lateral (
                 select number, effective_from from checklist_version
                 where checklist_id = c.id and state = 'approved' and effective_from <= %s
                 order by effective_from desc limit 1
               ) now on true
               left join checklist_version next on next.checklist_id = c.id and next.state <> 'approved'
               order by c.name, c.region""",
            [person.today],
        ).fetchall()


@router.post("/checklists", status_code=201)
def add_checklist(new: NewChecklist, shared: Shared, person: Editor) -> dict[str, UUID]:
    checklist, policy = uuid4(), uuid4()
    treatment = treatment_key(new.name)
    try:
        with changing(shared, person) as conn:
            known = conn.execute(
                "select id from policy where code = %s", [new.policy_code]
            ).fetchone()
            if known:
                policy = known["id"]
            else:
                conn.execute(
                    """insert into policy (id, clinic_id, code, title, region)
                       values (%s, %s, %s, %s, %s)""",
                    [policy, person.clinic_id, new.policy_code, new.policy_title, new.region],
                )
            conn.execute(
                """insert into checklist (id, clinic_id, treatment, region, name, payer, policy_id)
                   values (%s, %s, %s, %s, %s, %s, %s)""",
                [
                    checklist, person.clinic_id, treatment, new.region, new.name, new.payer, policy,
                ],
            )  # fmt: skip
            conn.execute(
                """insert into checklist_version
                     (checklist_id, clinic_id, number, answer_days, approval_days, created_by)
                   values (%s, %s, 1, %s, %s, %s)""",
                [checklist, person.clinic_id, new.answer_days, new.approval_days, person.id],
            )
            if not known:
                add_policy_version(conn, policy, new.policy)
            log(conn, shared, person, "checklist_added", checklist)
    except UniqueViolation:
        raise HTTPException(409, "This treatment already has a checklist in this region.") from None
    return {"id": checklist}


@router.get("/checklists/{checklist_id}")
def open_checklist(checklist_id: UUID, shared: Shared, person: SignedIn) -> dict[str, Any]:
    """Every version with its rules, newest first. They hold no patient data."""
    with acting_as(shared.pool, person.id) as conn:
        found = conn.execute(
            """select c.id, c.name, c.payer, c.region, c.order_codes, p.code as policy_code, p.title as policy_title
               from checklist c join policy p on p.id = c.policy_id where c.id = %s""",
            [checklist_id],
        ).fetchone()
        if not found:
            raise HTTPException(404, "This checklist does not exist.")
        versions = conn.execute(
            """select v.id, v.number, v.state, v.effective_from, v.answer_days, v.approval_days,
                 w.name as written_by, a.name as approved_by,
                 v.created_by = %(me)s or %(me)s = any (v.editors) or exists (
                   select from checklist_item i where i.version_id = v.id and %(me)s = any (i.editors)
                 ) as i_wrote_some
               from checklist_version v
               join app_user w on w.id = v.created_by
               left join app_user a on a.id = v.approved_by
               where v.checklist_id = %(checklist)s order by v.number desc""",
            {"me": person.id, "checklist": checklist_id},
        ).fetchall()
        rules = conn.execute(
            """select i.id, i.version_id, i.item_key as key, i.section, i.title, i.wording, i.policy_quote, i.applies_to, i.retired,
                 pv.label as policy_label, pv.source_url
               from checklist_item i
               join policy_version pv on pv.id = i.policy_version_id
               join checklist_version v on v.id = i.version_id
               where v.checklist_id = %s order by i.position, i.id""",
            [checklist_id],
        ).fetchall()
    for version in versions:
        version["rules"] = [rule for rule in rules if rule["version_id"] == version["id"]]
    return {**found, "versions": versions}


@router.post("/checklists/{checklist_id}/drafts", status_code=201)
def start_draft(
    checklist_id: UUID, new: NewDraft, shared: Shared, person: Editor
) -> dict[str, UUID]:
    """Rules keep pointing at the policy they were checked against until someone saves them again."""
    draft = uuid4()
    try:
        with changing(shared, person) as conn:
            checklist = conn.execute(
                "select policy_id from checklist where id = %s", [checklist_id]
            ).fetchone()
            if not checklist:
                raise HTTPException(404, "This checklist does not exist.")
            if new.policy:
                add_policy_version(conn, checklist["policy_id"], new.policy)
            copy_newest(conn, draft, checklist_id, person)
            log(conn, shared, person, "draft_started", checklist_id)
    except UniqueViolation:
        raise HTTPException(
            409, "Finish the open draft first, or enter a policy version that is not listed yet."
        ) from None
    return {"id": draft}


@router.patch("/checklist-versions/{version_id}", status_code=204)
def change_limits(version_id: UUID, new: Limits, shared: Shared, person: Editor) -> None:
    with changing(shared, person) as conn:
        checklist = open_version(conn, version_id, "draft")
        conn.execute(
            "update checklist_version set answer_days = %s, approval_days = %s where id = %s",
            [new.answer_days, new.approval_days, version_id],
        )
        log(conn, shared, person, "draft_changed", checklist)


@router.post("/checklist-versions/{version_id}/rules", status_code=201)
def add_rule(version_id: UUID, new: Rule, shared: Shared, person: Editor) -> dict[str, UUID]:
    rule = uuid4()
    with changing(shared, person) as conn:
        checklist = open_version(conn, version_id, "draft")
        conn.execute(
            """insert into checklist_item
                 (id, version_id, item_key, position, section, title, wording, applies_to, rule, policy_version_id, policy_quote)
               select %s, %s, %s, coalesce(max(position), 0) + 1, %s, %s, %s, %s, %s, %s, %s
               from checklist_item where version_id = %s""",
            [
                rule, version_id, str(rule), new.section, new.title, new.wording, new.applies_to,
                Jsonb({"source": "policy"}), newest_policy(conn, checklist), new.policy_quote,
                version_id,
            ],
        )  # fmt: skip
        log(conn, shared, person, "rule_added", checklist)
    return {"id": rule}


@router.patch("/checklist-rules/{rule_id}", status_code=204)
def change_rule(rule_id: UUID, new: ChangedRule, shared: Shared, person: Editor) -> None:
    with changing(shared, person) as conn:
        row = conn.execute(
            "select version_id from checklist_item where id = %s", [rule_id]
        ).fetchone()
        if not row:
            raise HTTPException(404, "This rule does not exist.")
        checklist = open_version(conn, row["version_id"], "draft")
        # New wording can move a limit, so the old check no longer speaks for it.
        conn.execute(
            """update checklist_item set section = %s, title = %s, wording = %s, policy_quote = %s, applies_to = %s,
                 retired = %s, policy_version_id = %s,
                 rule = case when wording = %s then rule else rule - 'check' end where id = %s""",
            [
                new.section, new.title, new.wording, new.policy_quote, new.applies_to, new.retired,
                newest_policy(conn, checklist), new.wording, rule_id,
            ],
        )  # fmt: skip
        log(conn, shared, person, "rule_retired" if new.retired else "rule_changed", checklist)


@router.post("/checklist-versions/{version_id}/send", status_code=204)
def send_for_review(version_id: UUID, shared: Shared, person: Editor) -> None:
    with changing(shared, person) as conn:
        checklist = open_version(conn, version_id, "draft")
        if undecided(conn, checklist):
            raise HTTPException(409, "Accept or reject every suggestion about the policy first.")
        conn.execute("update checklist_version set state = 'in_review' where id = %s", [version_id])
        log(conn, shared, person, "sent_for_review", checklist)


@router.post("/checklist-versions/{version_id}/return", status_code=204)
def send_back(version_id: UUID, shared: Shared, person: Manager) -> None:
    with changing(shared, person) as conn:
        checklist = open_version(conn, version_id, "in_review")
        conn.execute("update checklist_version set state = 'draft' where id = %s", [version_id])
        log(conn, shared, person, "sent_back", checklist)


@router.post("/checklist-versions/{version_id}/approve", status_code=204)
def approve(version_id: UUID, wanted: Approval, shared: Shared, person: Manager) -> None:
    try:
        with changing(shared, person) as conn:
            checklist = open_version(conn, version_id, "in_review")
            newer = conn.execute(
                """select 1 from checklist_version
                   where checklist_id = %s and state = 'approved' and effective_from >= %s""",
                [checklist, wanted.effective_from],
            ).fetchone()
            if newer:
                raise HTTPException(422, "Choose a start date after the version in use.")
            conn.execute(
                """update checklist_version set state = 'approved', approved_by = %s,
                     approved_at = now(), effective_from = %s where id = %s""",
                [person.id, wanted.effective_from, version_id],
            )
            log(conn, shared, person, "version_approved", checklist)
    except UniqueViolation:
        raise HTTPException(409, "Another version already starts that day.") from None
