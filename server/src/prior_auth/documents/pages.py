"""Turns a file into pages of text and pictures. A harmful file could take over whatever opens it,
so this runs in a process of its own, with limits, and answers in plain JSON."""

import base64
import contextlib
import io
import json
import multiprocessing
import resource
import threading
import warnings
from multiprocessing.connection import Connection
from typing import Any, NamedTuple

MOST_PAGES = 100
SECONDS = 90
MEMORY = 1_500_000_000
WIDEST = 1700
LARGEST = 160_000_000
LONGEST_PAGE = 200_000


class CannotRead(Exception):
    """The file is broken, locked, too long or takes too long."""


class Page(NamedTuple):
    text: str
    picture: bytes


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


def read_pages(content: bytes) -> list[Page]:
    ours, theirs = multiprocessing.get_context("spawn").Pipe(duplex=False)
    child = multiprocessing.get_context("spawn").Process(target=_answer, args=(theirs, content))
    child.start()
    theirs.close()
    # Stopping the child ends the wait below too, even when it stopped halfway through its answer.
    limit = threading.Timer(SECONDS, child.kill)
    limit.start()
    try:
        found: Any = json.loads(ours.recv_bytes(LARGEST))
    except EOFError, OSError:
        raise CannotRead("stopped, too slow or too large") from None
    finally:
        limit.cancel()
        child.kill()
        child.join()
        ours.close()
    if found is None:
        raise CannotRead("broken, locked or too long")
    return [Page(page["text"], base64.b64decode(page["picture"])) for page in found]


def _answer(pipe: Connection, content: bytes) -> None:
    # Not every system allows these limits.
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_CPU, (SECONDS, SECONDS))
    try:
        pages = _pdf(content) if media_type(content) == "application/pdf" else _images(content)
        found = [{"text": p.text, "picture": base64.b64encode(p.picture).decode()} for p in pages]
        pipe.send_bytes(json.dumps(found).encode())
    except Exception:
        pipe.send_bytes(b"null")


def _pdf(content: bytes) -> list[Page]:
    import pypdfium2

    document = pypdfium2.PdfDocument(content)
    if not 0 < len(document) <= MOST_PAGES:
        raise CannotRead
    pages = []
    for page in document:
        text = page.get_textpage().get_text_bounded().replace("\r\n", "\n").replace("\x00", "")
        if len(text) > LONGEST_PAGE:
            raise CannotRead
        scale = min(1.8, WIDEST / max(page.get_width(), page.get_height(), 1))
        pages.append(Page(text.strip(), _jpeg(page.render(scale=scale).to_pil())))
    return pages


def _images(content: bytes) -> list[Page]:
    from PIL import Image, ImageOps, ImageSequence

    warnings.simplefilter("error", Image.DecompressionBombWarning)
    with Image.open(io.BytesIO(content), formats=["JPEG", "PNG", "TIFF"]) as image:
        if getattr(image, "n_frames", 1) > MOST_PAGES:
            raise CannotRead
        return [
            Page("", _jpeg(ImageOps.exif_transpose(frame.copy())))
            for frame in ImageSequence.Iterator(image)
        ]


def _jpeg(image: Any) -> bytes:
    """A fresh picture, so nothing hidden in the original comes along."""
    image = image.convert("RGB")
    image.thumbnail((WIDEST, WIDEST * 2))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=80)
    return out.getvalue()
