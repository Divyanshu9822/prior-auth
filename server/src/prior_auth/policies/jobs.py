"""Watching the payer's policy pages: one page at a time, once a day."""

import hashlib
import time
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from prior_auth.audit.chain import Entry, record
from prior_auth.checklists.drafts import BY_HAND
from prior_auth.db import Conn
from prior_auth.policies.changes import newest_change
from prior_auth.policies.compare import changes_between, split_note
from prior_auth.policies.pages import LicenseAsked, NotReadable, PolicyPage, fetch_page, watched
from prior_auth.policies.suggest import Item, suggest
from prior_auth.web import NoAnswer
from prior_auth.worker.desk import Desk, Task
from prior_auth.worker.queue import Job, add_job

PAUSE = 5.0
TURNED_AWAY = (401, 403, 404, 429, 451)

NEWEST = """
select label, effective_from, source_url, content from policy_version
where policy_id = %s order by fetched_at desc, id desc limit 1
"""


@dataclass(frozen=True, slots=True)
class Found:
    """`baseline` is the text of the version the clinic already uses, when it was not saved yet."""

    page: PolicyPage
    baseline: str | None


def check_policy(desk: Desk, job: Job) -> None:
    policy = UUID(job.input["policy_id"])
    with desk.queue.reading(job) as conn:
        known = conn.execute(NEWEST, [policy]).fetchone()
        texts = conn.execute(
            "select content from policy_version where policy_id = %s and content <> %s "
            "order by fetched_at desc, id desc limit 1",
            [policy, BY_HAND],
        ).fetchone()
    address = watched(known["source_url"]) if known else None
    if not known or not address:
        raise NotReadable("not a page that can be checked")
    try:
        found = read_newest(address.at(address.version), address.version, texts is None)
    except (NotReadable, NoAnswer) as error:
        # Asking again will not help when the site turns us away or the page looks different.
        if isinstance(error, NoAnswer) and error.status not in TURNED_AWAY:
            raise
        with desk.queue.saving(job) as conn:
            save_check(conn, policy, "failed")
            why = "license" if isinstance(error, LicenseAsked) else "failed"
            desk.queue.finish(conn, job, f"policy_checked:{why}", "failed")
        return

    current = found.page.current
    with desk.queue.saving(job) as conn:
        before = texts["content"] if texts else found.baseline
        if texts is None and found.baseline is not None:
            label = address.version or current.label
            save_text(
                conn, policy, label, known["effective_from"], address.at(label), found.baseline
            )
        if before is None or before == found.page.text:
            save_check(conn, policy, "same")
            desk.queue.finish(conn, job, "policy_checked:same")
        elif already_saved(conn, policy, found.page.text):
            save_check(conn, policy, "failed")
            desk.queue.finish(conn, job, "policy_checked:went_back", "failed")
        else:
            new = save_text(
                conn, policy, current.label, current.effective_from, address.at(current.label),
                found.page.text,
            )  # fmt: skip
            save_check(conn, policy, "changed", new)
            if desk.ai:
                plan_suggestions(conn, job, policy, new)
            desk.queue.finish(conn, job, "policy_checked:changed")


def read_newest(url: str, version: str | None, needs_baseline: bool) -> Found:
    """Opens the version the clinic uses, then the one now in effect if that is another one."""
    page = fetch_page(url)
    baseline = page.text if needs_baseline else None
    if version and page.current.label != version:
        time.sleep(PAUSE)
        address = watched(url)
        assert address  # noqa: S101
        page = fetch_page(address.at(page.current.label))
    return Found(page, baseline)


def already_saved(conn: Conn, policy: UUID, content: str) -> bool:
    """A page that shows an earlier text again is left for a person, since a text is kept only once."""
    digest = hashlib.sha256(content.encode()).digest()
    row = conn.execute(
        "select from policy_version where policy_id = %s and content_sha256 = %s", [policy, digest]
    ).fetchone()
    return row is not None


