"""The steps a specialist takes, with the real queue, reader and search, and the demo's own answers."""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from prior_auth.config import Settings
from prior_auth.db import open_pool
from prior_auth.demo.worker import made_up
from prior_auth.documents.pages import read_pages
from prior_auth.documents.reader import Reader
from prior_auth.worker import run
from tests.api.conftest import SignIn, client, signed_in
from tests.api.test_starting import new

__all__ = ["client", "signed_in"]

type Work = Callable[[], None]


@pytest.fixture
def work(settings: Settings) -> Iterator[Work]:
    """Does everything that waits, the way the reader and the worker would."""
    desk = made_up(run.open_desk(settings))
    pool = open_pool(settings.reader_database, 1)
    reader = Reader(pool, desk.files, settings.history_key, read_pages)

    def go() -> None:
        while reader.run_once() or run.run_once(desk):
            pass

    yield go
    desk.queue.pool.close()
    pool.close()


class Open:
    def __init__(self, client: TestClient, request: str) -> None:
        self.client, self.path = client, f"/api/requests/{request}"
        self.load()

    def load(self) -> dict[str, Any]:
        self.data: dict[str, Any] = self.client.get(self.path).json()
        return self.data

    def item(self, title: str) -> dict[str, Any]:
        return next(item for item in self.data["items"] if item["title"].startswith(title))

    def send(self, path: str, **body: Any) -> int:
        answer = self.client.post(
            self.path + path, json={"version": self.data["request"]["version"], **body}
        )
        if answer.status_code < 400 and "request" in answer.json():
            self.data = answer.json()
        return answer.status_code


def find(client: TestClient, name: str) -> Open:
    rows = client.post("/api/requests/search", json={"view": "all", "text": name}).json()
    return Open(client, rows["requests"][0]["id"])


def waits(client: TestClient, case: Open) -> dict[str, Any]:
    """The same request on the work list."""
    rows = client.post("/api/requests/search", json={"view": "all"}).json()["requests"]
    row: dict[str, Any] = next(row for row in rows if case.path.endswith(row["id"]))
    return row


def test_a_new_patient_is_read_searched_and_confirmed(signed_in: SignIn, work: Work) -> None:
    client = signed_in("priya")
    case = Open(client, client.post("/api/requests", json=new(client)).json()["id"])
    assert (case.data["request"]["status"], case.data["working"]) == ("searching", True)
    assert not case.data["can_edit"]
    work()
    case.load()
    assert (case.data["request"]["status"], case.data["working"]) == ("needs_review", False)
    states = {item["title"]: item["status"] for item in case.data["items"]}
    assert states.pop("Migraine days a month") == "missing"
    assert states.pop("Other treatments used with it") == "unclear"
    assert set(states.values()) == {"found"}, states
    assert case.item("Migraine days")["closest"]["page"] == 1

    days = case.item("Migraine days")["id"]
    assert case.send("/questions", items=[days], wording="How many?") == 200
    assert case.send("/look-again", items=[days]) == 200
    assert case.data["working"]
    assert waits(client, case)["with_doctor"] == 1
    work()
    case.load()
    assert case.item("Migraine days")["answered"]
    assert waits(client, case)["with_doctor"] == 0
    assert case.item("Migraine days")["proofs"][0]["value"] == "12 days a month"
    for item in case.data["items"]:
        assert case.send(f"/items/{item['id']}/confirm", proof_id=item["proofs"][0]["id"]) == 200
    assert case.data["request"]["status"] == "ready"
    assert case.item("Migraine days")["question"] is None
    assert case.send("/package") == 200
    outline = case.data["package"]["outline"]
    assert outline[:2] == ["Request details", "Proof index"]
    rest = [title.split(",")[0] for title in outline if title != "Proof index"]
    assert rest == ["Request details", "Addendum", "Neurology visit"]


def test_a_sample_file_is_searched_for_what_is_missing(signed_in: SignIn, work: Work) -> None:
    client = signed_in("priya")
    case = find(client, "Mary Sample")
    others = [item for item in case.data["items"] if item["status"] == "found"]
    assert client.post(f"{case.path}/sample-files", json={"kind": "note"}).status_code == 201
    work()
    case.load()
    assert case.item("Migraine days")["status"] == "found"
    assert [i for i in case.data["items"] if not i["title"].startswith("Migraine days")] == others


