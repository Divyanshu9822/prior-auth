from typing import Any

import pytest
from fastapi.testclient import TestClient

from prior_auth.demo.people import DEMO_PASSWORD
from tests.api.conftest import SignIn, token_in

NEW = {"name": "Noor Example", "email": "noor@demo.example", "roles": ["specialist"]}


def id_of(client: TestClient, name: str) -> str:
    people = client.get("/api/people").json()
    return next(p["id"] for p in people if p["name"].startswith(name))


def roles_of(client: TestClient, name: str) -> list[str]:
    people = client.get("/api/people").json()
    return next(p["roles"] for p in people if p["name"].startswith(name))


def change(client: TestClient, name: str, role: str, password: str) -> int:
    changes = [{"user_id": id_of(client, name), "role": role, "give": True}]
    body = {"changes": changes, "confirm": password}
    return client.post("/api/people/roles", json=body).status_code


def test_role_change_needs_the_password(signed_in: SignIn) -> None:
    client = signed_in("alex")
    assert change(client, "Dana", "manager", "wrong") == 422
    assert roles_of(client, "Dana") == ["specialist"]
    assert change(client, "Dana", "manager", DEMO_PASSWORD) == 204
    assert roles_of(client, "Dana") == ["manager", "specialist"]


def test_own_roles_cannot_be_changed(signed_in: SignIn) -> None:
    assert change(signed_in("alex"), "Alex", "specialist", DEMO_PASSWORD) == 403


@pytest.mark.parametrize("who", ["priya", "marcus"])
def test_only_administrators_manage_people(signed_in: SignIn, who: str) -> None:
    client = signed_in(who)
    assert change(client, "Dana", "manager", DEMO_PASSWORD) == 403
    assert client.post("/api/people", json=NEW | {"confirm": DEMO_PASSWORD}).status_code == 403
    assert all("email" not in person for person in client.get("/api/people").json())


def test_new_person_chooses_their_own_password(signed_in: SignIn, inbox: list[Any]) -> None:
    client = signed_in("alex")
    answer = client.post("/api/people", json=NEW | {"confirm": DEMO_PASSWORD})
    assert answer.status_code == 201
    assert "token" not in answer.text
    assert client.post("/api/people", json=NEW | {"confirm": DEMO_PASSWORD}).status_code == 409
    client.cookies.clear()
    password = "quiet orchard seven bells"
    body = {"token": token_in(inbox[0]), "password": password}
    assert client.post("/api/password", json=body).status_code == 204
    login = {"email": NEW["email"], "password": password}
    assert client.post("/api/session", json=login).status_code == 204


def test_switching_off_an_account_ends_access_at_once(signed_in: SignIn) -> None:
    client = signed_in("dana")
    dana = dict(client.cookies)
    client = signed_in("alex")
    body = {"active": False, "confirm": DEMO_PASSWORD}
    assert client.post(f"/api/people/{id_of(client, 'Dana')}/active", json=body).status_code == 204
    client.cookies.clear()
    client.cookies.update(dana)
    assert client.post("/api/requests/search", json={}).status_code == 401
    client = signed_in("alex")
    body["active"] = True
    assert client.post(f"/api/people/{id_of(client, 'Dana')}/active", json=body).status_code == 204
    client.cookies.clear()
    client.cookies.update(dana)
    assert client.post("/api/requests/search", json={}).status_code == 401


def test_administrators_have_no_other_role(signed_in: SignIn) -> None:
    client = signed_in("alex")
    assert change(client, "Dana", "administrator", DEMO_PASSWORD) == 422
    both = NEW | {"roles": ["administrator", "specialist"], "confirm": DEMO_PASSWORD}
    assert client.post("/api/people", json=both).status_code == 422
    swap = [
        {"user_id": id_of(client, "Dana"), "role": "administrator", "give": True},
        {"user_id": id_of(client, "Dana"), "role": "specialist", "give": False},
    ]
    body = {"changes": swap, "confirm": DEMO_PASSWORD}
    assert client.post("/api/people/roles", json=body).status_code == 204
    assert roles_of(client, "Dana") == ["administrator"]
