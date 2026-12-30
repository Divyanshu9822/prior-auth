"""Building the package, sending it, recording the answer and trying again."""

import io
import re
from datetime import date, timedelta
from typing import Any

import pypdfium2
import pytest

from prior_auth.packages.contents import Contents
from prior_auth.packages.pdf import build
from tests.api.conftest import SignIn
from tests.api.test_review import HEADACHE, MIGRAINE, Desk

GEORGE, WILLIAM, PATRICIA = "George Fictional", "William Mock", "Patricia Specimen"


def today(desk: Desk) -> date:
    return date.fromisoformat(desk.client.get("/api/session").json()["person"]["today"])


def words(pdf: bytes) -> list[str]:
    document = pypdfium2.PdfDocument(io.BytesIO(pdf))
    return [page.get_textpage().get_text_bounded() for page in document]


def test_the_package_holds_the_proof_and_nothing_else(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), GEORGE)
    assert desk.send("/package").status_code == 200
    built = desk.data["package"]
    assert built["current"]
    file = desk.client.get(f"{desk.path}/package/1/file")
    assert file.headers["content-type"] == "application/pdf"
    pages = words(file.content)
    assert len(pages) == built["pages"]
    assert all(GEORGE in page and f"of {len(pages)}" in page for page in pages)
    used = {p["document_id"] for item in desk.data["items"] for p in item["proofs"]}
    records = [page for page in pages if "From the patient's record" in page]
    assert len(records) == len(used)
    assert all("Proof index" in p or "Neurology" in p for p in pages[1:])
    assert "Proof index" in pages[1]
    picture = desk.client.get(f"{desk.path}/package/1/pages/1")
    assert picture.headers["content-type"] == "image/png"
    assert desk.client.get(f"{desk.path}/package/1/pages/99").status_code == 404


def test_page_numbers_hold_when_the_index_is_long() -> None:
    request = {
        "name": "Mary Sample", "born": date(1951, 8, 22), "mrn": "1", "clinic": "C", "round": "first",
        "planned_on": None, "treatment": "T", "payer": "P", "region": "R", "policy": "L1",
        "checklist": 1, "is_retry": False, "earlier_number": None,
    }  # fmt: skip
    base = {"author": "A", "signed": "yes", "written_on": None, "source": "ehr", "body": "x"}
    for count in range(12, 46):
        pages = [
            base | {"document": str(n), "number": 1, "title": f"Note{n}x"} for n in range(count)
        ]
        answers = [
            {"wording": "Rule " * 9, "status": "found", "reason": None,
             "proofs": [{"document": str(n), "page": 1, "value": f"Value{n}x"}]}
            for n in range(count)
        ]  # fmt: skip
        shown = words(build(Contents(request, answers), pages, {}, made_up=True)[0])
        index = " ".join(" ".join(shown).split())
        for n in range(count):
            found = re.search(rf"Page (\d+): Note{n}x", index)
            assert found
            assert f"Note{n}x" in shown[int(found[1]) - 1]


def test_a_change_makes_the_package_old(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), GEORGE)
    desk.send("/package")
    desk.act(MIGRAINE, "reopen")
    assert desk.send("/package").status_code == 409
    desk.act(MIGRAINE, "confirm")
    assert not desk.data["package"]["current"]
    sent = {"method": "fax", "sent_on": str(today(desk))}
    assert desk.send("/submission", **sent).status_code == 409
    desk.send("/package")
    assert desk.data["package"]["number"] == 2
    assert desk.send("/submission", **sent).status_code == 200
    assert desk.data["request"]["status"] == "sent"
    assert not desk.data["can_edit"]


def test_nothing_is_sent_without_a_package_or_on_a_wrong_day(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), GEORGE)
    now = today(desk)
    assert desk.send("/submission", method="fax", sent_on=str(now)).status_code == 409
    desk.send("/package")
    for day in (now + timedelta(days=1), now - timedelta(days=3)):
        assert desk.send("/submission", method="fax", sent_on=str(day)).status_code == 422


@pytest.mark.parametrize(
    "answer",
    [
        {"outcome": "approved"},
        {"outcome": "not_approved", "tracking_number": "T1"},
        {"outcome": "approved", "tracking_number": "T1", "decided_on": "2020-01-01"},
        {"outcome": "approved", "tracking_number": "T1", "decided_on": "2090-01-01"},
    ],
)
def test_an_answer_needs_its_details(signed_in: SignIn, answer: dict[str, Any]) -> None:
    desk = Desk(signed_in("dana"), WILLIAM)
    body = {"decided_on": str(today(desk))} | answer
    assert desk.send("/decision", **body).status_code == 422


def test_an_approval_counts_its_days(signed_in: SignIn) -> None:
    desk = Desk(signed_in("dana"), WILLIAM)
    now = today(desk)
    body = {"outcome": "approved", "tracking_number": "T1", "decided_on": str(now)}
    assert desk.send("/decision", **body).status_code == 200
    assert desk.data["decision"]["last_valid_day"] == str(now + timedelta(days=119))
    assert desk.send("/decision", **body).status_code == 409


def test_a_new_try_keeps_the_rest(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), PATRICIA)
    old = desk.data
    wanted = desk.item(HEADACHE)["id"]
    made = desk.send("/next-try", items=[wanted])
    assert made.status_code == 201, made.text
    new = desk.client.get(f"/api/requests/{made.json()['id']}").json()
    states = {i["title"]: (i["status"], i["settled_by"]) for i in new["items"]}
    assert states.pop(HEADACHE) == ("found", None)
    assert all(by for status, by in states.values() if status != "not_needed")
    assert new["previous"]["reasons"] == old["decision"]["reasons"]
    assert new["request"]["is_retry"]
    before = desk.client.get(desk.path).json()
    assert before["request"]["status"] == "closed"
    assert before["next_id"] == made.json()["id"]
    assert before["items"] == old["items"]
    assert desk.send("/next-try", items=[wanted]).status_code == 409