def save_text(
    conn: Conn, policy: UUID, label: str, effective_from: date, url: str, content: str
) -> UUID:
    row = conn.execute(
        """insert into policy_version (policy_id, label, effective_from, content, content_sha256, source_url, fetched_at)
           values (%s, %s, %s, %s, %s, %s, clock_timestamp()) returning id""",
        [policy, label, effective_from, content, hashlib.sha256(content.encode()).digest(), url],
    ).fetchone()
    assert row  # noqa: S101
    found: UUID = row["id"]
    return found


def save_check(conn: Conn, policy: UUID, outcome: str, new: UUID | None = None) -> None:
    conn.execute(
        "insert into policy_check (policy_id, outcome, new_version_id) values (%s, %s, %s)",
        [policy, outcome, new],
    )


def check_gave_up(conn: Conn, job: Job) -> None:
    save_check(conn, UUID(job.input["policy_id"]), "failed")


def plan_suggestions(conn: Conn, job: Job, policy: UUID, version: UUID) -> None:
    for row in conn.execute("select id from checklist where policy_id = %s", [policy]).fetchall():
        add_job(
            conn, "suggest_changes", f"suggest:{version}:{row['id']}", clinic_id=job.clinic_id,
            checklist_id=str(row["id"]),
        )  # fmt: skip


def suggest_changes(desk: Desk, job: Job) -> None:
    checklist = UUID(job.input["checklist_id"])
    with desk.queue.reading(job) as conn:
        change = newest_change(conn, checklist)
        rows = conn.execute(
            """select v.id as version, i.item_key, i.wording from checklist_version v
               join checklist_item i on i.version_id = v.id and not i.retired
               where v.checklist_id = %(id)s and v.number = (select max(number)
                 from checklist_version where checklist_id = %(id)s and state = 'approved')
               order by i.position, i.id""",
            {"id": checklist},
        ).fetchall()
    found = []
    if desk.ai and rows and change and change.state == "open":
        before, after = split_note(change.before.content)[0], split_note(change.after.content)[0]
        items = [Item(row["item_key"], row["wording"]) for row in rows]
        changes = changes_between(before, after)
        found = suggest(desk.ai, items, changes, before, after) if changes else []
    with desk.queue.saving(job) as conn:
        for one in found:
            assert change  # noqa: S101
            conn.execute(
                """insert into checklist_suggestion
                     (version_id, policy_version_id, made_by, action, item_key, suggested_wording, policy_quote)
                   values (%s, %s, 'ai', %s, %s, %s, %s)""",
                [rows[0]["version"], change.after.id, one.action, one.item_key, one.wording, one.quote],
            )  # fmt: skip
        desk.queue.finish(conn, job, "changes_suggested" if found else "nothing_suggested")


TASKS: dict[str, Task] = {
    "check_policy": Task(check_policy, check_gave_up),
    "suggest_changes": Task(suggest_changes),
}


def add_due(desk: Desk, conn: Conn, clinic: UUID) -> None:
    """Adds at most one page each time, so a clinic with many policies never hurries the site."""
    rows = conn.execute(
        """select p.id, v.source_url, 'policy:' || p.id || ':' || current_date as key
           from policy p join lateral (select source_url from policy_version where policy_id = p.id
             order by fetched_at desc, id desc limit 1) v on true
           where p.clinic_id = %s
             and not exists (select from job where same_work_key = 'policy:' || p.id || ':' || current_date)
             and not exists (select from job where kind = 'check_policy' and state in ('waiting', 'running'))
           order by p.id""",
        [clinic],
    ).fetchall()
    due = next((row for row in rows if watched(row["source_url"])), None)
    if due and add_job(
        conn, "check_policy", due["key"], clinic_id=clinic, policy_id=str(due["id"])
    ):
        entry = Entry(
            area="checklist", action="policy_check_planned", clinic_id=clinic, actor_kind="job"
        )
        record(conn, desk.queue.history_key, entry)
