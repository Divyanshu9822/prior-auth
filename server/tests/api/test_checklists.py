from typing import Any

from fastapi.testclient import TestClient

from tests.api.conftest import SignIn

NEW = {
    "name": "Facet joint injections for back pain",
    "payer": "Medicare",
    "region": "J15",
    "policy_code": "L38773",
    "policy_title": "Facet Joint Interventions",
    "policy": {
        "label": "1",
        "effective_from": "2026-04-09",
        "source_url": "https://www.cms.gov/example",
    },
    "answer_days": 7,
    "approval_days": 120,
}
RULE = {
    "section": "Diagnosis",
    "title": "How long the pain has lasted",
    "wording": "Back pain for 3 months",
    "policy_quote": "Pain of at least 3 months.",
    "applies_to": "first",
}
START = {"effective_from": "2030-01-01"}


def add(client: TestClient, **changes: Any) -> str:
    answer = client.post("/api/checklists", json=NEW | changes)
    assert answer.status_code == 201, answer.text
    return str(answer.json()["id"])


def newest(client: TestClient, checklist: str) -> dict[str, Any]:
    found: dict[str, Any] = client.get(f"/api/checklists/{checklist}").json()["versions"][0]
    return found


def test_new_treatment_from_draft_to_use(signed_in: SignIn) -> None:
    client = signed_in("priya")
    checklist = add(client)
    version = newest(client, checklist)["id"]
    path = f"/api/checklist-versions/{version}"
    assert client.post(f"{path}/send").status_code == 409
    assert client.post(f"{path}/rules", json=RULE).status_code == 201
    assert client.post(f"{path}/send").status_code == 204
    assert client.post(f"{path}/approve", json=START).status_code == 403
    client = signed_in("marcus")
    assert client.post(f"{path}/rules", json=RULE).status_code == 409
    assert client.post(f"{path}/approve", json=START).status_code == 204
    done = newest(client, checklist)
    assert (done["state"], done["approved_by"]) == ("approved", "Marcus Demo")
    entries = client.get("/api/activity?area=checklist").json()["entries"]
    assert entries[0]["action"] == "version_approved"
    assert entries[0]["target"] == NEW["name"]


def test_change_keeps_the_old_version(signed_in: SignIn) -> None:
    client = signed_in("marcus")
    (botox,) = client.get("/api/checklists").json()
    before = newest(client, botox["id"])
    policy = {**NEW["policy"], "label": "8"}  # type: ignore[dict-item]
    path = f"/api/checklists/{botox['id']}/drafts"
    assert client.post(path, json={"policy": policy}).status_code == 201
    assert client.post(path, json={}).status_code == 409
    draft = newest(client, botox["id"])
    assert len(draft["rules"]) == len(before["rules"])
    first = draft["rules"][0]
    assert first["policy_label"] == "7"
    change = RULE | {"retired": True}
    assert client.patch(f"/api/checklist-rules/{first['id']}", json=change).status_code == 204
    versions = client.get(f"/api/checklists/{botox['id']}").json()["versions"]
    assert versions[0]["rules"][0]["policy_label"] == "8"
    assert versions[0]["rules"][0]["retired"]
    assert versions[1]["rules"] == before["rules"]


def test_writer_cannot_approve_even_as_manager(signed_in: SignIn) -> None:
    client = signed_in("marcus")
    version = newest(client, add(client))["id"]
    path = f"/api/checklist-versions/{version}"
    client.post(f"{path}/rules", json=RULE)
    client.post(f"{path}/send")
    assert client.post(f"{path}/approve", json=START).status_code == 403
    client = signed_in("elena")
    assert client.post(f"{path}/return").status_code == 204
    assert client.patch(path, json={"answer_days": 5, "approval_days": 60}).status_code == 204


def test_administrator_only_reads(signed_in: SignIn) -> None:
    client = signed_in("alex")
    assert client.get("/api/checklists").status_code == 200
    assert client.post("/api/checklists", json=NEW).status_code == 403


def test_policy_link_must_be_https(signed_in: SignIn) -> None:
    client = signed_in("priya")
    policy = {**NEW["policy"], "source_url": "javascript:alert(1)"}  # type: ignore[dict-item]
    assert client.post("/api/checklists", json=NEW | {"policy": policy}).status_code == 422


def test_same_treatment_once_per_region(signed_in: SignIn) -> None:
    client = signed_in("priya")
    add(client)
    assert client.post("/api/checklists", json=NEW).status_code == 409
    add(client, region="J5")
