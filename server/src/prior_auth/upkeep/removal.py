"""Deletes what the clinic no longer keeps. It has its own database login, and is the only part that can delete a patient."""

import logging
import time
from datetime import timedelta
from itertools import batched
from typing import Literal
from uuid import UUID

from prior_auth.audit.chain import Entry, record
from prior_auth.config import Settings
from prior_auth.db import Conn, Pool, open_pool
from prior_auth.documents.files import DiskFiles, FileStore
from prior_auth.worker.queue import enter

log = logging.getLogger(__name__)

EVERY = timedelta(days=1).total_seconds()

# Much longer than any file waits for its row to be saved.
FORGOTTEN_AFTER = timedelta(days=1)
AT_ONCE = 1000


class Removal:
    """The database decides which patients are old enough, and deletes their rows itself."""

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
                due = [row["id"] for row in conn.execute("select removals_due() as id").fetchall()]
            for patient in due:
                try:
                    removed += self.remove(clinic, patient)
                except Exception as error:
                    # One patient whose files cannot be deleted must not keep all the others.
                    log.error("%s while removing a patient", type(error).__name__)
        self.remove_unknown_files()
        return removed

    def remove(self, clinic: UUID, patient: UUID) -> bool:
        """The medical rows go first, then the files, then what pointed to them. A stop in between is
        finished the next day."""
        with self.pool.connection() as conn:
            enter(conn, clinic)
            row = conn.execute("select start_removal(%s) as files", [patient]).fetchone()
            files: list[UUID] | None = row["files"] if row else None
            if files is None:
                return False
            self._note(conn, "request", "patient_removal_started", clinic, patient)
        for name in files:
            self.files.remove(name)
        with self.pool.connection() as conn:
            enter(conn, clinic)
            row = conn.execute(
                "select finish_removal(%s, %s::uuid[]) as gone", [patient, files]
            ).fetchone()
            gone = bool(row and row["gone"])
            action = "patient_removed" if gone else "old_files_removed"
            self._note(conn, "request", action, clinic, patient)
        return gone

    def remove_unknown_files(self) -> None:
        """A program that was stopped while saving leaves files that no row points to."""
        removed = 0
        for names in batched(self.files.older_than(FORGOTTEN_AFTER), AT_ONCE, strict=False):
            with self.pool.connection() as conn:
                rows = conn.execute(
                    "select unknown_files(%s::uuid[]) as name", [list(names)]
                ).fetchall()
            for row in rows:
                self.files.remove(row["name"])
            removed += len(rows)
        if removed:
            with self.pool.connection() as conn:
                self._note(conn, "request", f"unknown_files_removed:{removed}")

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
