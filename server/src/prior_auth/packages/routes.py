import contextlib
import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from threading import BoundedSemaphore
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response
from psycopg.errors import RestrictViolation
from psycopg.types.json import Jsonb

from prior_auth.api.context import Person, Services, Shared, note
from prior_auth.db import Conn, acting_as
from prior_auth.packages.contents import PAGES, contents, package_of
from prior_auth.packages.pdf import build, picture_of
from prior_auth.requests.review import patient_of
from prior_auth.requests.review_routes import Seen, Specialist, show
from prior_auth.requests.routes import Staff

router = APIRouter(tags=["packages"])


# Drawing takes real work, so only a few run at once and the others wait their turn.
_drawing = BoundedSemaphore(2)
_looking = BoundedSemaphore(4)
PATIENCE = 20


@contextmanager
def turn(line: BoundedSemaphore) -> Iterator[None]:
    if not line.acquire(timeout=PATIENCE):
        raise HTTPException(503, "The system is busy. Try again in a moment.")
    try:
        yield
    finally:
        line.release()


@router.post("/requests/{request_id}/package")
def build_package(
    request_id: UUID, seen: Seen, shared: Shared, person: Specialist
) -> dict[str, Any]:
    """Only confirmed answers go in, and only the pages that prove them."""
    changed = HTTPException(409, "This request is not ready, or it was changed. Refresh to see it.")
    with acting_as(shared.pool, person.id) as conn:
        patient = patient_of(conn, request_id)
        ready = conn.execute(
            "select from request where id = %s and version = %s and status = 'ready'",
            [request_id, seen.version],
        ).fetchone()
        found = contents(conn, request_id) if ready is not None else None
        if not found:
            raise changed
        newest = package_of(conn, request_id)
        pages = conn.execute(PAGES, [request_id]).fetchall()
    if newest and newest["current"]:
        return show(shared, person, request_id)

    # No database connection is held while the pages are drawn.
    with turn(_drawing):
        pictures = {
            (str(page["document"]), page["number"]): shared.files.read(
                page["object_key"], page["key_name"], page["sha256"]
            )
            for page in pages
            if page["object_key"]
        }
        pdf, outline = build(found, pages, pictures, made_up=shared.settings.mode == "demo")

    file_id, name = uuid4(), uuid4()
    try:
        with acting_as(shared.pool, person.id) as conn:
            still = conn.execute(
                """update request set version = version + 1
                   where id = %s and version = %s and status = 'ready' returning id""",
                [request_id, seen.version],
            ).fetchone()
            if not still:
                raise changed
            conn.execute(
                """insert into stored_file (id, clinic_id, patient_id, kind, object_key, media_type, bytes,
                     sha256, key_name) values (%s, %s, %s, 'package', %s, 'application/pdf', %s, %s, %s)""",
                [
                    file_id, person.clinic_id, patient, name, len(pdf), hashlib.sha256(pdf).digest(),
                    shared.files.key_name,
                ],
            )  # fmt: skip
            conn.execute(
                """insert into package (request_id, patient_id, clinic_id, number, file_id, pages, outline, fingerprint, built_by)
                   select %(r)s, %(p)s, %(c)s, 1 + count(*), %(f)s, %(n)s, %(outline)s, %(seal)s, %(me)s from package where request_id = %(r)s""",
                {
                    "r": request_id, "p": patient, "c": person.clinic_id, "f": file_id, "n": len(outline),
                    "outline": Jsonb(outline),
                    "seal": found.fingerprint, "me": person.id,
                },
            )  # fmt: skip
            shared.files.save(name, pdf)
            conn.execute("update stored_file set state = 'ready' where id = %s", [file_id])
            note(
                conn, shared, person, "request", "package_built",
                request_id=request_id, patient_id=patient,
            )  # fmt: skip
    except BaseException as error:
        with contextlib.suppress(OSError):
            shared.files.remove(name)
        if isinstance(error, RestrictViolation):
            raise changed from None
        raise
    return show(shared, person, request_id)


def read_package(
    conn: Conn, shared: Services, person: Person, request_id: UUID, number: int, action: str
) -> bytes:
    patient = patient_of(conn, request_id)
    file = conn.execute(
        """select p.id, f.object_key, f.key_name, f.sha256 from package p join stored_file f on f.id = p.file_id
           where p.request_id = %s and p.number = %s and f.state = 'ready'""",
        [request_id, number],
    ).fetchone()
    if not file:
        raise HTTPException(404, "This package does not exist.")
    note(
        conn, shared, person, "access", action,
        request_id=request_id, patient_id=patient, target_kind="package", target_id=file["id"],
    )  # fmt: skip
    return shared.files.read(file["object_key"], file["key_name"], file["sha256"])


@router.get("/requests/{request_id}/package/{number}/file")
def download(request_id: UUID, number: int, shared: Shared, person: Specialist) -> Response:
    """A copy that leaves the system, so only the people who send it can take one."""
    with acting_as(shared.pool, person.id) as conn:
        pdf = read_package(conn, shared, person, request_id, number, "package_downloaded")
    headers = {"Content-Disposition": 'attachment; filename="prior-authorization.pdf"'}
    return Response(pdf, media_type="application/pdf", headers=headers)


@router.get("/requests/{request_id}/package/{number}/pages/{page}")
def look(request_id: UUID, number: int, page: int, shared: Shared, person: Staff) -> Response:
    with turn(_looking):
        with acting_as(shared.pool, person.id) as conn:
            pdf = read_package(conn, shared, person, request_id, number, "package_page_opened")
        picture = picture_of(pdf, page)
    if not picture:
        raise HTTPException(404, "This page does not exist.")
    return Response(picture, media_type="image/png")
