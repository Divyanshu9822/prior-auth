"""From a page that changed to a version a second manager approves."""

from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from prior_auth.ai.client import Answer, LocalAi
from prior_auth.checklists.drafts import BY_HAND
from prior_auth.config import Settings
from prior_auth.policies import jobs, pages
from prior_auth.web import NoAnswer
from prior_auth.worker import run
from prior_auth.worker.desk import Desk
from tests.api.conftest import SignIn
from tests.api.test_checklists import NEW, RULE, START
from tests.policies.pages import BASE, NEW_PAGE, NEW_RULES, OLD_PAGE

QUOTE = "better pain for at least six months"
WORDING = "Better pain for 6 months, or better movement"


class FakeAi(LocalAi):
    def __init__(self) -> None:
        super().__init__("http://127.0.0.1:1", "fake")
        self.asked: list[str] = []

    def ask(
        self, prompt: str, schema: dict[str, Any], longest: int = 3000, seconds: float = 0
    ) -> Answer:
        self.asked.append(prompt)
        row = {"action": "edit", "item": 1, "new_text": WORDING, "policy_quote": QUOTE}
        invented = row | {"policy_quote": "a sentence nobody wrote"}
        return Answer({"suggestions": [row, invented]}, 0.1)


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """What the policy site shows. Nothing in these tests goes to the internet."""
    shown = {f"{BASE}&ver=4": OLD_PAGE, f"{BASE}&ver=7": NEW_PAGE}

    def fetch(url: str, **_: Any) -> tuple[bytes, str]:
        if url not in shown:
            raise NoAnswer("answered 503", 503)
        return shown[url].encode(), "text/html"

    monkeypatch.setattr(pages, "fetch", fetch)
    monkeypatch.setattr(jobs, "PAUSE", 0)
    return shown


@pytest.fixture
def desk(settings: Settings, owner: Any) -> Iterator[Desk]:
    desk = run.open_desk(settings)
    yield replace(desk, ai=FakeAi())
    desk.queue.pool.close()


@pytest.fixture
def checklist(signed_in: SignIn) -> str:
    """An approved checklist written by Priya and approved by Marcus, with a policy typed in by hand."""
    policy = {"label": "4", "effective_from": "2026-01-01", "source_url": f"{BASE}&ver=4"}
    client = signed_in("priya")
    new = NEW | {"policy": policy, "policy_code": "L99999"}
    found = str(client.post("/api/checklists", json=new).json()["id"])
    version = client.get(f"/api/checklists/{found}").json()["versions"][0]["id"]
    path = f"/api/checklist-versions/{version}"
    assert client.post(f"{path}/rules", json=RULE).status_code == 201
    assert client.post(f"{path}/send").status_code == 204
    approval = {"effective_from": "2026-01-02"}
    assert signed_in("marcus").post(f"{path}/approve", json=approval).status_code == 204
    return found


def check_all(desk: Desk) -> None:
    """The Botox page is a real address, and the fake site does not have it."""
    for _ in range(4):
        run.add_due_jobs(desk)
        for _ in range(8):
            run.run_once(desk)


def only_ours(owner: psycopg.Connection[Any]) -> None:
    owner.execute(
        """insert into job (kind, same_work_key, clinic_id, state)
           select 'check_policy', 'policy:' || id || ':' || current_date, clinic_id, 'done'
           from policy where code <> 'L99999'"""
    )


def change_of(client: TestClient, checklist: str) -> dict[str, Any]:
    found: dict[str, Any] = client.get(f"/api/checklists/{checklist}/policy-change").json()
    return found


def outcomes(owner: psycopg.Connection[Any]) -> list[str]:
    rows = owner.execute(
        "select outcome from policy_check c join policy p on p.id = c.policy_id where p.code = 'L99999' order by c.id"
    ).fetchall()
    return [row["outcome"] for row in rows]


