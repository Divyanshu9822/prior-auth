"""The document reader. It takes added files from the queue, one at a time, checks who they are
about and saves their pages. It has its own database login and can reach nothing else."""

import contextlib
import hashlib
import logging
import time
from collections.abc import Callable
from functools import partial
from typing import Any
from uuid import UUID, uuid4

from prior_auth.audit.chain import Result
from prior_auth.config import Settings
from prior_auth.db import Conn, Pool, open_pool
from prior_auth.documents.files import DiskFiles, FileStore
from prior_auth.documents.identity import pages_filed, pages_naming
from prior_auth.documents.pages import CannotRead, Page
from prior_auth.documents.parser import ask_parser
from prior_auth.worker.queue import ClaimLost, Job, Queue

log = logging.getLogger(__name__)

PAUSE = 1.0
CLEAN_UP_EVERY = 3600

# Longer than the parser may take for the longest file, with time left to save the pages.
LEASE_MINUTES = 20


class Reader:
    def __init__(
        self,
        pool: Pool,
        files: FileStore,
        history_key: bytes,
        read: Callable[[bytes, str], list[Page]],
    ) -> None:
        self.pool, self.files, self.read = pool, files, read
        self.queue = Queue(pool, history_key, ["read_document"], LEASE_MINUTES)

    def run_once(self) -> bool:
        """Reads one file. Returns False when nothing is waiting."""
        job = self.queue.claim()
        if not job:
            return False
        document = UUID(job.input["document_id"])
        try:
            if job.tried_too_often:
                raise CannotRead("tried too often")
            pages = self.read(*self._content(job, document))
        except CannotRead:
            self._finish(job, document, "unreadable", [])
        except Exception as error:
            # Database errors can quote a patient's row, so only the kind of error is logged.
            name = type(error).__name__
            log.error("%s while reading a file", name)
            with contextlib.suppress(ClaimLost):
                self.queue.try_later(job, name)
        else:
            self._finish(job, document, None, pages)
        return True

    def clean_up(self) -> None:
        """Removes what uploads that stopped halfway left behind. The rows go only if the files did."""
        with self.pool.connection() as conn:
            for row in conn.execute("select forget_unfinished_files() as name").fetchall():
                self.files.remove(row["name"])

    def _content(self, job: Job, document: UUID) -> tuple[bytes, str]:
        with self.queue.reading(job) as conn:
            file = conn.execute(
                """select f.object_key, f.key_name, f.sha256, f.media_type from document d join stored_file f on f.id = d.file_id
                   where d.id = %s and f.state = 'ready'""",
                [document],
            ).fetchone()
        if not file:
            raise CannotRead("the file is gone")
        content = self.files.read(file["object_key"], file["key_name"], file["sha256"])
        return content, file["media_type"]

    def _named(self, conn: Conn, document: UUID, pages: list[Page]) -> list[bool]:
        person = conn.execute("select * from person_on_file(%s)", [document]).fetchone()
        if not person:
            raise CannotRead("already checked")
        filed = conn.execute(
            "select from document where id = %s and source = 'ehr'", [document]
        ).fetchone()
        who = person["name"], person["born"]
        named = pages_naming([page.text for page in pages], *who)
        if filed is None:
            return named
        # A label on a scan can be misread, so a scan always has to name the patient.
        # Who the file itself names comes first, as if it were one more page.
        file_names = "\n".join(pages[0].named) if pages else ""
        trusted = pages_filed([file_names or " ", *(page.text for page in pages)], *who)[1:]
        return [
            ours or (page.read_by != "rapidocr" and fine)
            for page, ours, fine in zip(pages, named, trusted, strict=True)
        ]

    def _finish(self, job: Job, document: UUID, verdict: str | None, pages: list[Page]) -> None:
        saved: list[UUID] = []
        try:
            with self.queue.saving(job) as conn:
                named = self._named(conn, document, pages)
                if not verdict and not any(page.text for page in pages):
                    verdict = "unreadable"
                verdict = verdict or ("yes" if any(named) else "wrong_patient")
                for number, (page, ours) in enumerate(zip(pages, named, strict=True), 1):
                    self._save_page(conn, job, document, number, page, saved, cleared=ours)
                conn.execute("update document set usable = %s where id = %s", [verdict, document])
                result: Result = "ok" if verdict == "yes" else "refused"
                self.queue.finish(conn, job, f"file_checked:{verdict}", result)
        except BaseException as error:
            for name in saved:
                with contextlib.suppress(OSError):
                    self.files.remove(name)
            if not isinstance(error, ClaimLost):
                raise

    def _save_page(
        self,
        conn: Conn,
        job: Job,
        document: UUID,
        number: int,
        page: Page,
        saved: list[UUID],
        *,
        cleared: bool,
    ) -> None:
        file_id, name = uuid4(), uuid4()
        owner: list[Any] = [job.clinic_id, job.patient_id]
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
                 (document_id, clinic_id, patient_id, number, body, cleared, handwritten, reader, image_file_id)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                document, *owner, number, page.text, cleared, page.maybe_handwritten, page.read_by,
                file_id,
            ],
        )  # fmt: skip


def keep_reading(settings: Settings) -> None:
    logging.basicConfig(level=logging.INFO)
    pool = open_pool(settings.reader_database, 2)
    files = DiskFiles(settings.files_dir, settings.app_keys / "file_keys")
    reader = Reader(pool, files, settings.history_key, partial(ask_parser, settings.parser_socket))
    next_clean_up = 0.0
    while True:
        try:
            if time.monotonic() >= next_clean_up:
                next_clean_up = time.monotonic() + CLEAN_UP_EVERY
                reader.clean_up()
            busy = reader.run_once()
        except Exception as error:
            log.error("%s in the reader", type(error).__name__)
            busy = False
        if not busy:
            time.sleep(PAUSE)
