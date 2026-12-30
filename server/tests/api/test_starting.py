from typing import Any

import pytest
from fastapi.testclient import TestClient

from prior_auth.config import Settings
from tests.api.conftest import SignIn


def new(client: TestClient, **changes: Any) -> dict[str, Any]:
    checklist = client.get("/api/checklists").json()[0]["id"]
    return {
        "name": "Nora Invented", "born": "1950-04-01", "mrn": "NEW-1", "checklist_id": checklist,
        "round": "first", "planned_on": "2030-03-01",
    } | changes  # fmt: skip


def test_a_request_started_by_hand_is_searched_first(signed_in: SignIn) -> None:
    client = signed_in("priya")
    made = client.post("/api/requests", json=new(client))
    assert made.status_code == 201, made.text
    data = client.get(f"/api/requests/{made.json()['id']}").json()
    assert (data["request"]["status"], data["working"]) == ("searching", True)
    assert not data["can_edit"]
    assert len(data["items"]) == 15
    assert {item["status"] for item in data["items"]} == {"could_not_check"}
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


def test_without_an_ehr_staff_start_right_away(
    signed_in: SignIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A clinic that adds every file by hand never waits for a search that cannot come."""
    for name in ("reads_ehr", "searches"):
        monkeypatch.setattr(Settings, name, property(lambda _: False))
    client = signed_in("priya")
    path = f"/api/requests/{client.post('/api/requests', json=new(client)).json()['id']}"
    data = client.get(path).json()
    assert data["can_edit"]
    assert not data["working"]
    assert {item["status"] for item in data["items"]} == {"missing"}
    look = {"version": data["request"]["version"], "items": [data["items"][0]["id"]]}
    assert client.post(f"{path}/look-again", json=look).status_code == 409


def test_a_wrong_detail_is_named_as_on_the_screen(signed_in: SignIn) -> None:
    client = signed_in("priya")
    answer = client.post("/api/requests", json=new(client, mrn="?", born="soon"))
    assert answer.status_code == 422
    assert answer.json()["detail"] == "Check these fields: Birth date, Record number (MRN)."
    hidden = client.post("/api/requests", json=new(client) | {"checklist_id": "x", "round": 1})
    assert "checklist_id" not in hidden.text