def test_a_change_is_found_suggested_and_approved(
    desk: Desk, site: Any, checklist: str, owner: Any, signed_in: SignIn
) -> None:
    only_ours(owner)
    check_all(desk)
    assert outcomes(owner) == ["changed"]
    client = signed_in("priya")
    change = change_of(client, checklist)
    assert (change["state"], change["before_label"], change["label"]) == ("open", "4", "7")
    (suggestion,) = change["suggestions"]
    assert suggestion["policy_quote"] == QUOTE
    assert isinstance(desk.ai, FakeAi)
    assert "First version" not in desk.ai.asked[0]

    path = f"/api/suggestions/{suggestion['id']}/decide"
    assert client.post(path, json={"accept": True}).status_code == 204
    assert client.post(path, json={"accept": False}).status_code == 409
    draft = client.get(f"/api/checklists/{checklist}").json()["versions"][0]
    assert (draft["state"], draft["rules"][0]["wording"]) == ("draft", WORDING)
    assert draft["rules"][0]["policy_label"] == "7"
    version = f"/api/checklist-versions/{draft['id']}"
    assert client.post(f"{version}/send").status_code == 204
    assert change_of(client, checklist)["state"] == "in_review"
    assert signed_in("marcus").post(f"{version}/approve", json=START).status_code == 204
    assert change_of(client, checklist)["state"] == "approved"


def test_the_one_who_accepts_cannot_approve(
    desk: Desk, site: Any, checklist: str, owner: Any, signed_in: SignIn
) -> None:
    only_ours(owner)
    check_all(desk)
    client = signed_in("marcus")
    suggestion = change_of(client, checklist)["suggestions"][0]["id"]
    accepted = {"accept": True, "wording": "Other words"}
    assert client.post(f"/api/suggestions/{suggestion}/decide", json=accepted).status_code == 204
    assert change_of(client, checklist)["suggestions"][0]["state"] == "changed"
    draft = client.get(f"/api/checklists/{checklist}").json()["versions"][0]["id"]
    assert client.post(f"/api/checklist-versions/{draft}/send").status_code == 204
    assert client.post(f"/api/checklist-versions/{draft}/approve", json=START).status_code == 403


def test_a_rejected_suggestion_is_kept(
    desk: Desk, site: Any, checklist: str, owner: Any, signed_in: SignIn
) -> None:
    only_ours(owner)
    check_all(desk)
    client = signed_in("priya")
    suggestion = change_of(client, checklist)["suggestions"][0]["id"]
    assert (
        client.post(f"/api/suggestions/{suggestion}/decide", json={"accept": False}).status_code
        == 204
    )
    change = change_of(client, checklist)
    assert (change["state"], change["suggestions"][0]["decided_by"]) == ("rejected", "Priya Demo")
    assert client.get(f"/api/checklists/{checklist}").json()["versions"][0]["state"] == "approved"


def test_without_an_ai_staff_write_the_wording(
    desk: Desk, site: Any, checklist: str, owner: Any, signed_in: SignIn
) -> None:
    only_ours(owner)
    check_all(replace(desk, ai=None))
    client = signed_in("priya")
    change = change_of(client, checklist)
    assert change["changes"]
    assert change["suggestions"] == []
    key = client.get(f"/api/checklists/{checklist}").json()["versions"][0]["rules"][0]["key"]
    own = {
        "policy_version_id": change["policy_version_id"],
        "item_key": key,
        "wording": "Our words",
        "policy_quote": "Not in the policy at all",
    }
    path = f"/api/checklists/{checklist}/own-wording"
    assert client.post(path, json=own).status_code == 422
    own["policy_quote"] = NEW_RULES.split(". ")[1]
    assert client.post(path, json=own).status_code == 204
    new = own | {"item_key": None}
    assert client.post(path, json=new).status_code == 422
    rule = {"section": "Result", "title": "Movement", "applies_to": "repeat"}
    assert client.post(path, json=new | {"rule": rule}).status_code == 204
    rules = client.get(f"/api/checklists/{checklist}").json()["versions"][0]["rules"]
    assert [rule["wording"] for rule in rules] == ["Our words", "Our words"]
    assert [s["made_by"] for s in change_of(client, checklist)["suggestions"]] == [
        "person",
        "person",
    ]


def test_rules_that_are_still_right_need_a_second_person_too(
    desk: Desk, site: Any, checklist: str, owner: Any, signed_in: SignIn
) -> None:
    only_ours(owner)
    check_all(replace(desk, ai=None))
    client = signed_in("priya")
    seen = {"policy_version_id": change_of(client, checklist)["policy_version_id"]}
    assert client.post(f"/api/checklists/{checklist}/still-right", json=seen).status_code == 204
    assert change_of(client, checklist)["state"] == "open"
    draft = client.get(f"/api/checklists/{checklist}").json()["versions"][0]["id"]
    assert client.post(f"/api/checklist-versions/{draft}/send").status_code == 204
    approve = f"/api/checklist-versions/{draft}/approve"
    assert signed_in("marcus").post(approve, json=START).status_code == 204
    assert change_of(client, checklist)["state"] == "approved"


