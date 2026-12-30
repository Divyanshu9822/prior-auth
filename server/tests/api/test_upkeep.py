"""Clinic settings, approvals that ran out, and deleting old patients."""

import os
from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest

from prior_auth.config import Settings
from prior_auth.db import open_pool
from prior_auth.demo.people import DEMO_PASSWORD
from prior_auth.documents.files import DiskFiles
from prior_auth.upkeep.removal import Removal
from prior_auth.worker import run
from tests.api.conftest import SignIn

type Owner = psycopg.Connection[Any]


@pytest.fixture
def removal(settings: Settings) -> Iterator[Removal]:
    pool = open_pool(settings.retention_database, 1)
    files = DiskFiles(settings.files_dir, settings.app_keys / "file_keys")
    yield Removal(pool, files, settings.history_key)
    pool.close()


def one(owner: Owner, query: str, *values: Any) -> Any:
    row = owner.execute(query, values).fetchone()
    return next(iter(row.values())) if row else None


def test_settings_need_the_administrators_password(signed_in: SignIn) -> None:
    client = signed_in("alex")
    wanted = {"remind_after_days": 4, "keep_days": 2555, "confirm": "wrong"}
    assert client.put("/api/clinic", json=wanted).status_code == 422
    assert client.get("/api/clinic").json()["remind_after_days"] == 2
    assert client.put("/api/clinic", json=wanted | {"confirm": DEMO_PASSWORD}).status_code == 204
    saved = client.get("/api/clinic").json()
    assert (saved["remind_after_days"], saved["keep_days"]) == (4, 2555)
    assert client.put("/api/clinic", json=wanted | {"keep_days": 30}).status_code == 422


@pytest.mark.parametrize("name", ["priya", "marcus"])
def test_others_cannot_see_or_change_settings(signed_in: SignIn, name: str) -> None:
    client = signed_in(name)
    assert client.get("/api/clinic").status_code == 403
    wanted = {"remind_after_days": 4, "keep_days": None, "confirm": DEMO_PASSWORD}
    assert client.put("/api/clinic", json=wanted).status_code == 403


def test_nothing_is_deleted_without_a_rule(removal: Removal, owner: Owner) -> None:
    before = one(owner, "select count(*) from patient")
    owner.execute("update request set status = 'closed', closed_at = '2001-01-01'")
    assert removal.run_once() == 0
    assert one(owner, "select count(*) from patient") == before


def test_only_long_closed_patients_are_deleted(removal: Removal, owner: Owner) -> None:
    owner.execute("update clinic set keep_days = 365")
    old = one(
        owner,
        """select patient_id from request join submission s on s.request_id = request.id limit 1""",
    )
    recent = one(owner, "select patient_id from request where patient_id <> %s limit 1", old)
    owner.execute(
        "update request set status = 'closed' where patient_id = any(%s)", [[old, recent]]
    )
    owner.execute(
        "update request set closed_at = now() - interval '2 years' where patient_id = %s", [old]
    )
    name = uuid4()
    removal.files.save(name, b"page")
    owner.execute(
        """insert into stored_file (clinic_id, patient_id, kind, object_key, media_type, bytes, sha256, key_name, state)
           select clinic_id, id, 'document', %s, 'application/pdf', 4, 'x', 'k1', 'ready' from patient where id = %s""",
        [name, old],
    )
    others = one(owner, "select count(*) from patient") - 1
    assert removal.run_once() == 1
    assert one(owner, "select count(*) from patient") == others
    assert one(owner, "select count(*) from patient where id = %s", recent) == 1
    assert not removal.files.exists(name)
    kept = "select count(*) from audit_event where patient_id = %s and action = 'patient_removed'"
    assert one(owner, kept, old) == 1
    assert removal.run_once() == 0


def long_closed(owner: Owner) -> UUID:
    owner.execute("update clinic set keep_days = 365")
    old: UUID = one(owner, "select patient_id from request where status = 'approved' limit 1")
    owner.execute("update request set status = 'closed' where patient_id = %s", [old])
    owner.execute(
        "update request set closed_at = now() - interval '2 years' where patient_id = %s", [old]
    )
    return old


