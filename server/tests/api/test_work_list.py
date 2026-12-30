from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import SignIn
from tests.api.test_people import id_of
from tests.api.test_review import Desk


def search(client: TestClient, **wanted: Any) -> dict[str, Any]:
    answer = client.post("/api/requests/search", json=wanted)
    assert answer.status_code == 200
    found: dict[str, Any] = answer.json()
    return found


def names(found: dict[str, Any]) -> list[str]:
    return [request["name"].split()[0] for request in found["requests"]]


def test_most_urgent_first(signed_in: SignIn) -> None:
    found = search(signed_in("priya"))
    assert names(found)[0] == "Karen"
    assert found["requests"][0]["ends_too_early"]
    assert found["counts"] == {"todo": 10, "waiting": 1, "approved": 1}


def test_mine_and_what_nobody_owns(signed_in: SignIn, owner: Any) -> None:
    owner.execute(
        """update request set assigned_to = null where patient_id =
             (select id from patient where name = 'John Doe')"""
    )
    client = signed_in("priya")
    found = search(client, mine=True)
    assert {request["owner"] for request in found["requests"]} == {"Priya Demo", None}
    desk = Desk(client, "John Doe")
    desk.act(desk.data["items"][0]["title"], "confirm")
    found = search(client, mine=True)
    assert {request["owner"] for request in found["requests"]} == {"Priya Demo"}


def test_what_is_open(signed_in: SignIn) -> None:
    found = {r["name"]: r for r in search(signed_in("priya"), view="all")["requests"]}
    mary, susan, james = (found[n] for n in ("Mary Sample", "Susan Trial", "James Demo"))
    assert (mary["missing"], mary["to_confirm"]) == (1, 14)
    assert (susan["with_doctor"], susan["to_confirm"], susan["remind"]) == (1, 0, True)
    assert james["unclear"] == 15
    assert james["treatment_name"] == "Botox for chronic migraine"


@pytest.mark.parametrize("text", ["mary", "DEMO-32", "1951-08-22", "8/22/1951"])
def test_find_a_patient(signed_in: SignIn, text: str) -> None:
    assert names(search(signed_in("priya"), view="all", text=text)) == ["Mary"]


def test_other_clinics_are_never_found(signed_in: SignIn) -> None:
    assert names(search(signed_in("priya"), view="all", text="Otto")) == []


def test_search_signs_are_plain_text(signed_in: SignIn) -> None:
    assert names(search(signed_in("priya"), view="all", text="%")) == []


def test_administrator_cannot_see_patients(signed_in: SignIn) -> None:
    assert signed_in("alex").post("/api/requests/search", json={}).status_code == 403


def test_manager_assigns_once_per_version(signed_in: SignIn) -> None:
    client = signed_in("marcus")
    mary = search(client, text="Mary")["requests"][0]
    path = f"/api/requests/{mary['id']}/assignee"
    body = {"user_id": id_of(client, "Dana"), "version": mary["version"]}
    assert client.patch(path, json=body).status_code == 204
    assert client.patch(path, json=body).status_code == 409
    assert search(client, text="Mary")["requests"][0]["owner"] == "Dana Demo"


def test_only_specialists_own_requests(signed_in: SignIn) -> None:
    client = signed_in("marcus")
    mary = search(client, text="Mary")["requests"][0]
    path = f"/api/requests/{mary['id']}/assignee"
    body = {"user_id": id_of(client, "Elena"), "version": mary["version"]}
    assert client.patch(path, json=body).status_code == 422
    body["user_id"] = id_of(client, "Dana")
    assert signed_in("priya").patch(path, json=body).status_code == 403
