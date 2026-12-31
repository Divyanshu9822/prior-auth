"""The queue: a job is done once, a late answer is dropped, and a person is told after the last try."""

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest

from prior_auth.config import Settings
from prior_auth.db import Conn
from prior_auth.worker import run
from prior_auth.worker.desk import Desk, Task
from prior_auth.worker.queue import ClaimLost, Job, add_job, enter


@pytest.fixture
def desk(settings: Settings) -> Iterator[Desk]:
    desk = run.open_desk(settings)
    desk.queue.kinds.append("fetch_record")
    yield desk
    desk.queue.pool.close()


@pytest.fixture
def job(desk: Desk, owner: psycopg.Connection[Any]) -> dict[str, Any]:
    row = owner.execute(
        """insert into job (kind, same_work_key, clinic_id, patient_id, request_id)
           select 'fetch_record', 'k', clinic_id, patient_id, id from request limit 1 returning *"""
    ).fetchone()
    assert row
    return row


def state(owner: psycopg.Connection[Any]) -> tuple[str, int]:
    row = owner.execute("select state, attempt from job where same_work_key = 'k'").fetchone()
    assert row
    return row["state"], row["attempt"]


def test_a_job_is_done_once(desk: Desk, job: dict[str, Any], owner: Any, monkeypatch: Any) -> None:
    def work(desk: Desk, job: Job) -> None:
        with desk.queue.saving(job) as conn:
            desk.queue.finish(conn, job, "record_read")

    monkeypatch.setitem(run.TASKS, "fetch_record", Task(work))
    assert run.run_once(desk)
    assert not run.run_once(desk)
    assert state(owner) == ("done", 1)


def test_a_person_is_told_after_the_last_try(
    desk: Desk, job: dict[str, Any], owner: Any, monkeypatch: Any
) -> None:
    told: list[Job] = []

    def fails(desk: Desk, job: Job) -> None:
        raise ValueError("Mary Sample")

    def gave_up(conn: Conn, job: Job) -> None:
        told.append(job)

    monkeypatch.setitem(run.TASKS, "fetch_record", Task(fails, gave_up))
    for _ in range(3):
        assert run.run_once(desk)
        owner.execute("update job set run_after = now() where same_work_key = 'k'")
    assert state(owner) == ("failed", 3)
    assert len(told) == 1
    row = owner.execute("select error_code from job where same_work_key = 'k'").fetchone()
    assert row["error_code"] == "ValueError"


def test_a_late_answer_is_dropped(desk: Desk, job: dict[str, Any], owner: Any) -> None:
    first = desk.queue.claim()
    owner.execute(
        "update job set lease_until = now() - interval '1 second' where state = 'running'"
    )
    second = desk.queue.claim()
    assert first
    assert second
    with pytest.raises(ClaimLost), desk.queue.saving(first):
        pass
    with desk.queue.saving(second) as conn:
        desk.queue.finish(conn, second, "record_read")


def test_proof_waits_for_files(desk: Desk, job: dict[str, Any], owner: Any) -> None:
    owner.execute("update job set kind = 'find_proof' where same_work_key = 'k'")
    desk.queue.kinds.append("find_proof")
    owner.execute(
        """with f as (insert into stored_file (clinic_id, patient_id, kind, media_type, bytes, sha256, key_name)
             values (%(clinic_id)s, %(patient_id)s, 'document', 'text/plain', 1, 'x', 'k1') returning *)
           insert into document (clinic_id, patient_id, source, title, file_id)
           select clinic_id, patient_id, 'ehr', 't', id from f""",
        job,
    )
    assert not desk.queue.claim()
    owner.execute("update document set usable = 'yes' where title = 't'")
    assert desk.queue.claim()


def test_the_same_work_is_queued_once(desk: Desk, job: dict[str, Any]) -> None:
    ids = {name: job[name] for name in ("clinic_id", "patient_id", "request_id")}
    with desk.queue.pool.connection() as conn:
        enter(conn, job["clinic_id"])
        assert not add_job(conn, "fetch_record", "k", **ids)
    run.add_due_jobs(desk)


