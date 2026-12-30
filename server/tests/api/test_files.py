"""Adding a file, and what the reader makes of it."""

import hashlib
import io
import re
from collections.abc import Callable, Iterator
from typing import Any
from uuid import uuid4

import psycopg
import pypdfium2
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from prior_auth.config import Settings
from prior_auth.db import open_pool
from prior_auth.demo.pdf import one_page, scanned
from prior_auth.documents.adding import MOST_WAITING
from prior_auth.documents.files import DiskFiles
from prior_auth.documents.pages import Page
from prior_auth.documents.reader import Reader
from tests.api.conftest import SignIn
from tests.api.test_outcome import words
from tests.api.test_review import MIGRAINE, Desk

MARY = "Patient: Mary Sample  Born: 08/22/1951"
FORM = {
    "title": "Outside note",
    "written_on": "2026-01-05",
    "author": "R. Imaginary, MD",
    "signed": "true",
}


@pytest.fixture
def reader(settings: Settings, parse: Callable[[bytes, str], list[Page]]) -> Iterator[Reader]:
    pool = open_pool(settings.reader_database, 1)
    files = DiskFiles(settings.files_dir, settings.app_keys / "file_keys")
    yield Reader(pool, files, settings.history_key, parse)
    pool.close()


@pytest.fixture
def mary(signed_in: SignIn, monkeypatch: pytest.MonkeyPatch) -> Desk:
    """The demo refuses real files, so these tests switch that one check off."""
    client = signed_in("priya")
    settings = client.app.state.services.settings  # type: ignore[attr-defined]
    monkeypatch.setattr(settings, "mode", "real")
    return Desk(client, "Mary Sample")


def add(desk: Desk, content: bytes, **changes: str) -> Any:
    return desk.client.post(
        f"{desk.path}/documents", files={"file": ("anything.exe", content)}, data=FORM | changes
    )


def newest(client: TestClient, desk: Desk, document: str) -> dict[str, Any]:
    return next(d for d in client.get(f"{desk.path}/documents").json() if d["id"] == document)


def test_a_file_about_this_patient_becomes_proof(mary: Desk, reader: Reader) -> None:
    added = add(mary, one_page([MARY, "Migraine on 12 days a month."]))
    assert added.status_code == 201, added.text
    document = added.json()["id"]
    chosen = {"document_id": document, "page": 1, "quote": "12 days a month", "value": "12 days"}
    assert mary.act(MIGRAINE, "proof", **chosen).status_code == 422
    assert reader.run_once()
    assert newest(mary.client, mary, document)["usable"] == "yes"
    page = f"{mary.path}/documents/{document}/pages/1"
    assert mary.client.get(page).json()["has_picture"]
    listed = mary.client.get(mary.path).json()["documents"]
    assert next(d["scanned"] for d in listed if d["id"] == document) == []
    picture = mary.client.get(f"{page}/picture")
    assert picture.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(picture.content)).size[0] > 500
    assert mary.act(MIGRAINE, "proof", **chosen).status_code == 200
    assert not reader.run_once()


def test_an_added_page_is_in_the_package_where_the_index_says(mary: Desk, reader: Reader) -> None:
    document = add(mary, one_page([MARY, "Migraine on 12 days a month."])).json()["id"]
    reader.run_once()
    chosen = {"document_id": document, "page": 1, "quote": "12 days a month", "value": "12 days"}
    mary.act(MIGRAINE, "proof", **chosen)
    for item in mary.data["items"]:
        if not item["settled_by"]:
            assert mary.act(item["title"], "confirm").status_code == 200
    assert mary.send("/package").status_code == 200
    pages = words(mary.client.get(f"{mary.path}/package/1/file").content)
    row = " ".join(pages[1].split())
    number = int(re.search(r"12 days Page (\d+): Outside note", row)[1])  # type: ignore[index]
    assert "Outside note" in pages[number - 1]
    assert "Added by the clinic" in pages[number - 1]
    others = set(re.findall(r"Page (\d+): Neurology visit", row))
    assert others
    assert all("Neurology visit" in pages[int(n) - 1] for n in others)


