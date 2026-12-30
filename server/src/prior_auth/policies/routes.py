"""What changed in a payer's policy, and what staff decide about it. Accepted wording goes into an
ordinary draft, so a manager who wrote none of it still has to approve it."""

from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StringConstraints

from prior_auth.api.context import Person, Shared, SignedIn
from prior_auth.checklists.drafts import (
    Heading,
    Sentence,
    changing,
    copy_newest,
    log,
    open_version,
)
from prior_auth.checklists.routes import Editor, Manager
from prior_auth.db import Conn, acting_as
from prior_auth.policies.changes import PolicyChange, last_check, newest_change
from prior_auth.policies.compare import changes_between, has_words, marked, split_note
from prior_auth.policies.pages import watched

router = APIRouter(tags=["policies"])

OrderCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=200, pattern=r"^(https?://|urn:)[^\s|]+\|[A-Za-z0-9.-]+$"
    ),
]


class OrderCodes(BaseModel):
    codes: Annotated[list[OrderCode], Field(max_length=50)]


class NewRule(BaseModel):
    """What a new rule needs besides its wording."""

    section: Heading
    title: Heading
    applies_to: Literal["first", "repeat", "both"]


class Decision(BaseModel):
    accept: bool
    wording: Sentence | None = None
    rule: NewRule | None = None


class OwnWording(BaseModel):
    policy_version_id: UUID
    item_key: str | None = None
    wording: Sentence
    policy_quote: Sentence
    rule: NewRule | None = None


class Checked(BaseModel):
    policy_version_id: UUID


SUGGESTIONS = """
select s.id, s.made_by, s.action, s.item_key, s.suggested_wording, s.policy_quote, s.state,
  s.final_wording, u.name as decided_by, i.title, i.wording as current_wording
from checklist_suggestion s
join checklist_version v on v.id = s.version_id
left join checklist_item i on i.version_id = s.version_id and i.item_key = s.item_key
left join app_user u on u.id = s.decided_by
where v.checklist_id = %s and s.policy_version_id = %s
order by i.position nulls last, s.id
"""


@router.get("/policy-checks")
def policy_checks(shared: Shared, person: SignedIn) -> list[dict[str, Any]]:
    with acting_as(shared.pool, person.id) as conn:
        found = []
        for row in conn.execute("select id from checklist").fetchall():
            change = newest_change(conn, row["id"])
            check = last_check(conn, row["id"])
            found.append(
                {
                    "checklist_id": row["id"],
                    "watched": watched(check["source_url"] or "") is not None,
                    "read_at": check["read_at"],
                    "failed": check["failed"],
                    "change": change.state if change else None,
                }
            )
    return found


@router.get("/checklists/{checklist_id}/policy-change")
def policy_change(checklist_id: UUID, shared: Shared, person: SignedIn) -> dict[str, Any] | None:
    with acting_as(shared.pool, person.id) as conn:
        change = newest_change(conn, checklist_id)
        if not change:
            return None
        suggestions = conn.execute(SUGGESTIONS, [checklist_id, change.after.id]).fetchall()
    before, _ = split_note(change.before.content)
    after, note = split_note(change.after.content)
    note_before = split_note(change.before.content)[1]
    return {
        "policy_version_id": change.after.id,
        "state": change.state,
        "before_label": change.before.label,
        "label": change.after.label,
        "effective_from": change.after.effective_from,
        "source_url": change.after.source_url,
        "changes": [
            {"before": old, "after": new}
            for old, new in (marked(one) for one in changes_between(before, after))
        ],
        "payer_note": [one.after for one in changes_between(note_before, note) if one.after],
        "suggestions": suggestions,
    }


def still_open(conn: Conn, checklist: UUID, policy_version: UUID) -> PolicyChange:
    change = newest_change(conn, checklist)
    if not change or change.after.id != policy_version or change.state in ("approved", "in_review"):
        raise HTTPException(409, "Someone already updated this policy change. Refresh to see it.")
    return change


def draft_for(conn: Conn, shared: Shared, person: Person, checklist: UUID) -> UUID:
    """The open draft, or a new one. A version waiting for approval cannot take more changes."""
    row = conn.execute(
        "select id from checklist_version where checklist_id = %s and state <> 'approved'",
        [checklist],
    ).fetchone()
    if row:
        open_version(conn, row["id"], "draft")
        found: UUID = row["id"]
        return found
    draft = uuid4()
    copy_newest(conn, draft, checklist, person)
    log(conn, shared, person, "draft_started", checklist)
    return draft


def put_in_draft(
    conn: Conn, draft: UUID, policy_version: UUID, *, item_key: str | None, wording: str | None,
    quote: str, rule: NewRule | None,
) -> None:  # fmt: skip
    """No item means a new rule, and no wording means the rule is retired."""
    if item_key is None:
        if not rule:
            raise HTTPException(422, "A new rule needs a topic and a group.")
        new = uuid4()
        conn.execute(
            """insert into checklist_item (id, version_id, item_key, position, section, title, wording,
                 applies_to, rule, policy_version_id, policy_quote)
               select %s, %s, %s, coalesce(max(position), 0) + 1, %s, %s, %s, %s, %s, %s, %s
               from checklist_item where version_id = %s""",
            [
                new, draft, str(new), rule.section, rule.title, wording, rule.applies_to,
                Jsonb({"source": "policy"}), policy_version, quote, draft,
            ],
        )  # fmt: skip
        return
    changed = conn.execute(
        """update checklist_item set wording = coalesce(%(wording)s, wording), policy_version_id = %(policy)s,
             policy_quote = case when %(wording)s::text is null then policy_quote else %(quote)s end,
             retired = %(wording)s::text is null
           where version_id = %(draft)s and item_key = %(key)s returning id""",
        {
            "wording": wording, "policy": policy_version, "quote": quote, "draft": draft,
            "key": item_key,
        },
    ).fetchone()  # fmt: skip
    if not changed:
        raise HTTPException(409, "This rule is no longer in the draft.")


