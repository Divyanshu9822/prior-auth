"""The queue: a job is done once, a late answer is dropped, and a person is told after the last try."""

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from prior_auth.ai.client import NotPrivate, check_private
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


@pytest.mark.parametrize("url", ["https://8.8.8.8/v1", "http://[2606:4700::1111]/v1", "file:///x"])
def test_patient_text_never_goes_to_a_public_ai(url: str) -> None:
    with pytest.raises(NotPrivate):
        check_private(url)


def test_a_private_ai_is_fine() -> None:
    check_private("http://127.0.0.1:8098/v1")
    check_private("http://192.168.1.4:8098/v1")
