from collections.abc import Callable, Iterator
from email.message import EmailMessage
from typing import Any

import pytest
from fastapi.testclient import TestClient

from prior_auth.access import mail
from prior_auth.api.app import create_app
from prior_auth.config import Settings
from prior_auth.demo.people import DEMO_PASSWORD

HEADERS = {"X-Prior-Auth": "1"}

type SignIn = Callable[[str], TestClient]


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), headers=HEADERS) as client:
        yield client


@pytest.fixture
def signed_in(client: TestClient) -> SignIn:
    """Signs in one of the demo people by first name."""

    def go(name: str) -> TestClient:
        client.cookies.clear()
        answer = client.post("/api/session", json=login(client, name))
        assert answer.status_code == 204
        return client

    return go


def login(client: TestClient, name: str) -> dict[str, str]:
    client.cookies.clear()
    people = client.get("/api/session").json()["demo"]["people"]
    email = next(p["email"] for p in people if p["name"].lower().startswith(name))
    return {"email": email, "password": DEMO_PASSWORD}


@pytest.fixture
def inbox(monkeypatch: pytest.MonkeyPatch) -> list[EmailMessage]:
    """Catches emails instead of sending them."""
    caught: list[EmailMessage] = []

    class Catcher:
        def __init__(self, *_: Any, **__: Any) -> None: ...
        def __enter__(self) -> "Catcher":
            return self

        def __exit__(self, *_: object) -> None: ...
        def send_message(self, message: EmailMessage) -> None:
            caught.append(message)

    monkeypatch.setattr(mail.smtplib, "SMTP", Catcher)
    return caught


def token_in(message: EmailMessage) -> str:
    return message.get_content().split("/set-password#")[1].split()[0]
