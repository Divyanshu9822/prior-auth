"""Reviewing one request, from the first look to every item confirmed."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import SignIn


class Desk:
    """One person with one request open."""

    def __init__(self, client: TestClient, patient: str) -> None:
        self.client = client
        answer = client.post("/api/requests/search", json={"text": patient, "view": "all"}).json()
        self.path = f"/api/requests/{answer['requests'][0]['id']}"
        self.data: dict[str, Any] = client.get(self.path).json()

    def item(self, title: str) -> dict[str, Any]:
        return next(i for i in self.data["items"] if i["title"] == title)

    def send(self, path: str, **body: Any) -> Any:
        body = {"version": self.data["request"]["version"]} | body
        answer = self.client.post(f"{self.path}{path}", json=body)
        if answer.status_code == 200:
            self.data = answer.json()
        return answer

    def act(self, title: str, action: str, **body: Any) -> Any:
        return self.send(f"/items/{self.item(title)['id']}/{action}", **body)


MIGRAINE, HEADACHE, SCORE = (
    "Migraine days a month", "Headache days a month", "Effect on daily life, with a score",
)  # fmt: skip


def test_confirming_everything_makes_the_request_ready(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), "John Doe")
    assert desk.data["can_edit"]
    for item in desk.data["items"]:
        assert desk.act(item["title"], "confirm").status_code == 200
    assert desk.data["request"]["status"] == "ready"
    assert desk.act(MIGRAINE, "reopen").status_code == 200
    assert desk.data["request"]["status"] == "needs_review"


def test_every_quote_in_the_demo_is_on_its_page(signed_in: SignIn) -> None:
    client = signed_in("priya")
    rows = client.post("/api/requests/search", json={"view": "all"}).json()["requests"]
    for row in rows:
        data = client.get(f"/api/requests/{row['id']}").json()
        for proof in (proof for item in data["items"] for proof in item["proofs"]):
            page = f"/documents/{proof['document_id']}/pages/{proof['page']}"
            body = client.get(f"/api/requests/{row['id']}{page}").json()["body"]
            assert proof["quote"] in body, (row["name"], proof["quote"])


def test_pages_that_disagree_need_a_choice(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), "Robert Test")
    assert desk.act(HEADACHE, "confirm").status_code == 422
    right = next(p for p in desk.item(HEADACHE)["proofs"] if p["value"].startswith("18"))
    assert desk.act(HEADACHE, "confirm", proof_id=right["id"]).status_code == 200
    assert [p["id"] for p in desk.item(HEADACHE)["proofs"]] == [right["id"]]
    assert desk.item(HEADACHE)["settled_by"] == "Priya Demo"


def test_an_unsigned_page_is_never_proof(signed_in: SignIn) -> None:
    desk = Desk(signed_in("dana"), "James Demo")
    proof = desk.item(MIGRAINE)["proofs"][0]
    assert desk.act(MIGRAINE, "confirm", proof_id=proof["id"]).status_code == 422
    chosen = {"document_id": proof["document_id"], "page": 1, "quote": proof["quote"], "value": "x"}
    assert desk.act(MIGRAINE, "proof", **chosen).status_code == 200
    assert desk.item(MIGRAINE)["settled_by"] is None


def test_a_person_can_find_the_proof_themselves(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), "Mary Sample")
    page = desk.data["documents"][0]["id"]
    wrong = {"document_id": page, "page": 1, "quote": "12 migraine days", "value": "12"}
    assert desk.act(MIGRAINE, "proof", **wrong).status_code == 422
    right = wrong | {"quote": "20  headache\ndays a month"}
    assert desk.act(MIGRAINE, "proof", **right).status_code == 200
    assert desk.item(MIGRAINE)["proofs"][0]["quote"] == "20 headache days a month"


def test_proof_cannot_come_from_another_patient(signed_in: SignIn) -> None:
    client = signed_in("priya")
    john = Desk(client, "John Doe").data["documents"][0]["id"]
    linda = Desk(client, "Linda Example")
    letter = next(d for d in linda.data["documents"] if d["usable"] == "wrong_patient")
    for page in (john, letter["id"]):
        chosen = {"document_id": page, "page": 1, "quote": "not helpful", "value": "x"}
        assert linda.act("Medicines tried", "proof", **chosen).status_code == 422
    assert client.get(f"{linda.path}/documents/{john}/pages/1").status_code == 404


def test_question_from_asking_to_no_answer(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), "Mary Sample")
    for item in desk.data["items"]:
        if item["title"] != MIGRAINE:
            desk.act(item["title"], "confirm")
    item = desk.item(MIGRAINE)["id"]
    assert desk.send("/questions", wording="How many?", items=[item]).status_code == 200
    assert desk.data["request"]["status"] == "waiting_for_doctor"
    assert desk.item(MIGRAINE)["question"] == "How many?"
    assert desk.send("/questions", wording="Again?", items=[item]).status_code == 409
    assert desk.act(MIGRAINE, "end-question", outcome="cannot_confirm").status_code == 200
    assert desk.data["request"]["status"] == "needs_review"


def test_not_needed_takes_a_reason(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), "John Doe")
    title = "Use of a CGRP medicine"
    assert desk.act(title, "not-needed", reason=" ").status_code == 422
    assert desk.act(title, "not-needed", reason="None is used").status_code == 200
    assert desk.item(title)["settle_note"] == "None is used"


def test_wrong_finding_is_removed(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), "John Doe")
    assert desk.act(MIGRAINE, "reject", why="newer_note").status_code == 200
    assert (desk.item(MIGRAINE)["status"], desk.item(MIGRAINE)["proofs"]) == ("missing", [])


def test_an_old_screen_cannot_overwrite_newer_work(signed_in: SignIn) -> None:
    client = signed_in("priya")
    first, second = Desk(client, "John Doe"), Desk(client, "John Doe")
    assert first.act(MIGRAINE, "confirm").status_code == 200
    assert second.act(MIGRAINE, "reject", why="newer_note").status_code == 409


@pytest.mark.parametrize("name", ["William Mock", "Karen Testcase", "Patricia Specimen"])
def test_a_sent_request_is_locked(signed_in: SignIn, name: str) -> None:
    desk = Desk(signed_in("priya"), name)
    assert not desk.data["can_edit"]
    assert desk.act(HEADACHE, "reopen").status_code == 409


def test_who_may_open_and_change(signed_in: SignIn) -> None:
    client = signed_in("marcus")
    desk = Desk(client, "Linda Example")
    assert not desk.data["can_edit"]
    assert desk.act(MIGRAINE, "confirm").status_code == 403
    letter = next(d for d in desk.data["documents"] if d["usable"] == "wrong_patient")
    assert client.get(f"{desk.path}/documents/{letter['id']}/pages/1").status_code == 403
    assert signed_in("alex").get(desk.path).status_code == 403


def test_history_shows_views_to_managers_only(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), "John Doe")
    desk.act(MIGRAINE, "confirm")
    seen = desk.client.get(f"{desk.path}/history").json()
    assert (seen[0]["action"], seen[0]["target"]) == ("item_confirmed", MIGRAINE)
    assert {entry["area"] for entry in seen} == {"request"}
    managed = signed_in("marcus").get(f"{desk.path}/history").json()
    assert "request_opened" in {entry["action"] for entry in managed}
