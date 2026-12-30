"""Asking other computers: a limit on size and time, no redirects, and only allowed addresses."""

import socket
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from prior_auth import web
from prior_auth.web import NoAnswer, fetch

OK = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n"
type Serve = Callable[..., str]


@pytest.fixture
def heard() -> list[bytes]:
    return []


@pytest.fixture
def serve(heard: list[bytes]) -> Iterator[Serve]:
    """Answers one question with these pieces, with a pause before each."""
    door = socket.create_server(("127.0.0.1", 0))

    def start(*pieces: bytes, pause: float = 0) -> str:
        def answer() -> None:
            link, _ = door.accept()
            with link:
                heard.append(link.recv(9999))
                try:
                    for piece in pieces:
                        time.sleep(pause)
                        link.sendall(piece)
                except OSError:
                    pass

        threading.Thread(target=answer, daemon=True).start()
        return f"http://127.0.0.1:{door.getsockname()[1]}/x?y=1"

    yield start
    door.close()


def test_an_answer_comes_back(serve: Serve, heard: list[bytes]) -> None:
    assert fetch(serve(OK, b"\r\nhello"), most=5, seconds=5) == (b"hello", "text/plain")
    assert heard[0].startswith(b"GET /x?y=1 HTTP/1.1\r\nHost: 127.0.0.1:")


@pytest.mark.parametrize(
    "pieces",
    [
        [OK, b"Content-Length: 40\r\n\r\n", *[b"x"] * 40],
        [OK, b"\r\n", *[b"x"] * 40],
        [OK, *[b"X-More: 1\r\n"] * 40],
        [b"HTTP/1.1 100 Continue\r\n\r\n"] * 40,
    ],
)
def test_a_slow_answer_is_cut_off(serve: Serve, pieces: list[bytes]) -> None:
    """Each piece arrives in time, but all of them together do not."""
    begin = time.monotonic()
    with pytest.raises(NoAnswer):
        fetch(serve(*pieces, pause=0.1), most=100, seconds=0.5)
    assert time.monotonic() - begin < 1.5


def test_a_slow_handshake_is_cut_off(serve: Serve) -> None:
    begin = time.monotonic()
    url = serve(b"\x16\x03\x03\x40\x00", *[b"\x02"] * 40, pause=0.1).replace("http:", "https:")
    with pytest.raises(NoAnswer):
        fetch(url, most=100, seconds=0.5)
    assert time.monotonic() - begin < 1.5


@pytest.mark.parametrize(
    "answer",
    [
        OK + b"Content-Length: 9\r\n\r\nshort",
        OK + b"Transfer-Encoding: chunked\r\n\r\n9\r\nshort",
        OK + b"\r\n" + b"x" * 101,
        b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:1/\r\n\r\n",
        b"HTTP/1.1 500 No\r\n\r\n",
    ],
)
def test_no_part_of_an_answer_counts(serve: Serve, answer: bytes) -> None:
    with pytest.raises(NoAnswer):
        fetch(serve(answer), most=100, seconds=5)


def test_nothing_is_sent_to_another_address(serve: Serve, heard: list[bytes]) -> None:
    """The address counts that was really connected to, whatever the name meant a moment ago."""
    url = serve(OK)
    with pytest.raises(NoAnswer, match="not allowed"):
        fetch(
            url, most=9, seconds=5, body=b"Mary Sample", allowed=lambda place: place != "127.0.0.1"
        )
    deadline = time.monotonic() + 2
    while not heard and time.monotonic() < deadline:
        time.sleep(0.01)
    assert heard == [b""]


def test_a_name_with_many_dead_addresses_does_not_take_longer(monkeypatch: Any) -> None:
    dead = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 9))] * 50

    def slow(self: socket.socket, address: Any) -> None:
        time.sleep(min(self.gettimeout() or 0, 0.2))
        raise TimeoutError

    monkeypatch.setattr(web.socket, "getaddrinfo", lambda *_: dead)
    monkeypatch.setattr(web.socket.socket, "connect", slow)
    begin = time.monotonic()
    with pytest.raises(NoAnswer):
        fetch("http://many.example/", most=1, seconds=0.5)
    assert time.monotonic() - begin < 1.5
