"""Turns a file into pages of text and pictures. A harmful file could take over whatever opens it,
so this runs in a process of its own, with limits, and answers in plain JSON, one page at a time."""

import base64
import contextlib
import json
import multiprocessing
import resource
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from multiprocessing.connection import Connection
from typing import Literal, NamedTuple, get_args

MOST_PAGES = 100
LONGEST_PAGE = 200_000
LONGEST_NAME = 300
LARGEST_PAGE = 20_000_000

# A scanned page takes two to four seconds, more on a slow server. One that takes a minute is stuck.
PAGE_SECONDS = 60
SECONDS = 900
THREADS = 4
MEMORY = 6_000_000_000

NOTES = ("text/plain", "text/html", "application/xml")

ReadBy = Literal["pypdfium2", "rapidocr", "note"]


class CannotRead(Exception):
    """The file is broken, locked, too long or takes too long."""


class Page(NamedTuple):
    text: str
    picture: bytes
    read_by: ReadBy
    # Who the whole file says it is about, where the text of the page may not show it.
    named: Sequence[str] = ()

    @property
    def maybe_handwritten(self) -> bool:
        """Nothing tells typed from handwritten reliably, not even the engine's own confidence, which
        stays high on wrong numbers. So every page read from a picture counts as maybe handwritten."""
        return self.read_by == "rapidocr"


def pack(page: Page) -> dict[str, object]:
    picture = base64.b64encode(page.picture).decode()
    return {"text": page.text, "picture": picture, "read_by": page.read_by, "named": [*page.named]}


def unpack(found: object) -> Page:
    """What comes back was made from a hostile file, so nothing in it is taken on trust."""
    try:
        text, picture, read_by, named = (found[k] for k in ("text", "picture", "read_by", "named"))  # type: ignore[index]
        page = Page(text, base64.b64decode(picture, validate=True), read_by, named)
    except KeyError, TypeError, ValueError:
        raise CannotRead("the answer makes no sense") from None
    if not isinstance(text, str) or len(text) > LONGEST_PAGE or read_by not in get_args(ReadBy):
        raise CannotRead("the answer makes no sense")
    if not isinstance(named, list) or len(named) > MOST_PAGES:
        raise CannotRead("the answer makes no sense")
    if not all(isinstance(name, str) and len(name) <= LONGEST_NAME for name in named):
        raise CannotRead("the answer makes no sense")
    if page.picture[:3] != b"\xff\xd8\xff":
        raise CannotRead("the answer makes no sense")
    return page


def media_type(content: bytes) -> str | None:
    """Looks at the content, because a file name can say anything."""
    for start, name in (
        (b"%PDF-", "application/pdf"),
        (b"\xff\xd8\xff", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"II*\x00", "image/tiff"),
        (b"MM\x00*", "image/tiff"),
    ):
        if content.startswith(start):
            return name
    return None


def read_pages(content: bytes, kind: str) -> list[Page]:
    spawn = multiprocessing.get_context("spawn")
    ours, theirs = spawn.Pipe(duplex=False)
    child = spawn.Process(target=_answer, args=(theirs, content, kind))
    child.start()
    theirs.close()
    end = time.monotonic() + SECONDS
    pages: list[Page] = []
    try:
        while (found := _next(ours, child.kill, end)) != "end":
            pages.append(unpack(found))
            if len(pages) > MOST_PAGES:
                raise CannotRead("too long")
    finally:
        child.kill()
        child.join()
        ours.close()
    if not pages:
        raise CannotRead("no pages")
    return pages


def _next(pipe: Connection, stop: Callable[[], None], end: float) -> object:
    """Stopping the child ends the wait too, even when it stopped halfway through its answer."""
    limit = threading.Timer(max(min(PAGE_SECONDS, end - time.monotonic()), 0), stop)
    limit.start()
    try:
        return json.loads(pipe.recv_bytes(LARGEST_PAGE))
    except EOFError, OSError, ValueError:
        raise CannotRead("stopped, too slow or too large") from None
    finally:
        limit.cancel()


def _answer(pipe: Connection, content: bytes, kind: str) -> None:
    # Not every system allows these limits.
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_CPU, (SECONDS * THREADS, SECONDS * THREADS))
    try:
        for page in _pages(content, kind):
            pipe.send_bytes(json.dumps(pack(page)).encode())
        pipe.send_bytes(b'"end"')
    except Exception:
        pipe.send_bytes(b"null")


def _pages(content: bytes, kind: str) -> Iterator[Page]:
    """Imported here, so the libraries that open files load only inside the limits."""
    if kind in NOTES:
        from prior_auth.documents.notes import read_note

        return read_note(content, kind)
    if media_type(content) != kind:
        raise CannotRead
    from prior_auth.documents.pictures import read_images, read_pdf

    return read_pdf(content) if kind == "application/pdf" else read_images(content)
