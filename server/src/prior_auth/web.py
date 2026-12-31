"""Asking other systems for data. No redirects, no proxies, and never more or longer than the caller allows."""

import contextlib
import json
import socket
import ssl
import time
from collections.abc import Callable, Iterator, Mapping
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from threading import Event, Timer
from typing import Any
from urllib.parse import SplitResult, urlsplit

THIS_COMPUTER = ("127.0.0.1", "localhost", "host.docker.internal")


class NoAnswer(Exception):
    """The other side did not answer, refused, or sent too much. The text never holds what it sent."""

    def __init__(self, why: str, status: int | None = None) -> None:
        super().__init__(why)
        self.status = status


class NotAllowed(NoAnswer):
    """Nothing was sent, because the address is not one we may use."""

    def __init__(self, why: str) -> None:
        super().__init__(why, 0)


def check_encrypted(url: str, what: str) -> None:
    """Patient data may cross a network only encrypted. Plain http is for a server on this computer."""
    parts = urlsplit(url)
    here = parts.scheme == "http" and parts.hostname in THIS_COMPUTER
    if not parts.hostname or not (parts.scheme == "https" or here):
        raise ValueError(f"The {what} address must start with https.")


def _connect(host: str, port: int, until: float) -> socket.socket:
    failed: OSError = TimeoutError()
    for family, kind, protocol, _, address in socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM):
        if (left := until - time.monotonic()) <= 0:
            raise TimeoutError
        link = socket.socket(family, kind, protocol)
        try:
            link.settimeout(left)
            link.connect(address)
        except OSError as error:
            link.close()
            failed = error
        else:
            return link
    raise failed


@contextlib.contextmanager
def _cut_off(link: socket.socket, until: float) -> Iterator[None]:
    """A socket's own time limit starts again with every byte, so a slow sender could go on for ever.
    The copy still reaches the connection after TLS has taken over the first one."""
    copy, late = link.dup(), Event()

    def cut() -> None:
        late.set()
        with contextlib.suppress(OSError):
            copy.shutdown(socket.SHUT_RDWR)

    timer = Timer(max(until - time.monotonic(), 0), cut)
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()
        timer.join()
        copy.close()
    if late.is_set():
        raise TimeoutError


def _ask(
    parts: SplitResult, link: socket.socket, most: int, headers: Mapping[str, str], body: bytes | None
) -> tuple[bytes, str]:  # fmt: skip
    host = parts.hostname or ""
    secure = parts.scheme == "https"
    talk = (HTTPSConnection if secure else HTTPConnection)(host, parts.port)
    talk.sock = (
        ssl.create_default_context().wrap_socket(link, server_hostname=host) if secure else link
    )
    with contextlib.closing(talk):
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        talk.request("POST" if body is not None else "GET", target, body, dict(headers))
        with talk.getresponse() as answer:
            if not 200 <= answer.status < 300:
                raise NoAnswer(f"answered {answer.status}", answer.status)
            content = answer.read(most + 1)
            if len(content) > most:
                raise NoAnswer("too large", 0)
            if answer.length:
                raise NoAnswer("cut off")
            return content, answer.headers.get_content_type()


def fetch(
    url: str, *, most: int, seconds: float, headers: Mapping[str, str] | None = None,
    body: bytes | None = None, allowed: Callable[[str], bool] = lambda address: True,
) -> tuple[bytes, str]:  # fmt: skip
    """Returns the answer and its media type. `seconds` is for everything together. `allowed` sees the
    address really connected to before anything is sent, so a name cannot change after a check."""
    until = time.monotonic() + seconds
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise NoAnswer("not a web address", 0)
        port = parts.port or (443 if parts.scheme == "https" else 80)
        with _connect(parts.hostname, port, until) as link:
            if not allowed(link.getpeername()[0]):
                raise NotAllowed("the address is not allowed")
            with _cut_off(link, until):
                found = _ask(parts, link, most, headers or {}, body)
    except (OSError, HTTPException, ValueError) as error:
        raise NoAnswer(type(error).__name__) from None
    return found


def read_json(content: bytes) -> Any:
    try:
        return json.loads(content)
    except ValueError, RecursionError:
        raise NoAnswer("not JSON") from None


def fetch_json(url: str, **options: Any) -> Any:
    return read_json(fetch(url, **options)[0])
