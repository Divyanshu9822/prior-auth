"""Loads what a search needs, and saves what it found without touching what a person decided."""

import re
from collections.abc import Iterable
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from prior_auth.db import Conn
from prior_auth.proof.closest import closest, place
from prior_auth.proof.facts import Fact, Item, Page
from prior_auth.proof.judging import Verdict, judge, saved_value
from prior_auth.proof.rules import check_in

SEARCHABLE = ["searching", "needs_review", "waiting_for_doctor"]

OPEN_ITEMS = """
select r.item_id as id, c.item_key, c.title, c.wording, c.rule
from item_result r join checklist_item c on c.id = r.item_id
where r.request_id = %s and r.settled_by is null
  and (%s::uuid[] is null or r.item_id = any (%s))
order by c.position
"""

PAGES = """
select p.document_id as document, p.number, p.body, d.title, d.written_on,
  d.signed = 'yes' as signed, p.handwritten
from document_page p join document d on d.id = p.document_id
where p.patient_id = %s and p.cleared and d.usable = 'yes' and p.body <> ''
order by d.written_on nulls first, d.id, p.number
"""


def open_items(conn: Conn, request: UUID, only: list[UUID] | None) -> list[Item]:
    rows = conn.execute(OPEN_ITEMS, [request, only, only]).fetchall()
    return [
        Item(row["id"], _name(row, number), row["title"], row["wording"], check_in(row["rule"]))
        for number, row in enumerate(rows, 1)
    ]


def _name(row: dict[str, Any], number: int) -> str:
    """Library items have a readable key. Items a clinic wrote have only an id, so the title helps."""
    key: str = row["item_key"]
    if re.fullmatch(r"[a-z][a-z0-9_]*", key):
        return key
    return f"item_{number}_" + re.sub(r"[^a-z0-9]+", "_", row["title"].lower()).strip("_")[:40]


def pages_of(conn: Conn, patient: UUID) -> list[Page]:
    return [Page(**row) for row in conn.execute(PAGES, [patient]).fetchall()]


def lock_request(conn: Conn, request: UUID) -> bool:
    """Taken first, like a person's change, so the two never overlap. False once it was sent."""
    row = conn.execute(
        "update request set version = version + 1 where id = %s and status = any (%s) returning id",
        [request, SEARCHABLE],
    ).fetchone()
    return row is not None


def looked_in(pages: list[Page], unread: list[Page], not_checked: Iterable[str]) -> list[str]:
    """A document counts as looked at only when all of its pages were."""
    seen, missed = _names(pages), _names(unread)
    read = [name for document, name in seen.items() if document not in missed]
    return [*reversed(read), *(f"Not read: {name}" for name in (*missed.values(), *not_checked))]


def _names(pages: list[Page]) -> dict[UUID, str]:
    names: dict[UUID, str] = {}
    for page in pages:
        day = page.written_on
        when = f", {day:%b} {day.day}, {day.year}" if day else ""
        names[page.document] = page.title + when
    return names


class Saver:
    """Saves one search. The caller holds the request's lock."""

    def __init__(self, conn: Conn, request: UUID, patient: UUID, clinic: UUID, run: UUID) -> None:
        self.conn, self.request, self.patient = conn, request, patient
        self.clinic, self.run = clinic, run

    def save(
        self, item: Item, facts: list[Fact], pages: list[Page], looked: list[str], *, gaps: bool
    ) -> None:
        self.conn.execute(
            "delete from proof where request_id = %s and item_id = %s and state = 'suggested'",
            [self.request, item.id],
        )
        decided = self.conn.execute(
            """select document_id, page_number, quote, state from proof
               where request_id = %s and item_id = %s and document_id is not null""",
            [self.request, item.id],
        ).fetchall()
        verdict = judge(item.check, [fact for fact in facts if not _known(fact, decided)])
        status = verdict.status
        if any(row["state"] == "accepted" for row in decided):
            # Someone already chose a page. A new one is offered beside it, and they decide.
            if not verdict.proof:
                return
            status = "unclear"
        elif status == "missing" and gaps:
            status = "could_not_check"
        self._suggest(item, verdict)
        near = place(closest(item, pages)) if not verdict.proof else None
        self.conn.execute(
            """update item_result set status = %s, looked_in = %s, closest = %s
               where request_id = %s and item_id = %s""",
            [status, Jsonb(looked), Jsonb(near) if near else None, self.request, item.id],
        )

    def _suggest(self, item: Item, verdict: Verdict) -> None:
        for fact in verdict.proof:
            self.conn.execute(
                """insert into proof (request_id, item_id, patient_id, clinic_id, document_id,
                     page_number, quote, value, found_by, ai_run_id)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, 'ai', %s)""",
                [
                    self.request, item.id, self.patient, self.clinic, fact.page.document,
                    fact.page.number, fact.quote,
                    Jsonb(saved_value(item.check, fact)), self.run,
                ],
            )  # fmt: skip


def _known(fact: Fact, decided: list[dict[str, Any]]) -> bool:
    """A quote a person turned down does not come back, not even a little longer or shorter."""
    quote = " ".join(fact.quote.split())
    for row in decided:
        if (row["document_id"], row["page_number"]) == (fact.page.document, fact.page.number):
            earlier = " ".join(row["quote"].split())
            if quote in earlier or earlier in quote:
                return True
    return False
