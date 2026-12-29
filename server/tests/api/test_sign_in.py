from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
from fastapi.testclient import TestClient

from prior_auth.demo.people import DEMO_PASSWORD
from tests.api.conftest import SignIn, login, token_in

NEW_PASSWORD = "copper lantern river moss"


def test_sign_in_and_out(signed_in: SignIn) -> None:
    client = signed_in("priya")
    person = client.get("/api/session").json()["person"]
    assert person["name"] == "Priya Demo"
    assert person["roles"] == ["specialist"]
    assert client.delete("/api/session?reason=lock").status_code == 204
    assert client.get("/api/session").json()["person"] is None


def test_signing_out_ends_the_session_on_the_server(signed_in: SignIn) -> None:
    client = signed_in("priya")
    cookie = dict(client.cookies)
    client.delete("/api/session")
    client.cookies.update(cookie)
    assert client.post("/api/requests/search", json={}).status_code == 401


def test_cookie_cannot_be_read_by_scripts_or_other_sites(client: TestClient) -> None:
    answer = client.post("/api/session", json=login(client, "priya"))
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie


def test_other_sites_cannot_act_for_someone(client: TestClient) -> None:
    answer = client.post("/api/session", json=login(client, "priya"), headers={"X-Prior-Auth": ""})
    assert answer.status_code == 403


def test_wrong_password_and_unknown_email_look_the_same(client: TestClient) -> None:
    known = login(client, "priya") | {"password": "wrong"}
    unknown = {"email": "nobody@demo.example", "password": "wrong"}
    answers = [client.post("/api/session", json=body) for body in (known, unknown)]
    assert [a.status_code for a in answers] == [401, 401]
    assert answers[0].json() == answers[1].json()


def test_account_pauses_after_five_wrong_passwords(client: TestClient) -> None:
    right = login(client, "priya")
    for _ in range(5):
        client.post("/api/session", json=right | {"password": "wrong"})
    assert client.post("/api/session", json=right).status_code == 401


def test_errors_never_repeat_what_was_typed(client: TestClient) -> None:
    answer = client.post("/api/session", json={"email": "x", "password": "my secret"})
    assert answer.status_code == 422
    assert "my secret" not in answer.text


def test_reset_password(client: TestClient, inbox: list[Any]) -> None:
    who = login(client, "priya")
    assert client.post("/api/password-links", json={"email": who["email"]}).status_code == 202
    token = token_in(inbox[0])
    new = {"token": token, "password": NEW_PASSWORD}
    assert client.post("/api/password", json=new).status_code == 204
    assert client.post("/api/password", json=new).status_code == 410
    assert client.post("/api/session", json=who).status_code == 401
    assert client.post("/api/session", json=who | {"password": NEW_PASSWORD}).status_code == 204


def test_unknown_email_gets_the_same_answer_and_no_mail(
    client: TestClient, inbox: list[Any]
) -> None:
    known = client.post("/api/password-links", json={"email": login(client, "dana")["email"]})
    unknown = client.post("/api/password-links", json={"email": "nobody@demo.example"})
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert len(inbox) == 1


def test_weak_passwords(client: TestClient) -> None:
    for weak in ("short", "aaaaaaaaaaaaaaaa", "abcabcabcabcabc", "Password 123456789"):
        body = {"token": "x" * 30, "password": weak}
        assert client.post("/api/password", json=body).status_code == 422


def test_secrets_are_not_stored(
    client: TestClient, owner: psycopg.Connection[Any], inbox: list[Any]
) -> None:
    client.post("/api/session", json=login(client, "priya"))
    client.post("/api/password-links", json={"email": "dana.demo@demo.example"})
    session = next(iter(client.cookies.values()))
    stored = str(owner.execute("select token_hash from session").fetchall())
    stored += str(owner.execute("select token_hash from password_link").fetchall())
    stored += str(owner.execute("select password_hash from app_user").fetchall())
    assert session not in stored
    assert token_in(inbox[0]) not in stored
    assert DEMO_PASSWORD not in stored


def test_many_tries_at_once_count_one_by_one(
    client: TestClient, owner: psycopg.Connection[Any]
) -> None:
    right = login(client, "priya")
    bodies = [right | {"password": "wrong"}] * 20 + [right]
    with ThreadPoolExecutor(20) as threads:
        answers = list(threads.map(lambda body: client.post("/api/session", json=body), bodies))
    assert {answer.status_code for answer in answers[:20]} == {401}
    assert answers[20].status_code in (204, 401)
    row = owner.execute(
        "select count(*) as n from audit_event where action = 'sign_in' and result = 'failed'"
    ).fetchone()
    assert row
    assert row["n"] <= 9