def add_for_other_clinic(owner: Any) -> None:
    owner.execute(
        """insert into job (kind, same_work_key, clinic_id, patient_id, request_id)
           select 'fetch_record', 'other', r.clinic_id, r.patient_id, r.id
           from request r join clinic c on c.id = r.clinic_id where c.name = 'Other Clinic'"""
    )


def add_batch(owner: Any, job: dict[str, Any], count: int) -> None:
    """Older than the other clinic's job, so only fairness can put that one first."""
    owner.execute(
        """insert into job (kind, same_work_key, clinic_id, patient_id, request_id, run_after, created_at)
           select kind, 'batch' || n, clinic_id, patient_id, request_id, now() - interval '3 hours', now() - interval '3 hours'
           from job, generate_series(1, %s) n where same_work_key = 'k'""",
        [count],
    )


@pytest.mark.parametrize("end", ["finish", "try_later", "give_up"])
def test_a_clinic_with_slow_jobs_lets_the_others_go_first(
    desk: Desk, job: dict[str, Any], owner: Any, end: str
) -> None:
    """Its jobs are old, few and may fail. The time they took is what counts."""
    add_batch(owner, job, 3)
    first = desk.queue.claim()
    assert first
    owner.execute(
        "update job set started_at = now() - interval '9 minutes' where id = %s", [first.id]
    )
    if end == "try_later":
        desk.queue.try_later(first, "ValueError")
    else:
        with desk.queue.saving(first) as conn:
            if end == "finish":
                desk.queue.finish(conn, first, "record_read")
            else:
                desk.queue.give_up(conn, first, "ValueError")
    add_for_other_clinic(owner)
    second = desk.queue.claim()
    assert second
    assert second.clinic_id != first.clinic_id
    used = owner.execute("select time_used from job where id = %s", [first.id]).fetchone()
    assert used["time_used"] >= timedelta(minutes=9)


def test_a_running_job_counts_too(desk: Desk, job: dict[str, Any], owner: Any) -> None:
    add_batch(owner, job, 3)
    first = desk.queue.claim()
    add_for_other_clinic(owner)
    second = desk.queue.claim()
    assert first
    assert second
    assert first.clinic_id != second.clinic_id


def test_time_used_long_ago_does_not_count(desk: Desk, job: dict[str, Any], owner: Any) -> None:
    add_for_other_clinic(owner)
    owner.execute(
        "update job set run_after = now() - interval '1 minute' where same_work_key = 'k'"
    )
    owner.execute(
        """insert into job (kind, same_work_key, clinic_id, patient_id, state, ended_at, time_used)
           select kind, 'old', clinic_id, patient_id, 'done', now() - interval '2 hours', '10 minutes'
           from job where same_work_key = 'k'"""
    )
    first = desk.queue.claim()
    assert first
    assert first.id == job["id"]


def test_a_worker_that_stopped_used_its_time(desk: Desk, job: dict[str, Any], owner: Any) -> None:
    assert desk.queue.claim()
    owner.execute(
        "update job set started_at = now() - interval '20 minutes', lease_until = now() - interval '5 minutes' where same_work_key = 'k'"
    )
    assert desk.queue.claim()
    row = owner.execute("select time_used from job where same_work_key = 'k'").fetchone()
    assert row["time_used"] == timedelta(minutes=15)


def test_a_long_reading_does_not_hold_up_the_search(settings: Settings, owner: Any) -> None:
    owner.execute(
        """insert into job (kind, same_work_key, clinic_id, patient_id, request_id)
           select kind, kind, clinic_id, patient_id, id
           from (select * from request limit 1) r, unnest(array['fetch_record', 'find_proof']) kind"""
    )
    for part, kind in (("ai", "find_proof"), ("outside", "fetch_record")):
        desk = run.open_desk(settings, part)  # type: ignore[arg-type]
        job = desk.queue.claim()
        assert job
        assert job.kind == kind
        assert not desk.queue.claim()
        desk.queue.pool.close()


def test_every_kind_of_job_has_a_worker() -> None:
    assert sorted([*run.PARTS["ai"], *run.PARTS["outside"], *run.PARTS["test"]]) == sorted(
        run.TASKS
    )
