"""One request, open for review: its checklist, the findings, and what a specialist decides about them."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from psycopg.errors import RestrictViolation, UniqueViolation

from prior_auth.api.context import Person, Services, note
from prior_auth.db import Conn, acting_as
from prior_auth.packages.contents import package_of
from prior_auth.requests.outcome import answer_to
from prior_auth.requests.quotes import find_words
from prior_auth.requests.status import move_on
from prior_auth.requests.worklist import ONE, OPENED, blank

BEING_WORKED_ON = ("needs_review", "waiting_for_doctor", "ready")

ITEMS = """
select r.item_id as id, c.section, c.title, c.wording, c.policy_quote, v.label as policy_label,
  v.source_url, r.status, r.looked_in, r.closest, r.settle_note, u.name as settled_by, r.settled_at,
  coalesce(p.found, '[]') as proofs, coalesce(p.newest > q.copied_at, false) as answered, q.asked_on, q.waited, q.wording as question
from item_result r
join checklist_item c on c.id = r.item_id
join policy_version v on v.id = c.policy_version_id
left join app_user u on u.id = r.settled_by
left join lateral (
  select jsonb_agg(jsonb_build_object('id', p.id, 'document_id', p.document_id, 'page', p.page_number,
    'quote', p.quote, 'value', p.value ->> 'text',
    'number', p.value -> 'number', 'when', p.value ->> 'when') order by d.written_on desc, p.id) as found,
    max(d.added_at) filter (where p.state = 'suggested') as newest
  from proof p left join document d on d.id = p.document_id
  where p.request_id = r.request_id and p.item_id = r.item_id and p.state <> 'rejected'
) p on true
left join lateral (
  select (n.copied_at at time zone k.time_zone)::date as asked_on, n.wording, n.copied_at,
    working_days((n.copied_at at time zone k.time_zone)::date, %(today)s, r.clinic_id) as waited
  from doctor_question_item i
  join doctor_question n on n.id = i.question_id
  join clinic k on k.id = r.clinic_id
  where i.request_id = r.request_id and i.item_id = r.item_id and i.outcome = 'waiting'
) q on true
where r.request_id = %(id)s
order by c.position
"""

DOCUMENTS = """
select d.id, d.title, d.written_on, d.author, d.signed, d.usable, d.source,
  (select count(*) from document_page p where p.document_id = d.id) as pages,
  array(select p.number from document_page p where p.document_id = d.id and not p.cleared order by 1) as covered,
  array(select p.number from document_page p where p.document_id = d.id and p.handwritten order by 1) as scanned
from document d where d.patient_id = %s
order by d.written_on desc nulls last, d.added_at desc
"""


# Files being checked, the record being read, or the search still running.
WORKING = """
select exists (select from document d join request r on r.patient_id = d.patient_id
    where r.id = %(id)s and d.usable = 'checking')
  or exists (select from job where request_id = %(id)s and kind in ('fetch_record', 'find_proof')
    and state in ('waiting', 'running')) as working
