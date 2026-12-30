"""Where patient text may go when the AI is asked."""

import socket
from typing import Any

import pytest

from prior_auth.ai.client import LocalAi, is_private
from prior_auth.web import NoAnswer


def test_the_ai_is_asked_only_at_a_private_address(monkeypatch: Any) -> None:
    """A name may mean another computer by the time it is used."""
    with socket.create_server(("127.0.0.1", 0)) as door:
        ai = LocalAi(f"http://localhost:{door.getsockname()[1]}/v1", "m")
        monkeypatch.setattr("prior_auth.ai.client.PRIVATE", [])
        with pytest.raises(NoAnswer, match="not allowed"):
            ai.ask("Mary Sample", {})
        link, _ = door.accept()
        with link:
            assert link.recv(99) == b""


@pytest.mark.parametrize(
    ("address", "private"),
    [
        ("127.0.0.1", True),
        ("::1", True),
        ("192.168.65.254", True),
        ("172.17.0.1", True),
        ("10.1.2.3", True),
        ("fdc4:f303:9324::254", True),
        ("::ffff:192.168.1.4", True),
        ("8.8.8.8", False),
        ("::ffff:8.8.8.8", False),
        ("2606:4700::1111", False),
        ("2002:808:808::1", False),
        ("2001:0:808:808::1", False),
        ("64:ff9b::808:808", False),
        ("64:ff9b:1::808:808", False),
        ("169.254.169.254", False),
        ("fe80::1%en0", False),
        ("100.64.0.1", False),
    ],
)
def test_which_addresses_are_private(address: str, private: bool) -> None:
    assert is_private(address) is private


@pytest.mark.parametrize("url", ["http://192.168.1.4:8098/v1", "http://ai.example/v1", "file:///x"])
def test_patient_text_crosses_a_network_only_encrypted(url: str) -> None:
    with pytest.raises(ValueError, match="https"):
        LocalAi(url, "m")
    for fine in ("https://192.168.1.4/v1", "http://host.docker.internal:8098/v1"):
        LocalAi(fine, "m")