def test_a_file_about_someone_else_is_kept_apart(
    mary: Desk, reader: Reader, signed_in: SignIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = add(mary, one_page(["Patient: Pat Elsewhere  Born: 01/02/1948"])).json()["id"]
    reader.run_once()
    assert newest(mary.client, mary, document)["usable"] == "wrong_patient"
    page = f"{mary.path}/documents/{document}/pages/1"
    monkeypatch.undo()
    client = signed_in("marcus")
    assert client.get(page).status_code == 403
    assert client.get(f"{page}/picture").status_code == 403


@pytest.mark.parametrize("content", [b"%PDF-1.4 broken", one_page([])], ids=["broken", "no text"])
def test_a_file_without_words_is_unreadable(mary: Desk, reader: Reader, content: bytes) -> None:
    document = add(mary, content).json()["id"]
    reader.run_once()
    assert newest(mary.client, mary, document)["usable"] == "unreadable"


def test_the_content_decides_the_type(mary: Desk) -> None:
    assert add(mary, b"<html><script>alert(1)</script>").status_code == 422
    assert add(mary, b"MZ\x90\x00").status_code == 422


def test_the_same_file_is_kept_once(mary: Desk) -> None:
    content = one_page([MARY])
    assert add(mary, content).status_code == 201
    assert add(mary, content).status_code == 409


def test_nothing_is_added_after_sending(mary: Desk) -> None:
    desk = Desk(mary.client, "Karen Testcase")
    assert add(desk, one_page(["x"])).status_code == 409


def test_managers_add_no_files(signed_in: SignIn) -> None:
    desk = Desk(signed_in("marcus"), "Mary Sample")
    assert add(desk, one_page([MARY])).status_code == 403


def test_the_demo_takes_only_samples(signed_in: SignIn, reader: Reader) -> None:
    desk = Desk(signed_in("priya"), "Mary Sample")
    assert add(desk, one_page([MARY])).status_code == 403
    for kind, verdict in (
        ("note", "yes"),
        ("other_patient", "wrong_patient"),
        ("scan", "yes"),
        ("unreadable", "unreadable"),
    ):
        made = desk.client.post(f"{desk.path}/sample-files", json={"kind": kind})
        assert made.status_code == 201, made.text
        reader.run_once()
        assert newest(desk.client, desk, made.json()["id"])["usable"] == verdict


def two_pages(first: list[str], second: list[str]) -> bytes:
    both = pypdfium2.PdfDocument.new()
    for lines in (first, second):
        both.import_pages(pypdfium2.PdfDocument(one_page(lines)))
    out = io.BytesIO()
    both.save(out)
    return out.getvalue()


def test_each_page_of_a_mixed_fax_is_judged_alone(
    mary: Desk, reader: Reader, signed_in: SignIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    fax = two_pages([MARY, "Migraine on 12 days"], ["Pat Elsewhere 01/02/1948", "14 days a month"])
    document = add(mary, fax).json()["id"]
    reader.run_once()
    listed = mary.client.get(mary.path).json()["documents"]
    assert next(d["covered"] for d in listed if d["id"] == document) == [2]
    wrong = {"document_id": document, "page": 2, "quote": "14 days a month", "value": "14"}
    assert mary.act(MIGRAINE, "proof", **wrong).status_code == 422
    monkeypatch.undo()
    client = signed_in("marcus")
    pages = f"{mary.path}/documents/{document}/pages"
    assert client.get(f"{pages}/1").status_code == 200
    assert client.get(f"{pages}/2").status_code == 403
    newest_entry = client.get("/api/activity?area=access").json()["entries"][0]
    assert (newest_entry["action"], newest_entry["result"]) == ("other_page_opened", "refused")


def test_a_manager_cannot_open_an_unreadable_file(
    mary: Desk, reader: Reader, signed_in: SignIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = add(mary, one_page([])).json()["id"]
    reader.run_once()
    monkeypatch.undo()
    page = f"{mary.path}/documents/{document}/pages/1/picture"
    assert signed_in("marcus").get(page).status_code == 403


def test_files_from_strangers_are_not_read(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(*_: Any, **__: Any) -> None:
        raise AssertionError("the form was read")

    monkeypatch.setattr("starlette.requests.Request.form", never)
    answer = client.post(f"/api/requests/{uuid4()}/documents", files={"file": ("a", b"x" * 100)})
    assert answer.status_code == 401


def test_waiting_files_have_a_limit(mary: Desk) -> None:
    codes = [add(mary, one_page([MARY, str(n)])).status_code for n in range(MOST_WAITING + 1)]
    assert codes == [201] * MOST_WAITING + [429]


def test_a_file_swapped_on_disk_is_refused(settings: Settings) -> None:
    files = DiskFiles(settings.files_dir, settings.app_keys / "file_keys")
    name = uuid4()
    files.save(name, b"swapped")
    with pytest.raises(ValueError, match="not the one"):
        files.read(name, files.key_name, hashlib.sha256(b"saved").digest())


def test_a_refused_copy_leaves_nothing_behind(
    mary: Desk, reader: Reader, owner: psycopg.Connection[Any]
) -> None:
    page = one_page([MARY])
    assert [add(mary, page).status_code for _ in range(2)] == [201, 409]
    left = "select object_key from stored_file where state = 'saving'"
    row = owner.execute(left).fetchone()
    assert row
    reader.files.save(row["object_key"], b"half")
    reader.clean_up()
    assert owner.execute(left).fetchone()
    owner.execute(
        "update stored_file set created_at = now() - interval '2 hours' where state = 'saving'"
    )
    reader.clean_up()
    assert not owner.execute(left).fetchone()
    assert not reader.files.exists(row["object_key"])


def test_clinics_take_turns(mary: Desk, reader: Reader, owner: psycopg.Connection[Any]) -> None:
    for n in range(2):
        add(mary, one_page([MARY, str(n)]))
    owner.execute(
        """update job set state = 'done', ended_at = now(), time_used = '1 minute'
           where id = (select min(id::text)::uuid from job)"""
    )
    owner.execute(
        """insert into job (clinic_id, kind, patient_id, same_work_key, run_after)
           select clinic_id, 'read_document', id, 'other', now() - interval '1 second'
           from patient where name = 'Otto Other'"""
    )
    owner.execute(
        "update job set run_after = now() - interval '1 hour' where state = 'waiting' and same_work_key <> 'other'"
    )
    claimed = reader.queue.claim()
    assert claimed
    assert claimed.request_id is None


def test_a_scan_becomes_proof_and_says_how_it_was_read(
    mary: Desk, reader: Reader, owner: psycopg.Connection[Any]
) -> None:
    document = add(mary, scanned([MARY, "", "Migraine on 12 days a month."])).json()["id"]
    reader.run_once()
    page = owner.execute("select * from document_page where document_id = %s", [document])
    assert page.fetchone().items() >= {  # type: ignore[union-attr]
        "cleared": True, "handwritten": True, "reader": "rapidocr"}.items()  # fmt: skip
    chosen = {"document_id": document, "page": 1, "quote": "12 days a month", "value": "12 days"}
    assert mary.act(MIGRAINE, "proof", **chosen).status_code == 200


NO_NAME = "Neurology visit. Migraine on 12 days a month."


@pytest.mark.parametrize(
    ("kind", "content", "usable"),
    [
        ("text/plain", NO_NAME.encode(), "yes"),
        ("text/html", f"<p>{MARY}</p><p>{NO_NAME}</p>".encode(), "yes"),
        ("text/plain", f"Patient: Pat Elsewhere\n{NO_NAME}".encode(), "wrong_patient"),
        ("image/png", scanned([NO_NAME]), "wrong_patient"),
        ("text/plain", b"  \n ", "unreadable"),
    ],
    ids=["no name", "named", "someone else", "scan without a name", "empty"],
)
def test_a_note_from_the_ehr(
    mary: Desk,
    reader: Reader,
    owner: psycopg.Connection[Any],
    kind: str,
    content: bytes,
    usable: str,
) -> None:
    name, checksum = uuid4(), hashlib.sha256(content).digest()
    reader.files.save(name, content)
    row = owner.execute(
        """with r as (select * from request where id = %(request)s),
             f as (insert into stored_file (clinic_id, patient_id, kind, object_key, media_type, bytes, sha256, key_name, state)
               select clinic_id, patient_id, 'document', %(name)s, %(kind)s, 1, %(sum)s, %(key)s, 'ready' from r returning *),
             d as (insert into document (clinic_id, patient_id, source, title, file_id)
               select clinic_id, patient_id, 'ehr', 'Visit', id from f returning *),
             j as (insert into job (kind, same_work_key, clinic_id, patient_id, input)
               select 'read_document', 'k', clinic_id, patient_id, jsonb_build_object('document_id', id) from d)
           select id from d""",
        {
            "request": mary.data["request"]["id"], "name": name, "kind": kind, "sum": checksum,
            "key": reader.files.key_name,
        },
    ).fetchone()  # fmt: skip
    assert row
    assert reader.run_once()
    found = owner.execute("select usable from document where id = %s", [row["id"]]).fetchone()
    assert found == {"usable": usable}
