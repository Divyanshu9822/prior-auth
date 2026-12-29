"""The document reader. It takes added files from the queue, one at a time, checks who they are
about and saves their pages. It has its own database login and can reach nothing else."""

import contextlib
import hashlib
import logging
import time
from typing import Any
from uuid import UUID, uuid4

from psycopg.rows import DictRow

from prior_auth.audit.chain import Entry, Result, record
from prior_auth.config import Settings
from prior_auth.db import Conn, Pool, open_pool
from prior_auth.documents.files import DiskFiles, FileStore
from prior_auth.documents.identity import names_patient
from prior_auth.documents.pages import CannotRead, Page, read_pages

log = logging.getLogger(__name__)

PAUSE = 1.0

# A job whose time ran out is taken over, because its reader stopped halfway.
CLAIM = """
update job set state = 'running', attempt = attempt + 1, claim = gen_random_uuid(),
  lease_until = now() + interval '3 minutes'
where id = (
  select id from job
  where kind = 'read_document'
    and ((state = 'waiting' and run_after <= now()) or (state = 'running' and lease_until < now()))
  order by run_after, id limit 1 for update skip locked
)
returning id, clinic_id, patient_id, request_id, input, claim, attempt, max_attempts
"""


class Reader:
    def __init__(self, pool: Pool, files: FileStore, history_key: bytes) -> None:
        self.pool, self.files, self.history_key = pool, files, history_key

    def run_once(self) -> bool:
        """Reads one file. Returns False when nothing is waiting."""
        with self.pool.connection() as conn:
            job = conn.execute(CLAIM).fetchone()
            if not job:
                return False
            self._note(conn, job, "file_check_started")
        document = UUID(job["input"]["document_id"])
        try:
            if job["attempt"] > job["max_attempts"]:
                raise CannotRead("tried too often")
            pages = read_pages(self._content(job, document))
        except CannotRead:
            self._finish(job, document, "unreadable", [])
        except Exception as error:
            # Database errors can quote a patient's row, so only the kind of error is logged.
            log.error("%s while reading a file", type(error).__name__)
            self._try_later(job)
        else:
            self._finish(job, document, None, pages)
        return True

    def _enter(self, conn: Conn, job: DictRow) -> None:
        conn.execute("select set_config('app.clinic_id', %s, true)", [str(job["clinic_id"])])

    def _note(self, conn: Conn, job: DictRow, action: str, result: Result = "ok") -> None:
        self._enter(conn, job)
        entry = Entry(
            area="request", action=action, clinic_id=job["clinic_id"], actor_kind="job",
            patient_id=job["patient_id"], request_id=job["request_id"], result=result,
            target_kind="document", target_id=UUID(job["input"]["document_id"]),
        )  # fmt: skip
        record(conn, self.history_key, entry)

    def _content(self, job: DictRow, document: UUID) -> bytes:
        with self.pool.connection() as conn:
            self._enter(conn, job)
            file = conn.execute(
                """select f.object_key, f.key_name from document d join stored_file f on f.id = d.file_id
                   where d.id = %s and f.state = 'ready'""",
                [document],
            ).fetchone()
        if not file:
            raise CannotRead("the file is gone")
        return self.files.read(file["object_key"], file["key_name"])

    def _still_ours(self, conn: Conn, job: DictRow) -> bool:
        self._enter(conn, job)
        row = conn.execute(
            "select id from job where id = %s and claim = %s for update", [job["id"], job["claim"]]
        ).fetchone()
        return row is not None

    def _verdict(self, conn: Conn, document: UUID, pages: list[Page]) -> str:
        texts = [page.text for page in pages]
        if not any(texts):
            return "unreadable"
        person = conn.execute("select * from person_on_file(%s)", [document]).fetchone()
        if not person:
            raise CannotRead("already checked")
        return "yes" if names_patient(texts, person["name"], person["born"]) else "wrong_patient"

    def _finish(self, job: DictRow, document: UUID, verdict: str | None, pages: list[Page]) -> None:
        saved: list[UUID] = []
        try:
            with self.pool.connection() as conn:
                if not self._still_ours(conn, job):
                    return
                verdict = verdict or self._verdict(conn, document, pages)
                for number, page in enumerate(pages, 1):
                    self._save_page(conn, job, document, number, page, saved)
                conn.execute("update document set usable = %s where id = %s", [verdict, document])
                conn.execute(
                    "update job set state = 'done', lease_until = null where id = %s", [job["id"]]
                )
                result: Result = "ok" if verdict == "yes" else "refused"
                self._note(conn, job, f"file_checked:{verdict}", result)
        except BaseException:
            for name in saved:
                with contextlib.suppress(OSError):
                    self.files.remove(name)
            raise

    def _save_page(
        self, conn: Conn, job: DictRow, document: UUID, number: int, page: Page, saved: list[UUID]
    ) -> None:
        file_id, name = uuid4(), uuid4()
        owner: list[Any] = [job["clinic_id"], job["patient_id"]]
        conn.execute(
            """insert into stored_file (id, clinic_id, patient_id, kind, object_key, media_type, bytes,
                 sha256, key_name) values (%s, %s, %s, 'page_image', %s, 'image/jpeg', %s, %s, %s)""",
            [
                file_id, *owner, name, len(page.picture),
                hashlib.sha256(page.picture).digest(), self.files.key_name,
            ],
        )  # fmt: skip
        saved.append(name)
        self.files.save(name, page.picture)
        conn.execute("update stored_file set state = 'ready' where id = %s", [file_id])
        conn.execute(
            """insert into document_page
                 (document_id, clinic_id, patient_id, number, body, reader, image_file_id)
               values (%s, %s, %s, %s, %s, 'pypdfium2', %s)""",
            [document, *owner, number, page.text, file_id],
        )

    def _try_later(self, job: DictRow) -> None:
        with self.pool.connection() as conn:
            if self._still_ours(conn, job):
                conn.execute(
                    """update job set state = 'waiting', claim = null, lease_until = null,
                         run_after = now() + attempt * interval '10 seconds' where id = %s""",
                    [job["id"]],
                )
                self._note(conn, job, "file_check_failed", "failed")


def keep_reading(settings: Settings) -> None:
    logging.basicConfig(level=logging.INFO)
    pool = open_pool(settings.reader_database, 2)
    files = DiskFiles(settings.files_dir, settings.app_keys / "file_keys")
    reader = Reader(pool, files, settings.history_key)
    while True:
        try:
            busy = reader.run_once()
        except Exception as error:
            log.error("%s in the reader", type(error).__name__)
            busy = False
        if not busy:
            time.sleep(PAUSE)