def test_the_first_text_is_a_baseline_and_a_page_is_read_once_a_day(
    desk: Desk, site: dict[str, str], checklist: str, owner: Any, signed_in: SignIn
) -> None:
    only_ours(owner)
    site[f"{BASE}&ver=4"] = (
        OLD_PAGE.replace("View7", "View3")
        .replace("Currently in Effect", "Superseded")
        .replace("Superseded</td><td><span", "Currently in Effect</td><td><span")
    )
    check_all(desk)
    assert outcomes(owner) == ["same"]
    assert change_of(signed_in("priya"), checklist) is None
    count = "select count(*) as n from audit_event where action = 'policy_check_planned'"
    assert owner.execute(count).fetchone()["n"] == 1
    owner.execute("update job set same_work_key = same_work_key || 'x' where kind = 'check_policy'")
    only_ours(owner)
    check_all(desk)
    assert outcomes(owner) == ["same", "same"]


@pytest.mark.parametrize("status", [403, 503])
def test_a_page_that_cannot_be_read_is_reported(
    desk: Desk, site: dict[str, str], checklist: str, owner: Any, signed_in: SignIn,
    monkeypatch: pytest.MonkeyPatch, status: int,
) -> None:  # fmt: skip
    only_ours(owner)
    asked = 0

    def fetch(url: str, **_: Any) -> tuple[bytes, str]:
        nonlocal asked
        asked += 1
        raise NoAnswer("no", status)

    monkeypatch.setattr(pages, "fetch", fetch)
    run.add_due_jobs(desk)
    for _ in range(3):
        run.run_once(desk)
        owner.execute("update job set run_after = now() where state = 'waiting'")
    assert asked == (1 if status == 403 else 3)
    assert outcomes(owner) == ["failed"]
    checks = signed_in("priya").get("/api/policy-checks").json()
    ours = next(check for check in checks if check["checklist_id"] == checklist)
    assert (ours["watched"], ours["failed"], ours["read_at"]) == (True, True, None)


def test_a_draft_cannot_move_or_stop_the_watch(
    desk: Desk, site: Any, checklist: str, owner: Any, signed_in: SignIn
) -> None:
    only_ours(owner)
    client = signed_in("priya")
    policy = {"label": "9", "effective_from": "2026-01-01", "source_url": "https://other.example/x"}
    path = f"/api/checklists/{checklist}/drafts"
    assert client.post(path, json={"policy": policy}).status_code == 201
    draft = client.get(f"/api/checklists/{checklist}").json()["versions"][0]
    rule = f"/api/checklist-rules/{draft['rules'][0]['id']}"
    assert client.patch(rule, json=RULE).status_code == 204

    def is_watched() -> bool:
        checks = client.get("/api/policy-checks").json()
        return next(bool(c["watched"]) for c in checks if c["checklist_id"] == checklist)

    assert is_watched()
    check_all(desk)
    assert outcomes(owner) == ["changed"]
    version = f"/api/checklist-versions/{draft['id']}"
    owner.execute(
        "update checklist_suggestion set state = 'rejected', decided_by = %s", [draft_author(owner)]
    )
    assert client.post(f"{version}/send").status_code == 204
    assert signed_in("marcus").post(f"{version}/approve", json=START).status_code == 204
    assert not is_watched()


def draft_author(owner: Any) -> Any:
    return owner.execute("select id from app_user where name = 'Priya Demo'").fetchone()["id"]


def test_a_clinic_with_many_policies_reads_one_at_a_time(
    desk: Desk, site: Any, checklist: str, owner: Any
) -> None:
    run.add_due_jobs(desk)
    run.add_due_jobs(desk)
    row = owner.execute("select count(*) as n from job where kind = 'check_policy'").fetchone()
    assert row["n"] == 1


