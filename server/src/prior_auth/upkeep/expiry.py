"""Closes requests whose approval has run out, so the work list shows only what still matters."""

from uuid import UUID

from prior_auth.audit.chain import Entry, record
from prior_auth.db import Conn
from prior_auth.worker.desk import Desk

CLOSE = """
update request r set status = 'closed', version = version + 1
from decision d
where d.request_id = r.id and r.status in ('approved', 'partly_approved')
  and d.last_valid_day < current_date
  and not (r.planned_on > d.last_valid_day)
returning r.id, r.patient_id
"""


def add_due(desk: Desk, conn: Conn, clinic: UUID) -> None:
    """A treatment planned after the last valid day still needs a person, so it stays open."""
    for row in conn.execute(CLOSE).fetchall():
        entry = Entry(
            area="request", action="closed:approval_ended", clinic_id=clinic, actor_kind="job",
            request_id=row["id"], patient_id=row["patient_id"],
        )  # fmt: skip
        record(conn, desk.queue.history_key, entry)
