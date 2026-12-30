"""Saves a file someone added. The row comes first, so a file is never on disk without one."""

import contextlib
import hashlib
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

from fastapi import HTTPException
from psycopg.errors import UniqueViolation

from prior_auth.api.context import Person, Services, note
from prior_auth.db import acting_as
from prior_auth.documents.pages import media_type
from prior_auth.requests.review import BEING_WORKED_ON
from prior_auth.worker.queue import add_job

LARGEST = 25_000_000
MOST_WAITING = 10


@dataclass(frozen=True, slots=True)
class NewFile:
    content: bytes
    title: str
    written_on: date
    author: str | None
    signed: bool


def add_file(
    shared: Services, person: Person, request_id: UUID, new: NewFile, *, only_missing: bool = False
) -> UUID:
    kind = media_type(new.content)
    if not kind:
        raise HTTPException(422, "Add a PDF, JPG, PNG or TIFF file.")
    if len(new.content) > LARGEST:
        raise HTTPException(413, "The file is larger than 25 MB.")

    file_id, name, document = uuid4(), uuid4(), uuid4()
    with acting_as(shared.pool, person.id) as conn:
        request = conn.execute(
            "select patient_id, status from request where id = %s", [request_id]
        ).fetchone()
        if not request:
            raise HTTPException(404, "This request does not exist.")
        if request["status"] not in BEING_WORKED_ON:
            raise HTTPException(409, "This request cannot be changed right now. Refresh to see it.")
        patient: UUID = request["patient_id"]
        waiting = conn.execute(
            """select count(*) as clinic, count(*) filter (where added_by = %s) as mine
               from document where usable = 'checking'""",
            [person.id],
        ).fetchone()
        if waiting and (waiting["mine"] >= MOST_WAITING or waiting["clinic"] >= 5 * MOST_WAITING):
            raise HTTPException(
                429, "Many files are still being checked. Try again in a few minutes."
            )
        conn.execute(
            """insert into stored_file (id, clinic_id, patient_id, kind, object_key, media_type, bytes,
                 sha256, key_name) values (%s, %s, %s, 'document', %s, %s, %s, %s, %s)""",
            [
                file_id, person.clinic_id, patient, name, kind, len(new.content),
                hashlib.sha256(new.content).digest(), shared.files.key_name,
            ],
        )  # fmt: skip
        note(
            conn, shared, person, "request", "file_upload_started",
            request_id=request_id, patient_id=patient,
        )  # fmt: skip

    shared.files.save(name, new.content)
    try:
        with acting_as(shared.pool, person.id) as conn:
            conn.execute("update stored_file set state = 'ready' where id = %s", [file_id])
            conn.execute(
                """insert into document (id, clinic_id, patient_id, source, title, written_on, author,
                     signed, file_id, added_by) values (%s, %s, %s, 'upload', %s, %s, %s, %s, %s, %s)""",
                [
                    document, person.clinic_id, patient, new.title, new.written_on, new.author,
                    "yes" if new.signed else "no", file_id, person.id,
                ],
            )  # fmt: skip
            add_job(
                conn, "read_document", f"read:{document}", clinic_id=person.clinic_id,
                patient_id=patient, request_id=request_id, document_id=str(document),
            )  # fmt: skip
            # It waits until the file is checked. What a person settled stays as it is.
            missing = conn.execute(
                "select item_id from item_result where request_id = %s and status = 'missing'",
                [request_id],
            ).fetchall()
            if shared.settings.searches and (missing or not only_missing):
                wanted = {"items": [str(row["item_id"]) for row in missing]} if only_missing else {}
                add_job(
                    conn, "find_proof", f"find:{document}", clinic_id=person.clinic_id,
                    patient_id=patient, request_id=request_id, **wanted,
                )  # fmt: skip
            note(
                conn, shared, person, "request", "file_added",
                request_id=request_id, patient_id=patient,
                target_kind="document", target_id=document,
            )  # fmt: skip
    except BaseException as error:
        with contextlib.suppress(OSError):
            shared.files.remove(name)
        if isinstance(error, UniqueViolation):
            raise HTTPException(409, "This patient already has this file.") from None
        raise
    return document