def test_a_new_try_takes_only_its_own_items(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), PATRICIA)
    assert desk.send("/next-try", items=[desk.data["request"]["id"]]).status_code == 422


def test_date_and_closing(signed_in: SignIn) -> None:
    desk = Desk(signed_in("dana"), "Karen Testcase")
    assert desk.data["request"]["ends_too_early"]
    last = desk.data["decision"]["last_valid_day"]
    assert desk.send("/planned-date", planned_on=last).status_code == 200
    assert not desk.data["request"]["ends_too_early"]
    assert desk.send("/planned-date", planned_on="2020-01-01").status_code == 422
    assert desk.send("/close", why="treated").status_code == 200
    found = desk.client.post(
        "/api/requests/search", json={"view": "all", "text": "Karen Testcase"}
    ).json()["requests"]
    assert found == []
    assert desk.send("/planned-date", planned_on=last).status_code == 409


def test_managers_look_but_do_not_act(signed_in: SignIn) -> None:
    desk = Desk(signed_in("marcus"), WILLIAM)
    assert desk.client.get(f"{desk.path}/package/1/pages/1").status_code == 200
    assert desk.client.get(f"{desk.path}/package/1/file").status_code == 403
    body = {"outcome": "approved", "tracking_number": "T1", "decided_on": str(today(desk))}
    assert desk.send("/decision", **body).status_code == 403
    assert desk.send("/close", why="treated").status_code == 403
    assert desk.send("/package").status_code == 403


def test_administrators_see_no_package(signed_in: SignIn) -> None:
    path = Desk(signed_in("dana"), WILLIAM).path
    client = signed_in("alex")
    assert client.get(f"{path}/package/1/pages/1").status_code == 403


def test_an_unchanged_package_is_not_built_twice(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), GEORGE)
    desk.send("/package")
    assert desk.send("/package").status_code == 200
    assert desk.data["package"]["number"] == 1


def test_a_page_behind_an_item_not_needed_stays_out(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), GEORGE)
    for item in desk.data["items"]:
        desk.act(item["title"], "reopen")
        desk.act(item["title"], "not-needed", reason="Does not apply")
    assert desk.data["request"]["status"] == "ready"
    desk.send("/package")
    pages = words(desk.client.get(f"{desk.path}/package/1/file").content)
    assert not any("From the patient's record" in page for page in pages)


def test_the_longest_allowed_text_still_fits() -> None:
    long = "W" * 40 + " "
    request = {
        "name": "N" * 120, "born": date(1951, 8, 22), "mrn": "1", "clinic": "C" * 120, "round": "first",
        "planned_on": None, "treatment": "T" * 120, "payer": "P" * 120, "region": "R", "policy": "L1",
        "checklist": 1, "is_retry": True, "earlier_number": "9" * 60,
    }  # fmt: skip
    answers = [
        {"wording": long * 48, "status": "not_needed", "reason": "x" * 300, "proofs": []},
        {"wording": "a\n" * 1000, "status": "not_needed", "reason": "y", "proofs": []},
    ]
    outline = build(Contents(request, answers), [], {}, made_up=True)[1]
    assert outline[:2] == ["Request details", "Proof index"]
    assert len(outline) > 2
    assert set(outline[2:]) == {"Proof index"}


def test_history_and_older_activity_are_recorded(signed_in: SignIn) -> None:
    desk = Desk(signed_in("marcus"), WILLIAM)

    def newest() -> list[str]:
        entries = desk.client.get("/api/activity").json()["entries"]
        return [entry["action"] for entry in entries[:2]]

    desk.client.get(f"{desk.path}/history")
    assert newest()[0] == "history_opened"
    desk.client.get("/api/activity?before=999999999")
    assert newest()[:2] == ["activity_viewed", "activity_viewed"]


def test_an_unknown_item_leaves_no_entry(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), "John Doe")
    path = f"/items/{desk.data['request']['id']}/reject"
    assert desk.send(path, why="other_topic").status_code == 404


def test_a_reopened_item_that_was_not_needed_is_open_again(signed_in: SignIn) -> None:
    desk = Desk(signed_in("priya"), GEORGE)
    desk.act(MIGRAINE, "reopen")
    assert desk.act(MIGRAINE, "not-needed", reason="Does not apply").status_code == 200
    now = str(today(desk))
    assert desk.send("/package").status_code == 200
    assert desk.send("/submission", method="fax", sent_on=now).status_code == 200
    refusal = {
        "outcome": "not_approved",
        "tracking_number": "T1",
        "decided_on": now,
        "reasons": "x",
    }
    assert desk.send("/decision", **refusal).status_code == 200
    items = [desk.item(MIGRAINE)["id"], desk.item(HEADACHE)["id"]]
    desk.path = f"/api/requests/{desk.send('/next-try', items=items).json()['id']}"
    desk.data = desk.client.get(desk.path).json()
    assert (desk.item(MIGRAINE)["status"], desk.item(MIGRAINE)["settled_by"]) == ("missing", None)
    assert desk.act(HEADACHE, "confirm").status_code == 200
    assert desk.data["request"]["status"] == "needs_review"
