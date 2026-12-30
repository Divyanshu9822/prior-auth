"""Which policy change a checklist still has to deal with, worked out from what was saved."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from prior_auth.checklists.drafts import BY_HAND
from prior_auth.db import Conn

State = Literal["open", "in_review", "approved", "rejected"]


@dataclass(frozen=True, slots=True)
class PolicyText:
    id: UUID
    label: str
    effective_from: date
    source_url: str
    content: str
    found_by_check: bool
    all_rejected: bool

    @property
    def has_text(self) -> bool:
        return self.content != BY_HAND


@dataclass(frozen=True, slots=True)
class PolicyChange:
    before: PolicyText
    after: PolicyText
    state: State


VERSIONS = """
select v.id, v.label, v.effective_from, v.source_url, v.content,
  exists (select from policy_check c where c.new_version_id = v.id) as found_by_check,
  coalesce((select bool_and(s.state = 'rejected') from checklist_suggestion s
    join checklist_version l on l.id = s.version_id
    where s.policy_version_id = v.id and l.checklist_id = k.id), false) as all_rejected
from checklist k join policy_version v on v.policy_id = k.policy_id
where k.id = %s order by v.fetched_at, v.id
"""

# The policy versions the rules of the newest approved, and of the open, checklist version were checked against.
CHECKED = """
select v.state, array_agg(distinct i.policy_version_id) as policies
from checklist_version v join checklist_item i on i.version_id = v.id and not i.retired
where v.checklist_id = %(id)s and (v.state <> 'approved' or v.number = (
  select max(number) from checklist_version where checklist_id = %(id)s and state = 'approved'))
group by v.id, v.state
"""


def newest_change(conn: Conn, checklist: UUID) -> PolicyChange | None:
    texts = [PolicyText(**row) for row in conn.execute(VERSIONS, [checklist]).fetchall()]
    checked: dict[str, list[UUID]] = {
        row["state"]: row["policies"] for row in conn.execute(CHECKED, {"id": checklist}).fetchall()
    }
    return find_change(texts, checked)


def undecided(conn: Conn, checklist: UUID) -> bool:
    """Whether a suggestion about the newest policy change still waits for a person."""
    change = newest_change(conn, checklist)
    if not change:
        return False
    row = conn.execute(
        """select from checklist_suggestion s join checklist_version v on v.id = s.version_id
           where v.checklist_id = %s and s.policy_version_id = %s and s.state = 'open' limit 1""",
        [checklist, change.after.id],
    ).fetchone()
    return row is not None


def find_change(texts: list[PolicyText], checked: dict[str, list[UUID]]) -> PolicyChange | None:
    """`texts` run from oldest to newest. When several changes were missed, they count as one."""
    newest = max((n for n, text in enumerate(texts) if text.found_by_check), default=None)
    if newest is None or "approved" not in checked:
        return None

    def reached(state: str) -> int:
        known = checked.get(state, [])
        return max((n for n, text in enumerate(texts) if text.id in known), default=-1)

    state: State = "open"
    if reached("approved") >= newest:
        state = "approved"
    elif reached("in_review") >= newest:
        state = "in_review"
    elif texts[newest].all_rejected and reached("draft") < newest:
        state = "rejected"
    settled = max(
        reached("approved"), *(n for n, text in enumerate(texts) if text.all_rejected), -1
    )
    readable = [n for n in range(newest) if texts[n].has_text]
    if not readable:
        return None
    seen = [n for n in readable if n <= settled]
    before = readable[-1] if state in ("approved", "rejected") else (seen or readable[:1])[-1]
    return PolicyChange(texts[before], texts[newest], state)


def in_use(conn: Conn, policy: UUID) -> dict[str, Any] | None:
    """The newest version of a policy that an approved checklist rests on. An address that only a
    draft names is not followed yet, so nobody can move or stop the watch alone."""
    return conn.execute(
        """select w.label, w.effective_from, w.source_url from policy_version w
           join checklist_item i on i.policy_version_id = w.id and not i.retired
           join checklist_version v on v.id = i.version_id and v.state = 'approved'
           where w.policy_id = %s and not exists (select from checklist_version n
             where n.checklist_id = v.checklist_id and n.state = 'approved' and n.number > v.number)
           order by w.fetched_at desc, w.id desc limit 1""",
        [policy],
    ).fetchone()


def last_check(conn: Conn, checklist: UUID) -> dict[str, Any]:
    """When the page was last read, and whether the newest try worked."""
    row = conn.execute(
        """select k.policy_id, (select max(checked_at) from policy_check
               where policy_id = k.policy_id and outcome <> 'failed') as read_at,
             (select outcome from policy_check where policy_id = k.policy_id
               order by checked_at desc, id desc limit 1) as outcome
           from checklist k where k.id = %s""",
        [checklist],
    ).fetchone()
    assert row  # noqa: S101
    read_at: datetime | None = row["read_at"]
    used = in_use(conn, row["policy_id"])
    return {
        "source_url": used and used["source_url"], "read_at": read_at,
        "failed": row["outcome"] == "failed",
    }  # fmt: skip
