"""Deletes what the clinic no longer keeps. It has its own database login, and is the only part that can delete a patient."""

import logging
import time
from datetime import timedelta
from typing import Literal
from uuid import UUID

from prior_auth.audit.chain import Entry, record
from prior_auth.config import Settings
from prior_auth.db import Conn, Pool, open_pool
from prior_auth.documents.files import DiskFiles, FileStore
from prior_auth.worker.queue import enter

log = logging.getLogger(__name__)

EVERY = timedelta(days=1).total_seconds()

# A patient goes only when every request about them closed long enough ago.
OUTDATED = """
select r.patient_id as id from request r join clinic c on c.id = r.clinic_id
where c.keep_days is not null
group by r.patient_id, c.keep_days
having bool_and(r.status = 'closed')
  and max(coalesce(r.closed_at, r.created_at)) < now() - make_interval(days => c.keep_days)
"""

# In this order, so nothing ever points to a row that is gone.
BY_REQUEST = (
    "doctor_question_item",
    "doctor_question",
    "proof",
    "item_result",
    "decision",
    "submission",
)
BY_PATIENT = ("package", "document_page", "document", "job", "request", "stored_file")


class Removal:
    def __init__(self, pool: Pool, files: FileStore, history_key: bytes) -> None:
        self.pool, self.files, self.history_key = pool, files, history_key

    def run_once(self) -> int:
        """Returns how many patients were removed."""
        with self.pool.connection() as conn:
            conn.execute("select forget_old_sign_ins()")
            self._note(conn, "account", "old_sign_ins_removed")
            clinics = [row["id"] for row in conn.execute("select clinic_ids() as id").fetchall()]
        removed = 0
        for clinic in clinics:
            with self.pool.connection() as conn:
                enter(conn, clinic)
                patients = [row["id"] for row in conn.execute(OUTDATED).fetchall()]
            for patient in patients:
                self.remove(clinic, patient)
            removed += len(patients)
        return removed

    def remove(self, clinic: UUID, patient: UUID) -> None:
        """The files go first and the rows last, so a stop in between is finished the next day."""
        with self.pool.connection() as conn:
            enter(conn, clinic)
            names = conn.execute(
                "update stored_file set state = 'removing' where patient_id = %s returning object_key",
                [patient],
            ).fetchall()
            self._note(conn, "request", "patient_removal_started", clinic, patient)
        for row in names:
            self.files.remove(row["object_key"])
        with self.pool.connection() as conn:
            enter(conn, clinic)
            for table in BY_REQUEST:
                conn.execute(
                    f"delete from {table} where request_id in (select id from request where patient_id = %s)",  # noqa: S608
                    [patient],
                )
            for table in BY_PATIENT:
                conn.execute(f"delete from {table} where patient_id = %s", [patient])  # noqa: S608
            conn.execute("delete from patient where id = %s", [patient])
            self._note(conn, "request", "patient_removed", clinic, patient)

    def _note(
        self, conn: Conn, area: Literal["request", "account"], action: str,
        clinic: UUID | None = None, patient: UUID | None = None,
    ) -> None:  # fmt: skip
        entry = Entry(
            area=area, action=action, clinic_id=clinic, actor_kind="job", patient_id=patient
        )
        record(conn, self.history_key, entry)


def keep_cleaning(settings: Settings) -> None:
    logging.basicConfig(level=logging.INFO)
    pool = open_pool(settings.retention_database, 1)
    files = DiskFiles(settings.files_dir, settings.app_keys / "file_keys")
    removal = Removal(pool, files, settings.history_key)
    while True:
        try:
            log.info("%s patients removed", removal.run_once())
        except Exception as error:
            log.error("%s in the clean-up", type(error).__name__)
        time.sleep(EVERY)
