"""Notes from the EHR that are web pages, CDA documents or plain text. Only their words are kept:
nothing in them runs, and nothing they point to is opened."""

import re
from collections.abc import Callable, Iterator
from functools import cache
from html.parser import HTMLParser
from pathlib import Path
from textwrap import wrap
from typing import Any
from xml.parsers import expat

from PIL import Image, ImageDraw, ImageFont

from prior_auth.documents.pages import MOST_PAGES, CannotRead, Page

LARGEST_NOTE = 5_000_000
CHARACTERS, LINES = 95, 58
FONT = Path(__file__).parents[1] / "packages/fonts/IBMPlexSans-Regular.ttf"

NEW_LINE = {
    "address", "article", "blockquote", "br", "caption", "dd", "div", "dl", "dt", "footer", "h1", "h2",
    "h3", "h4", "h5", "h6", "header", "hr", "item", "li", "ol", "p", "paragraph", "pre", "section",
    "table", "title", "tr", "ul",
}  # fmt: skip
NOT_SHOWN = {"script", "style", "template", "noscript", "iframe", "object", "svg", "head"}
NEVER_CLOSED = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr",
}  # fmt: skip
HIDDEN = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)


def read_note(content: bytes, kind: str) -> Iterator[Page]:
    if len(content) > LARGEST_NOTE:
        raise CannotRead
    make: dict[str, Callable[[bytes], str]] = {
        "text/plain": decoded, "text/html": words_of_html, "application/xml": words_of_xml,
    }  # fmt: skip
    for text in split(make[kind](content)):
        yield Page(text, drawn(text), "note")


def decoded(content: bytes) -> str:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16", "replace")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252", "replace")


class _Html(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        unseen = tag in NOT_SHOWN or "hidden" in values or HIDDEN.search(values.get("style") or "")
        if tag not in NEVER_CLOSED and (self.hidden or unseen):
            self.hidden.append(tag)
        elif tag in NEW_LINE:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append("   ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.hidden:
            while self.hidden.pop() != tag:
                pass
        elif not self.hidden and tag in NEW_LINE:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def words_of_html(content: bytes) -> str:
    parser = _Html()
    parser.feed(decoded(content))
    parser.close()
    return "".join(parser.parts)


class _Cda:
    """The readable part of a CDA document, with the patient it names at the top."""

    def __init__(self) -> None:
        self.path: list[str] = []
        self.parts: list[str] = []
        self.names: list[str] = []
        self.born = ""

    def start(self, tag: str, attrs: dict[str, str]) -> None:
        tag = tag.rpartition(":")[2]
        self.path.append(tag)
        if tag == "nonXMLBody":
            raise CannotRead
        if tag == "birthTime" and "recordTarget" in self.path:
            self.born = attrs.get("value", "")[:8]
        elif tag in NEW_LINE:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append("   ")

    def end(self, tag: str) -> None:
        if self.path.pop() in NEW_LINE | {"text"}:
            self.parts.append("\n")

    def words(self, data: str) -> None:
        if "section" in self.path and ("text" in self.path or self.path[-1] == "title"):
            self.parts.append(re.sub(r"\s+", " ", data))
        elif "recordTarget" in self.path and self.path[-1] in ("given", "family"):
            self.names.append(data.strip())

    def text(self) -> str:
        head = []
        if any(self.names):
            head.append("Patient: " + " ".join(filter(None, self.names)))
        if re.fullmatch(r"\d{8}", self.born):
            head.append(f"Born: {self.born[4:6]}/{self.born[6:]}/{self.born[:4]}")
        return "\n".join([*head, "", "".join(self.parts)])


def words_of_xml(content: bytes) -> str:
    found = _Cda()
    parser = expat.ParserCreate()
    parser.buffer_text = True
    parser.StartElementHandler = found.start
    parser.EndElementHandler = found.end
    parser.CharacterDataHandler = found.words
    # Without a DOCTYPE there are no entities, so none can grow without end or point to a file.
    parser.StartDoctypeDeclHandler = _refuse
    parser.Parse(content, True)
    return found.text()


def _refuse(*_: Any) -> None:
    raise CannotRead


def split(text: str) -> list[str]:
    text = re.sub(r"[^\S\n]", " ", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = "".join(c for c in text if c == "\n" or c.isprintable())
    lines: list[str] = []
    for line in re.sub(r"\n\s*\n\s*", "\n\n", text.strip()).split("\n"):
        lines += wrap(line.rstrip(), CHARACTERS) or [""]
        if len(lines) > LINES * MOST_PAGES:
            raise CannotRead
    pages = ["\n".join(lines[n : n + LINES]).strip() for n in range(0, len(lines), LINES)]
    return [page for page in pages if page] or [""]


@cache
def _font() -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, 22, layout_engine=ImageFont.Layout.BASIC)


def drawn(text: str) -> bytes:
    from prior_auth.documents.pictures import jpeg

    sheet = Image.new("RGB", (1275, 1900), "white")
    ImageDraw.Draw(sheet).multiline_text((90, 80), text, fill="black", font=_font(), spacing=6)
    return jpeg(sheet)