@router.post("/suggestions/{suggestion_id}/decide", status_code=204)
def decide(suggestion_id: UUID, wanted: Decision, shared: Shared, person: Editor) -> None:
    try:
        with changing(shared, person) as conn:
            row = conn.execute(
                """select s.*, v.checklist_id from checklist_suggestion s
                   join checklist_version v on v.id = s.version_id where s.id = %s""",
                [suggestion_id],
            ).fetchone()
            if not row:
                raise HTTPException(404, "This suggestion does not exist.")
            checklist, retires = row["checklist_id"], row["action"] == "retire"
            still_open(conn, checklist, row["policy_version_id"])
            wording = None if retires else wanted.wording or row["suggested_wording"]
            state = "rejected"
            if wanted.accept:
                state = "accepted" if wording == row["suggested_wording"] else "changed"
                put_in_draft(
                    conn, draft_for(conn, shared, person, checklist), row["policy_version_id"],
                    item_key=row["item_key"], wording=wording, quote=row["policy_quote"],
                    rule=wanted.rule,
                )  # fmt: skip
            decided = conn.execute(
                """update checklist_suggestion set state = %s, final_wording = %s, decided_by = %s,
                     decided_at = now() where id = %s and state = 'open' returning id""",
                [state, wording if wanted.accept else None, person.id, suggestion_id],
            ).fetchone()
            if not decided:
                raise HTTPException(409, "Someone already decided this. Refresh to see it.")
            log(conn, shared, person, f"suggestion_decided:{state}", checklist)
    except UniqueViolation:
        raise HTTPException(409, "Someone just started a draft. Try again.") from None


@router.post("/checklists/{checklist_id}/own-wording", status_code=204)
def write_own(checklist_id: UUID, new: OwnWording, shared: Shared, person: Editor) -> None:
    """Kept as a suggestion made by a person, next to the ones the AI made."""
    try:
        with changing(shared, person) as conn:
            change = still_open(conn, checklist_id, new.policy_version_id)
            if not has_words(split_note(change.after.content)[0], new.policy_quote):
                raise HTTPException(422, "The policy does not have this sentence.")
            put_in_draft(
                conn, draft_for(conn, shared, person, checklist_id), new.policy_version_id,
                item_key=new.item_key, wording=new.wording, quote=new.policy_quote, rule=new.rule,
            )  # fmt: skip
            conn.execute(
                """insert into checklist_suggestion (version_id, policy_version_id, made_by, action, item_key,
                     suggested_wording, policy_quote, state, final_wording, decided_by, decided_at)
                   select id, %(policy)s, 'person', %(action)s, %(key)s, %(wording)s, %(quote)s, 'accepted',
                     %(wording)s, %(me)s, now()
                   from checklist_version where checklist_id = %(checklist)s and state = 'approved'
                   order by number desc limit 1""",
                {
                    "policy": new.policy_version_id, "key": new.item_key, "wording": new.wording,
                    "action": "edit" if new.item_key else "add", "quote": new.policy_quote,
                    "me": person.id, "checklist": checklist_id,
                },
            )  # fmt: skip
            log(conn, shared, person, "own_wording_added", checklist_id)
    except UniqueViolation:
        raise HTTPException(409, "Someone just started a draft. Try again.") from None


@router.post("/checklists/{checklist_id}/still-right", status_code=204)
def still_right(checklist_id: UUID, seen: Checked, shared: Shared, person: Editor) -> None:
    """The rules need no change. A draft says so, and another person has to agree."""
    try:
        with changing(shared, person) as conn:
            still_open(conn, checklist_id, seen.policy_version_id)
            draft = draft_for(conn, shared, person, checklist_id)
            conn.execute(
                "update checklist_item set policy_version_id = %s where version_id = %s and not retired",
                [seen.policy_version_id, draft],
            )
            log(conn, shared, person, "rules_still_right", checklist_id)
    except UniqueViolation:
        raise HTTPException(409, "Someone just started a draft. Try again.") from None


@router.patch("/checklists/{checklist_id}/order-codes", status_code=204)
def change_order_codes(
    checklist_id: UUID, new: OrderCodes, shared: Shared, person: Manager
) -> None:
    with changing(shared, person) as conn:
        changed = conn.execute(
            "update checklist set order_codes = %s where id = %s returning id",
            [list(dict.fromkeys(new.codes)), checklist_id],
        ).fetchone()
        if not changed:
            raise HTTPException(404, "This checklist does not exist.")
        log(conn, shared, person, "order_codes_changed", checklist_id)