def test_the_last_answer_can_be_taken_back(signed_in: SignIn) -> None:
    client = signed_in("priya")
    case = find(client, "Robert Test")
    item = case.item("Headache days")
    path = f"/items/{item['id']}"
    before = case.data["items"]
    assert case.send(f"{path}/undo") == 409
    assert case.send(f"{path}/confirm", proof_id=item["proofs"][0]["id"]) == 200
    assert len(case.item("Headache days")["proofs"]) == 1
    assert case.send(f"{path}/undo") == 200
    assert case.data["items"] == before
    assert case.send(f"{path}/undo") == 409


def test_undo_brings_the_question_back_and_drops_own_proof(signed_in: SignIn) -> None:
    client = signed_in("priya")
    case = find(client, "Susan Trial")
    item = case.item("Effect on daily life")
    path = f"/items/{item['id']}"
    assert case.send(f"{path}/not-needed", reason="Not asked here") == 200
    assert case.send(f"{path}/undo") == 200
    assert case.item("Effect on daily life") == item
    assert case.data["request"]["status"] == "waiting_for_doctor"
    page = {"document_id": case.data["documents"][0]["id"], "page": 1}
    assert case.send(f"{path}/proof", **page, quote="HIT-6 score 64", value="64") == 200
    assert case.send(f"{path}/undo") == 200
    assert case.item("Effect on daily life")["proofs"] == []


def test_undo_offers_an_older_own_proof_again(signed_in: SignIn, owner: Any) -> None:
    case = find(signed_in("priya"), "Susan Trial")
    item = case.item("Effect on daily life")
    path = f"/items/{item['id']}"
    page = {"document_id": case.data["documents"][0]["id"], "page": 1}
    owner.execute("update document set signed = 'no' where id = %s", [page["document_id"]])
    assert case.send(f"{path}/proof", **page, quote="HIT-6 score 64", value="64") == 200
    owner.execute("update document set signed = 'yes' where id = %s", [page["document_id"]])
    (own,) = case.item("Effect on daily life")["proofs"]
    for step, more in (
        ("confirm", {"proof_id": own["id"]}),
        ("proof", page | {"quote": "score 64", "value": "64"}),
    ):
        assert case.send(f"{path}/{step}", **more) == 200
        assert case.item("Effect on daily life")["settled_by"]
        assert case.send(f"{path}/undo") == 200
        assert case.item("Effect on daily life")["proofs"] == [own]
        assert case.item("Effect on daily life")["status"] == "unclear"


def test_nobody_takes_back_an_answer_of_someone_else(signed_in: SignIn) -> None:
    case = find(signed_in("priya"), "John Doe")
    path = f"/items/{case.data['items'][0]['id']}"
    assert case.send(f"{path}/confirm") == 200
    case = find(signed_in("dana"), "John Doe")
    assert case.send(f"{path}/undo") == 409


def test_an_unclear_insurance_waits_for_a_person(signed_in: SignIn, work: Work, owner: Any) -> None:
    client = signed_in("priya")
    owner.execute(
        """insert into request (clinic_id, patient_id, ehr_order_id, treatment, region, round, status, checklist_version_id)
           select clinic_id, patient_id, 'ServiceRequest/9', treatment, region, 'repeat', 'new', checklist_version_id
           from request where patient_id = (select id from patient where name = 'George Fictional')"""
    )
    made = owner.execute(
        "select id from request where ehr_order_id = 'ServiceRequest/9'"
    ).fetchone()
    case = Open(client, str(made["id"]))
    assert case.data["items"] == []
    assert not case.data["can_edit"]
    assert case.send("/approval-needed", round="first") == 200
    assert (case.data["request"]["status"], len(case.data["items"])) == ("searching", 15)
    assert case.send("/approval-needed", round="first") == 409
    work()
    assert case.load()["request"]["status"] == "needs_review"


def test_only_specialists_ask_for_a_search(signed_in: SignIn) -> None:
    case = find(signed_in("marcus"), "Susan Trial")
    item = case.item("Effect on daily life")["id"]
    assert case.send("/look-again", items=[item]) == 403
    assert case.send(f"/items/{item}/undo") == 403
    assert case.send("/approval-needed", round="first") == 403
