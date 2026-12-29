"""Adding a file, and what the reader makes of it."""

import io
import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from prior_auth.config import Settings
from prior_auth.db import open_pool
from prior_auth.demo.pdf import one_page
from prior_auth.documents.files import DiskFiles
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
def reader(settings: Settings) -> Iterator[Reader]:
    pool = open_pool(settings.reader_database, 1)
    files = DiskFiles(settings.files_dir, settings.app_keys / "file_keys")
    yield Reader(pool, files, settings.history_key)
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
        ("scan", "unreadable"),
    ):
        made = desk.client.post(f"{desk.path}/sample-files", json={"kind": kind})
        assert made.status_code == 201, made.text
        reader.run_once()
        assert newest(desk.client, desk, made.json()["id"])["usable"] == verdict
