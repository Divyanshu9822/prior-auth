from typing import Any

from fastapi.testclient import TestClient

from tests.api.conftest import SignIn


def new(client: TestClient, **changes: Any) -> dict[str, Any]:
    checklist = client.get("/api/checklists").json()[0]["id"]
    return {
        "name": "Nora Invented", "born": "1950-04-01", "mrn": "NEW-1", "checklist_id": checklist,
        "round": "first", "planned_on": "2030-03-01",
    } | changes  # fmt: skip


def test_a_request_started_by_hand_is_ready_to_check(signed_in: SignIn) -> None:
    client = signed_in("priya")
    made = client.post("/api/requests", json=new(client))
    assert made.status_code == 201, made.text
    data = client.get(f"/api/requests/{made.json()['id']}").json()
    assert data["can_edit"]
    assert len(data["items"]) == 15
    assert {item["status"] for item in data["items"]} == {"missing"}
    again = client.post("/api/requests", json=new(client, round="repeat"))
    assert again.status_code == 201


def test_a_record_number_never_mixes_two_people(signed_in: SignIn) -> None:
    client = signed_in("priya")
    assert client.post("/api/requests", json=new(client, mrn="DEMO-32")).status_code == 409


def test_dates_must_make_sense(signed_in: SignIn) -> None:
    client = signed_in("priya")
    for changes in ({"born": "2090-01-01"}, {"planned_on": "2020-01-01"}):
        assert client.post("/api/requests", json=new(client, **changes)).status_code == 422


def test_only_specialists_start_requests(signed_in: SignIn) -> None:
    for name in ("marcus", "alex"):
        client = signed_in(name)
        assert client.post("/api/requests", json=new(client)).status_code == 403