"""


def still_working(conn: Conn, request_id: UUID) -> bool:
    row = conn.execute(WORKING, {"id": request_id}).fetchone()
    return bool(row and row["working"])


def load(conn: Conn, person: Person, request_id: UUID) -> dict[str, Any]:
    values = blank(person.today, 1) | {"id": request_id}
    request = conn.execute(OPENED + ONE, values).fetchone()
    if not request:
        raise HTTPException(404, "This request does not exist.")
    patient = patient_of(conn, request_id)
    return {
        "request": {k: v for k, v in request.items() if k != "due"},
        "working": still_working(conn, request_id),
        "can_edit": "specialist" in person.roles and request["status"] in BEING_WORKED_ON,
        "items": conn.execute(ITEMS, values).fetchall(),
        "documents": conn.execute(DOCUMENTS, [patient]).fetchall(),
        "package": package_of(conn, request_id),
        **answer_to(conn, request_id),
    }


def patient_of(conn: Conn, request_id: UUID) -> UUID:
    row = conn.execute("select patient_id from request where id = %s", [request_id]).fetchone()
    if not row:
        raise HTTPException(404, "This request does not exist.")
    found: UUID = row["patient_id"]
    return found


class Review:
    """The changes a specialist makes to one request, all in one transaction."""

    def __init__(self, conn: Conn, shared: Services, person: Person, request: UUID, patient: UUID):
        self.conn, self.shared, self.person = conn, shared, person
        self.request, self.patient = request, patient
        self.notes: list[tuple[str, UUID | None]] = []

    def note(self, action: str, item: UUID | None = None) -> None:
        self.notes.append((action, item))

    def write_notes(self) -> None:
        """Written last, because every other save in the clinic waits from the first one on."""
        for action, item in self.notes:
            note(
                self.conn, self.shared, self.person, "request", action,
                request_id=self.request, patient_id=self.patient,
                target_kind="item" if item else None, target_id=item,
            )  # fmt: skip

    def item(self, item: UUID) -> dict[str, Any]:
        row = self.conn.execute(
            "select status, settled_by from item_result where request_id = %s and item_id = %s",
            [self.request, item],
        ).fetchone()
        if not row:
            raise HTTPException(404, "This item is not on the checklist.")
        return row

    def proofs(self, item: UUID) -> list[dict[str, Any]]:
        return self.conn.execute(
            """select p.id, p.document_id, d.signed from proof p left join document d on d.id = p.document_id
               where p.request_id = %s and p.item_id = %s and p.state <> 'rejected'""",
            [self.request, item],
        ).fetchall()

    def decide(self, proofs: list[UUID], state: str) -> None:
        self.conn.execute(
            """update proof set state = %s, decided_by = %s, decided_at = now()
               where id = any (%s) and request_id = %s""",
            [state, self.person.id, proofs, self.request],
        )

    def set_item(
        self, item: UUID, status: str, *, settled: bool, reason: str | None = None
    ) -> None:
        self.conn.execute(
            """update item_result set before_settling = case when %(settled)s and settled_by is null then status end,
                 status = %(status)s, settle_note = %(reason)s, settled_by = %(who)s,
                 settled_at = case when %(settled)s then now() end
               where request_id = %(request)s and item_id = %(item)s""",
            {
                "settled": settled, "status": status, "reason": reason, "request": self.request,
                "who": self.person.id if settled else None, "item": item,
            },
        )  # fmt: skip

    def confirm(self, item: UUID, only: UUID | None) -> None:
        proofs = self.proofs(item)
        chosen = [p for p in proofs if only in (None, p["id"])]
        status = self.item(item)["status"]
        if status not in ("found", "unclear") or not chosen:
            raise HTTPException(409, "There is no finding to confirm.")
        if status == "unclear" and only is None:
            raise HTTPException(422, "Choose the page that is right.")
        if any(p["document_id"] and p["signed"] != "yes" for p in chosen):
            raise HTTPException(422, "The page must be signed before it counts as proof.")
        self.decide([p["id"] for p in proofs if p not in chosen], "rejected")
        self.decide([p["id"] for p in chosen], "accepted")
        self.set_item(item, "found", settled=True)
        self._close_question(item, chosen[0]["document_id"])
        self.note("item_confirmed", item)

    def reject(self, item: UUID, why: str) -> None:
        self.item(item)
        self.decide([p["id"] for p in self.proofs(item)], "rejected")
        self.set_item(item, "missing", settled=False)
        self.note(f"finding_rejected:{why}", item)

    def reopen(self, item: UUID) -> None:
        if not self.item(item)["settled_by"]:
            raise HTTPException(409, "This item is already open.")
        self.set_item(item, "found" if self.proofs(item) else "missing", settled=False)
        self.note("item_reopened", item)

    def undo(self, item: UUID) -> None:
        row = self.conn.execute(
            "select take_back_answer(%s, %s) as done", [self.request, item]
        ).fetchone()
        if not row or not row["done"]:
            raise HTTPException(409, "This step can no longer be undone. Reopen the item instead.")
        self.note("answer_undone", item)

    def not_needed(self, item: UUID, reason: str) -> None:
        self.item(item)
        self.set_item(item, "not_needed", settled=True, reason=reason)
        self._close_question(item, None)
        self.note("item_not_needed", item)

    def add_proof(self, item: UUID, document: UUID, page: int, quote: str, value: str) -> None:
        """The words must really be on the page, whatever the browser sends."""
        self.item(item)
        found = self.conn.execute(
            """select p.body, p.cleared and d.usable = 'yes' as cleared, d.signed from document_page p join document d on d.id = p.document_id
               where p.document_id = %s and p.number = %s and p.patient_id = %s""",
            [document, page, self.patient],
        ).fetchone()
        if not found or not found["cleared"]:
            raise HTTPException(422, "This page cannot be used as proof.")
        words = find_words(found["body"], quote)
        if not words:
            raise HTTPException(422, "These words are not on the page.")
        self.decide([p["id"] for p in self.proofs(item)], "rejected")
        self.conn.execute(
            """insert into proof (request_id, item_id, patient_id, clinic_id, document_id, page_number,
                 quote, value, found_by, state, decided_by, decided_at)
               values (%s, %s, %s, %s, %s, %s, %s, jsonb_build_object('text', %s::text), 'person',
                 'accepted', %s, now())""",
            [
                self.request, item, self.patient, self.person.clinic_id, document, page,
                words, value, self.person.id,
            ],
        )  # fmt: skip
        signed = found["signed"] == "yes"
        self.set_item(item, "found" if signed else "unclear", settled=signed)
        if signed:
            self._close_question(item, document)
        self.note("proof_added", item)

    def ask(self, items: list[UUID], wording: str) -> None:
        question = self.conn.execute(
            """insert into doctor_question (request_id, patient_id, clinic_id, wording, written_by)
               values (%s, %s, %s, %s, %s) returning id""",
            [self.request, self.patient, self.person.clinic_id, wording, self.person.id],
        ).fetchone()
        assert question  # noqa: S101
        for item in dict.fromkeys(items):
            if self.item(item)["settled_by"]:
                raise HTTPException(409, "Reopen the item before asking about it.")
            self.conn.execute(
                """insert into doctor_question_item (question_id, request_id, patient_id, clinic_id, item_id)
                   values (%s, %s, %s, %s, %s)""",
                [question["id"], self.request, self.patient, self.person.clinic_id, item],
            )
            self.note("question_copied", item)

    def end_question(self, item: UUID, outcome: str) -> None:
        ended = self.conn.execute(
            """update doctor_question_item set outcome = %s, closed_at = now(), closed_by = %s
               where request_id = %s and item_id = %s and outcome = 'waiting' returning item_id""",
            [outcome, self.person.id, self.request, item],
        ).fetchone()
        if not ended:
            raise HTTPException(409, "No question is waiting for this item.")
        self.note(f"question_closed:{outcome}", item)

    def _close_question(self, item: UUID, document: UUID | None) -> None:
        """A page that arrived after the question answers it. Otherwise it is no longer needed."""
        self.conn.execute(
            """update doctor_question_item i set closed_at = now(), closed_by = %(me)s,
                 outcome = case when d.id is null then 'withdrawn' else 'answered' end, document_id = d.id
               from doctor_question n left join document d on d.id = %(document)s and d.added_at > n.copied_at
               where n.id = i.question_id and i.request_id = %(request)s and i.item_id = %(item)s
                 and i.outcome = 'waiting'""",
            {"me": self.person.id, "document": document, "request": self.request, "item": item},
        )


@contextmanager
def reviewing(shared: Services, person: Person, request_id: UUID, seen: int) -> Iterator[Review]:
    """Refuses to change a request that someone else changed since this person opened it. Whoever works
    on a request nobody owns becomes its owner."""
    try:
        with acting_as(shared.pool, person.id) as conn:
            patient = patient_of(conn, request_id)
            current = conn.execute(
                """update request set version = version + 1, assigned_to = coalesce(assigned_to, %s)
                   where id = %s and version = %s and status = any (%s) returning id""",
                [person.id, request_id, seen, list(BEING_WORKED_ON)],
            ).fetchone()
            if not current:
                raise HTTPException(409, "This request was changed or sent. Refresh to see it.")
            review = Review(conn, shared, person, request_id, patient)
            yield review
            move_on(conn, request_id)
            review.write_notes()
    except RestrictViolation:
        raise HTTPException(
            409, "This change is not available for this item now. Refresh to see it."
        ) from None
    except UniqueViolation:
        raise HTTPException(409, "A question about this item is already waiting.") from None
