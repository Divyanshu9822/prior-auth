"""The worker. It takes jobs from the queue one at a time and adds the ones that are due each day."""

import logging
import time
from collections.abc import Callable, Sequence
from threading import Thread
from typing import Literal
from uuid import UUID

from prior_auth.ai.client import LocalAi
from prior_auth.config import Settings
from prior_auth.db import Conn, open_pool
from prior_auth.demo.worker import made_up
from prior_auth.documents.files import DiskFiles
from prior_auth.ehr import jobs as ehr
from prior_auth.policies import jobs as policies
from prior_auth.proof import jobs as proof
from prior_auth.upkeep import expiry
from prior_auth.worker.desk import Desk, Task
from prior_auth.worker.queue import (
    AI_KINDS,
    OUTSIDE_KINDS,
    TEST_KINDS,
    ClaimLost,
    Job,
    Queue,
    enter,
)

log = logging.getLogger(__name__)

PAUSE = 1.0
LOOK_FOR_DUE_WORK_EVERY = 60
LEASE_MINUTES = 15

TASKS: dict[str, Task] = {**ehr.TASKS, **proof.TASKS, **policies.TASKS}
type Part = Literal["all", "outside", "ai", "test"]
PARTS: dict[Part, Sequence[str]] = {
    "all": list(TASKS), "outside": OUTSIDE_KINDS, "ai": AI_KINDS, "test": TEST_KINDS,
}  # fmt: skip

type AddDue = Callable[[Desk, Conn, UUID], None]
DUE: Sequence[AddDue] = (ehr.add_due, policies.add_due, expiry.add_due)


def task_for(desk: Desk, job: Job) -> Task:
    return desk.instead.get(job.kind) or TASKS[job.kind]


def run_once(desk: Desk) -> bool:
    """Does one job. Returns False when nothing is waiting."""
    job = desk.queue.claim()
    if not job:
        return False
    try:
        if job.tried_too_often:
            stop(desk, job, "TriedTooOften")
        else:
            attempt(desk, job)
    except ClaimLost:
        log.warning("a late %s was dropped", job.kind)
    return True


def attempt(desk: Desk, job: Job) -> None:
    try:
        task_for(desk, job).run(desk, job)
    except ClaimLost:
        raise
    except Exception as error:
        # Errors can quote a patient's record, so only the kind of error is kept.
        name = type(error).__name__
        log.error("%s in %s", name, job.kind)
        if job.last_try:
            stop(desk, job, name)
        else:
            desk.queue.try_later(job, name)


def stop(desk: Desk, job: Job, why: str) -> None:
    with desk.queue.saving(job) as conn:
        task_for(desk, job).gave_up(conn, job)
        desk.queue.give_up(conn, job, why)


def add_due_jobs(desk: Desk, due: Sequence[AddDue] = DUE) -> None:
    """Each clinic in its own transaction, so one can never see another."""
    with desk.queue.pool.connection() as conn:
        clinics = [row["id"] for row in conn.execute("select clinic_ids() as id").fetchall()]
    for clinic in clinics:
        for add_due in due:
            with desk.queue.pool.connection() as conn:
                enter(conn, clinic)
                add_due(desk, conn, clinic)


def open_desk(settings: Settings, part: Part = "all") -> Desk:
    pool = open_pool(settings.worker_database, 2)
    files = DiskFiles(settings.files_dir, settings.app_keys / "file_keys")
    queue = Queue(pool, settings.history_key, list(PARTS[part]), LEASE_MINUTES)
    ai = LocalAi(settings.ai_url, settings.ai_model) if settings.ai_url else None
    return Desk(settings, queue, files, ai)


def keep_working(settings: Settings, part: Part) -> None:
    logging.basicConfig(level=logging.INFO)
    if part == "outside":
        # Next to it, because only this worker can reach the EHR.
        Thread(target=keep_working, args=(settings, "test"), daemon=True).start()
    desk, due = open_desk(settings, part), DUE
    if settings.mode == "demo":
        # No EHR and no policy site, so nothing to look up on its own.
        desk, due = made_up(desk), (expiry.add_due,)
    if part in ("ai", "test"):
        due = ()
    next_look = 0.0
    while True:
        try:
            if time.monotonic() >= next_look:
                next_look = time.monotonic() + LOOK_FOR_DUE_WORK_EVERY
                add_due_jobs(desk, due)
            busy = run_once(desk)
        except Exception as error:
            log.error("%s in the worker", type(error).__name__)
            busy = False
        if not busy:
            time.sleep(PAUSE)