NEW_REQUEST = """insert into request (clinic_id, patient_id, treatment, region, round, status)
  select clinic_id, id, 'new', 'J15', 'first', 'needs_review' from patient where id = %s"""


def test_a_request_started_meanwhile_keeps_its_patient(removal: Removal, owner: Owner) -> None:
    old, start = long_closed(owner), removal.remove

    def later(clinic: UUID, patient: UUID) -> bool:
        owner.execute(NEW_REQUEST, [patient])
        return start(clinic, patient)

    removal.remove = later  # type: ignore[method-assign]
    before = one(owner, "select count(*) from proof")
    assert removal.run_once() == 0
    assert one(owner, "select count(*) from request where patient_id = %s", old) == 2
    assert one(owner, "select count(*) from proof") == before


@pytest.mark.parametrize("asked_again", [False, True])
def test_a_removal_that_stopped_is_finished(
    removal: Removal, owner: Owner, monkeypatch: Any, asked_again: bool
) -> None:
    old = long_closed(owner)
    files = "select count(*) from stored_file where patient_id = %s"
    count = one(owner, files, old)
    assert count

    def broken(*_: Any) -> None:
        raise PermissionError

    with monkeypatch.context() as patch:
        patch.setattr(DiskFiles, "remove", broken)
        assert removal.run_once() == 0
    assert one(owner, files + " and state = 'removing'", old) == count
    assert one(owner, "select count(*) from document where patient_id = %s", old) == 0
    if asked_again:
        owner.execute(NEW_REQUEST, [old])
    assert removal.run_once() == (0 if asked_again else 1)
    assert one(owner, files, old) == 0
    assert one(owner, "select count(*) from patient where id = %s", old) == asked_again


def test_a_job_still_saving_makes_the_removal_wait(removal: Removal, owner: Owner) -> None:
    old = long_closed(owner)
    owner.execute(
        """insert into job (kind, same_work_key, clinic_id, patient_id, state, lease_until)
           select 'fetch_record', 'k', clinic_id, id, 'running', now() + interval '5 minutes' from patient where id = %s""",
        [old],
    )
    assert removal.run_once() == 0
    owner.execute("update job set lease_until = now() where same_work_key = 'k'")
    assert removal.run_once() == 1


def test_files_no_row_knows_are_removed(removal: Removal, owner: Owner) -> None:
    """A worker that is killed while saving leaves its files and none of its rows."""
    lost, young, known = uuid4(), uuid4(), uuid4()
    for name in (lost, young, known):
        removal.files.save(name, b"page")
    owner.execute(
        """insert into stored_file (clinic_id, patient_id, kind, object_key, media_type, bytes, sha256, key_name, state)
           select clinic_id, id, 'document', %s, 'application/pdf', 4, 'x', 'k1', 'ready' from patient limit 1""",
        [known],
    )
    assert isinstance(removal.files, DiskFiles)
    for name in (lost, known):
        os.utime(removal.files._path(name), (0, 0))
    removal.run_once()
    assert not removal.files.exists(lost)
    assert removal.files.exists(young)
    assert removal.files.exists(known)
    assert one(owner, "select count(*) from audit_event where action = 'unknown_files_removed:1'")


@pytest.mark.parametrize(("planned", "after"), [(150, "closed"), (5, "approved")])
def test_only_a_used_approval_closes(
    settings: Settings, owner: Owner, planned: int, after: str
) -> None:
    """A treatment planned for after the approval ended still needs a person."""
    request = one(owner, "select id from request where status = 'approved' limit 1")
    owner.execute(
        "update decision set decided_on = current_date - 200 where request_id = %s", [request]
    )
    owner.execute(
        "update request set planned_on = current_date - %s::int where id = %s", [planned, request]
    )
    desk = run.open_desk(settings)
    try:
        run.add_due_jobs(desk)
        run.add_due_jobs(desk)
    finally:
        desk.queue.pool.close()
    assert one(owner, "select status from request where id = %s", request) == after
    entries = one(owner, "select count(*) from audit_event where action = 'closed:approval_ended'")
    assert entries == (after == "closed")
