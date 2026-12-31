"""The job queue. A job is claimed with a random code and a time limit, and its result is saved only
while that code still matches, so a late answer from a stuck worker changes nothing."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, fields
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from prior_auth.audit.chain import Area, Entry, Result, record
from prior_auth.db import Conn, Pool

log = logging.getLogger(__name__)

# Two workers, so a long reading of the EHR never holds up the searches of the AI.
OUTSIDE_KINDS = ("find_orders", "fetch_record", "check_policy")
AI_KINDS = ("find_proof", "suggest_changes")
# A person waits for this one, so it never stands in line behind a long reading.
TEST_KINDS = ("test_ehr",)

# The clinic that used the least time in the last hour goes first, so neither many jobs nor slow ones block
# the others. A job counts while it runs, and a worker that stopped halfway used its time too.
# A job whose time ran out is taken over, because its worker stopped halfway.
# Proof is searched only after every new file of the patient has been read.
CLAIM = """
with used as (
  select clinic_id, sum(least(time_used, '1 hour') + case when state = 'running'
    then least(now(), lease_until) - greatest(started_at, now() - interval '1 hour') else '0' end) as time
  from job where kind = any (%(kinds)s) and (state = 'running' or ended_at > now() - interval '1 hour')
  group by clinic_id
)
update job set state = 'running', attempt = attempt + 1, claim = gen_random_uuid(),
  time_used = time_used + case when state = 'running' then lease_until - started_at else '0' end,
  started_at = now(), lease_until = now() + make_interval(mins => %(minutes)s)
where id = (
  select id from job
  where kind = any (%(kinds)s)
    and ((state = 'waiting' and run_after <= now()) or (state = 'running' and lease_until < now()))
    and (kind <> 'find_proof' or not files_being_checked(patient_id))
  order by coalesce((select time from used where used.clinic_id = job.clinic_id), '0'),
    run_after, id limit 1 for update skip locked
)
returning id, kind, clinic_id, patient_id, request_id, input, claim, attempt, max_attempts
"""


class ClaimLost(Exception):
    """Another worker took this job over, so nothing may be saved for it."""


@dataclass(frozen=True, slots=True)
class Job:
    id: UUID
    kind: str
    clinic_id: UUID
    patient_id: UUID | None
    request_id: UUID | None
    input: dict[str, Any]
    claim: UUID
    attempt: int
    max_attempts: int

    @property
    def tried_too_often(self) -> bool:
        return self.attempt > self.max_attempts

    @property
    def last_try(self) -> bool:
        return self.attempt >= self.max_attempts

    @property
    def area(self) -> Area:
        if self.kind == "test_ehr":
            return "account"
        return "checklist" if self.kind in ("check_policy", "suggest_changes") else "request"


def enter(conn: Conn, clinic_id: UUID) -> None:
    """From here on, the database shows this transaction only one clinic."""
    conn.execute("select set_config('app.clinic_id', %s, true)", [str(clinic_id)])


def add_job(
    conn: Conn, kind: str, key: str, *, clinic_id: UUID, patient_id: UUID | None = None,
    request_id: UUID | None = None, **details: Any,
) -> bool:  # fmt: skip
    """The key names the work, so the same work is never queued twice. Details hold ids, never patient data."""
    row = conn.execute(
        """insert into job (kind, same_work_key, clinic_id, patient_id, request_id, input)
           values (%s, %s, %s, %s, %s, %s) on conflict (same_work_key) do nothing returning id""",
        [kind, key, clinic_id, patient_id, request_id, Jsonb(details)],
    ).fetchone()
    return row is not None


class Queue:
    def __init__(self, pool: Pool, history_key: bytes, kinds: list[str], minutes: int) -> None:
        self.pool, self.history_key, self.kinds, self.minutes = pool, history_key, kinds, minutes

    def claim(self) -> Job | None:
        with self.pool.connection() as conn:
            row = conn.execute(CLAIM, {"kinds": self.kinds, "minutes": self.minutes}).fetchone()
            if not row:
                return None
            job = Job(**{field.name: row[field.name] for field in fields(Job)})
            enter(conn, job.clinic_id)
            self.note(conn, job, f"{job.kind}_started")
            return job

    def note(
        self, conn: Conn, job: Job, action: str, result: Result = "ok", *,
        target_kind: str | None = None, target_id: UUID | None = None,
    ) -> None:  # fmt: skip
        """Call last in a transaction."""
        document = job.input.get("document_id")
        if document and not target_id:
            target_kind, target_id = "document", UUID(document)
        entry = Entry(
            area=job.area, action=action, clinic_id=job.clinic_id, actor_kind="job", result=result,
            patient_id=job.patient_id, request_id=job.request_id,
            target_kind=target_kind, target_id=target_id,
        )  # fmt: skip
        record(conn, self.history_key, entry)

    @contextmanager
    def reading(self, job: Job) -> Iterator[Conn]:
        with self.pool.connection() as conn:
            enter(conn, job.clinic_id)
            yield conn

    @contextmanager
    def saving(self, job: Job) -> Iterator[Conn]:
        """A transaction that starts only if the job is still ours, and keeps it ours until the end."""
        with self.reading(job) as conn:
            ours = conn.execute(
                "select id from job where id = %s and claim = %s and state = 'running' for update",
                [job.id, job.claim],
            ).fetchone()
            if not ours:
                raise ClaimLost
            yield conn

    def _end(
        self, conn: Conn, job: Job, state: str, why: str | None = None, outcome: str | None = None
    ) -> None:  # fmt: skip
        """Uses the clock, because now() is when the saving began."""
        conn.execute(
            """update job set state = %s, claim = null, lease_until = null, error_code = coalesce(%s, error_code),
                 outcome = %s,
                 ended_at = clock_timestamp(), time_used = time_used + (clock_timestamp() - started_at),
                 run_after = now() + attempt * interval '10 seconds' where id = %s""",
            [state, why, outcome, job.id],
        )

    def finish(
        self, conn: Conn, job: Job, action: str, result: Result = "ok", *, outcome: str | None = None
    ) -> None:  # fmt: skip
        """Call last inside `saving`."""
        self._end(conn, job, "done", outcome=outcome)
        self.note(conn, job, action, result)

    def try_later(self, job: Job, why: str) -> None:
        with self.saving(job) as conn:
            self._end(conn, job, "waiting", why)
            self.note(conn, job, f"{job.kind}_failed", "failed")

    def give_up(self, conn: Conn, job: Job, why: str) -> None:
        """Call last inside `saving`."""
        self._end(conn, job, "failed", why)
        self.note(conn, job, f"{job.kind}_given_up", "failed")