def test_only_a_manager_changes_order_codes(checklist: str, signed_in: SignIn) -> None:
    path = f"/api/checklists/{checklist}/order-codes"
    codes = {"codes": ["http://snomed.info/sct|123", "http://snomed.info/sct|123"]}
    assert signed_in("priya").patch(path, json=codes).status_code == 403
    client = signed_in("marcus")
    assert client.patch(path, json=codes).status_code == 204
    assert client.get(f"/api/checklists/{checklist}").json()["order_codes"] == codes["codes"][:1]
    listed = {c["id"]: c["has_order_codes"] for c in client.get("/api/checklists").json()}
    assert listed.pop(checklist)
    assert not any(listed.values())
    for bad in ("123", "javascript:x|1", "http://a b|1", "http://a|"):
        assert client.patch(path, json={"codes": [bad]}).status_code == 422
    assert client.patch(f"/api/checklists/{UUID(int=0)}/order-codes", json=codes).status_code == 404


def test_an_administrator_reads_but_never_decides(signed_in: SignIn) -> None:
    client = signed_in("alex")
    facet = next(c for c in client.get("/api/checklists").json() if c["name"].startswith("Facet"))
    change = change_of(client, facet["id"])
    suggestion = change["suggestions"][0]["id"]
    assert (
        client.post(f"/api/suggestions/{suggestion}/decide", json={"accept": True}).status_code
        == 403
    )
    seen = {"policy_version_id": change["policy_version_id"]}
    assert client.post(f"/api/checklists/{facet['id']}/still-right", json=seen).status_code == 403


def test_a_page_with_a_license_question_is_left_to_a_person(
    desk: Desk, site: dict[str, str], checklist: str, owner: Any
) -> None:
    only_ours(owner)
    site[f"{BASE}&ver=4"] = OLD_PAGE + '<button id="btnAcceptLicense">I Accept</button>'
    check_all(desk)
    assert outcomes(owner) == ["failed"]
    saved = "select content from policy_version v join policy p on p.id = v.policy_id where code = 'L99999'"
    assert [row["content"] for row in owner.execute(saved).fetchall()] == [BY_HAND]
    row = owner.execute(
        "select count(*) as n from audit_event where action = 'policy_checked:license'"
    ).fetchone()
    assert row["n"] == 1


def test_no_suggestion_is_skipped_silently(
    desk: Desk, site: Any, checklist: str, owner: Any, signed_in: SignIn
) -> None:
    only_ours(owner)
    check_all(desk)
    client = signed_in("priya")
    change = change_of(client, checklist)
    seen = {"policy_version_id": change["policy_version_id"]}
    assert client.post(f"/api/checklists/{checklist}/still-right", json=seen).status_code == 204
    draft = client.get(f"/api/checklists/{checklist}").json()["versions"][0]["id"]
    assert client.post(f"/api/checklist-versions/{draft}/send").status_code == 409
    path = f"/api/suggestions/{change['suggestions'][0]['id']}/decide"
    assert client.post(path, json={"accept": False}).status_code == 204
    assert client.post(f"/api/checklist-versions/{draft}/send").status_code == 204


def test_a_page_that_goes_back_is_left_to_a_person(
    desk: Desk, site: dict[str, str], checklist: str, owner: Any
) -> None:
    only_ours(owner)
    check_all(desk)
    owner.execute("update job set same_work_key = same_work_key || 'x' where kind = 'check_policy'")
    only_ours(owner)
    site[f"{BASE}&ver=7"] = OLD_PAGE
    check_all(desk)
    assert outcomes(owner) == ["changed", "failed"]


def test_the_demo_change_can_be_approved_by_the_other_manager(signed_in: SignIn) -> None:
    client = signed_in("priya")
    facet = next(c for c in client.get("/api/checklists").json() if c["name"].startswith("Facet"))
    suggestion = change_of(client, facet["id"])["suggestions"][0]["id"]
    accepted = {"accept": True, "wording": "Other words"}
    assert client.post(f"/api/suggestions/{suggestion}/decide", json=accepted).status_code == 204
    draft = client.get(f"/api/checklists/{facet['id']}").json()["versions"][0]["id"]
    path = f"/api/checklist-versions/{draft}"
    assert client.post(f"{path}/send").status_code == 204
    assert signed_in("marcus").post(f"{path}/approve", json=START).status_code == 204
    assert change_of(client, facet["id"])["state"] == "approved"
