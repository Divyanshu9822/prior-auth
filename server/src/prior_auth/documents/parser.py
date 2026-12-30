"""The only part that opens files from outside. It runs alone: no network, no keys, no database, no stored files.
The reader hands it one file at a time over a local socket and gets plain pages back."""

import contextlib
import json
import logging
import socket
import sys
import time
from pathlib import Path

from prior_auth.documents.pages import (
    MOST_PAGES,
    SECONDS,
    CannotRead,
    Page,
    pack,
    read_pages,
    unpack,
)

log = logging.getLogger(__name__)

LARGEST_FILE = 26_000_000
LARGEST_ANSWER = 160_000_000


def _send(link: socket.socket, body: bytes) -> None:
    link.sendall(len(body).to_bytes(8, "big") + body)


def _receive(link: socket.socket, most: int, until: float) -> bytes:
    def take(count: int) -> bytes:
        found = bytearray()
        while len(found) < count:
            link.settimeout(max(until - time.monotonic(), 0.01))
            part = link.recv(min(count - len(found), 1 << 20))
            if not part:
                raise CannotRead("the other side stopped")
            found += part
        return bytes(found)

    size = int.from_bytes(take(8), "big")
    if size > most:
        raise CannotRead("too large")
    return take(size)


def serve(place: Path) -> None:
    place.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX) as door:
        door.bind(str(place))
        door.listen(4)
        while True:
            link, _ = door.accept()
            with link:
                try:
                    answer_one(link)
                except Exception as error:
                    log.error("%s while answering", type(error).__name__)


def answer_one(link: socket.socket) -> None:
    end = time.monotonic() + 30
    kind = _receive(link, 100, end).decode()
    content = _receive(link, LARGEST_FILE, end)
    try:
        body = json.dumps([pack(page) for page in read_pages(content, kind)]).encode()
    except CannotRead:
        body = b"null"
    link.settimeout(30)
    _send(link, body)


def ask_parser(place: Path, content: bytes, kind: str) -> list[Page]:
    with socket.socket(socket.AF_UNIX) as link:
        link.settimeout(30)
        link.connect(str(place))
        _send(link, kind.encode())
        _send(link, content)
        body = _receive(link, LARGEST_ANSWER, time.monotonic() + SECONDS + 30)
    try:
        found = json.loads(body)
    except ValueError:
        raise CannotRead("the answer makes no sense") from None
    if not isinstance(found, list) or not 0 < len(found) <= MOST_PAGES:
        raise CannotRead("broken, locked or too long")
    return [unpack(page) for page in found]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    with contextlib.suppress(KeyboardInterrupt):
        serve(Path(sys.argv[1]))
