"""Notes from the EHR that are web pages, CDA documents or plain text. Only their words are kept:
nothing in them runs, and nothing they point to is opened."""

import re
from collections.abc import Callable, Iterator
from functools import cache
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.parsers import expat

from PIL import Image, ImageDraw, ImageFont

from prior_auth.documents.pages import LONGEST_NAME, MOST_PAGES, CannotRead, Page

LARGEST_NOTE = 5_000_000
XML = "application/xml"
SHEET, MARGIN, LINES = (1275, 1900), 90, 58
FONT = Path(__file__).parents[1] / "packages/fonts/IBMPlexSans-Regular.ttf"

NEW_LINE = {
    "address", "article", "blockquote", "br", "caption", "dd", "div", "dl", "dt", "footer", "h1", "h2",
    "h3", "h4", "h5", "h6", "header", "hr", "item", "li", "ol", "p", "paragraph", "pre", "section",
    "table", "title", "tr", "ul",
}  # fmt: skip
NOT_SHOWN = {"script", "style", "template", "noscript", "iframe", "object", "svg", "head"}
# Whoever wrote the note took these words back.
STRUCK = {"s", "strike", "del"}
NEVER_CLOSED = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr",
}  # fmt: skip
HIDDEN = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|text-decoration[\w-]*\s*:[^;]*line-through", re.I
)
STRUCK_STYLE = re.compile(r"strike|line-?through", re.I)


def read_note(content: bytes, kind: str) -> Iterator[Page]:
    if len(content) > LARGEST_NOTE:
        raise CannotRead
    make: dict[str, Callable[[bytes], str]] = {
        "text/plain": decoded, "text/html": words_of_html, XML: words_of_xml,
    }  # fmt: skip
    names = named_in(content, kind)
    for text in split(make[kind](content)):
        yield Page(text, drawn(text), "note", names)


def named_in(content: bytes, kind: str) -> list[str]:
    """Who the file says it is about, outside the text a reader sees: the title of a web page, and
    each patient in the header of a CDA document."""
    if kind == "text/html":
        title = _line("".join(_read_html(content).title))
        return [title] if title else []
    if kind != XML:
        return []
    return ["  ".join(map(_line, lines))[:LONGEST_NAME] for lines in _read_xml(content).people()]


def _line(text: str) -> str:
    return "".join(c for c in " ".join(text.split()) if c.isprintable())[:LONGEST_NAME]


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
        self.title: list[str] = []
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        self.in_title = tag == "title" and "svg" not in self.hidden
        unseen = (
            tag in NOT_SHOWN | STRUCK
            or "hidden" in values
            or HIDDEN.search(values.get("style") or "")
        )
        if tag not in NEVER_CLOSED and (self.hidden or unseen):
            self.hidden.append(tag)
        elif tag in NEW_LINE:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append("   ")

    def handle_endtag(self, tag: str) -> None:
        self.in_title = False
        if tag in self.hidden:
            while self.hidden.pop() != tag:
                pass
        elif not self.hidden and tag in NEW_LINE:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title.append(data)
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def _read_html(content: bytes) -> _Html:
    parser = _Html()
    parser.feed(decoded(content))
    parser.close()
    return parser


def words_of_html(content: bytes) -> str:
    return "".join(_read_html(content).parts)


class _Cda:
    """The readable part of a CDA document, with the patient it names at the top."""

    def __init__(self) -> None:
        self.path: list[str] = []
        self.parts: list[str] = []
        self.names: list[list[str]] = []
        self.born: list[str] = []
        self.struck = 0

    def start(self, tag: str, attrs: dict[str, str]) -> None:
        tag = tag.rpartition(":")[2]
        self.path.append(tag)
        if tag == "nonXMLBody":
            raise CannotRead
        if (
            self.struck
            or attrs.get("revised") == "delete"
            or STRUCK_STYLE.search(attrs.get("styleCode", ""))
        ):
            self.struck += 1
        if tag == "recordTarget":
            self.names.append([])
            self.born.append("")
        elif tag == "birthTime" and "recordTarget" in self.path:
            self.born[-1] = attrs.get("value", "")[:8]
        elif tag in NEW_LINE:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append("   ")

    def end(self, tag: str) -> None:
        self.struck = max(self.struck - 1, 0)
        if self.path.pop() in NEW_LINE | {"text"}:
            self.parts.append("\n")

    def words(self, data: str) -> None:
        if self.struck:
            return
        if "section" in self.path and ("text" in self.path or self.path[-1] == "title"):
            self.parts.append(re.sub(r"\s+", " ", data))
        elif self.path[-1] in ("given", "family") and self._about_the_patient():
            self.names[-1].append(data.strip())

    def _about_the_patient(self) -> bool:
        return "recordTarget" in self.path and "guardian" not in self.path

    def people(self) -> list[list[str]]:
        found = []
        for names, born in zip(self.names, self.born, strict=True):
            lines = ["Patient: " + " ".join(filter(None, names))] if any(names) else []
            if re.fullmatch(r"\d{8}", born):
                lines.append(f"Born: {born[4:6]}/{born[6:]}/{born[:4]}")
            if lines:
                found.append(lines)
        return found

    def text(self) -> str:
        head = [line for lines in self.people() for line in lines]
        return "\n".join([*head, "", "".join(self.parts)])


def words_of_xml(content: bytes) -> str:
    return _read_xml(content).text()


def _read_xml(content: bytes) -> _Cda:
    found = _Cda()
    parser = expat.ParserCreate()
    parser.buffer_text = True
    parser.StartElementHandler = found.start
    parser.EndElementHandler = found.end
    parser.CharacterDataHandler = found.words
    # Without a DOCTYPE there are no entities, so none can grow without end or point to a file.
    parser.StartDoctypeDeclHandler = _refuse
    parser.Parse(content, True)
    return found


def _refuse(*_: Any) -> None:
    raise CannotRead


def split(text: str) -> list[str]:
    text = re.sub(r"[^\S\n]", " ", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = "".join(c for c in text if c == "\n" or c.isprintable())
    lines: list[str] = []
    for line in re.sub(r"\n\s*\n\s*", "\n\n", text.strip()).split("\n"):
        for row in _rows(line.rstrip()):
            lines.append(row)
            if len(lines) > LINES * MOST_PAGES:
                raise CannotRead
    pages = ["\n".join(lines[n : n + LINES]).strip() for n in range(0, len(lines), LINES)]
    return [page for page in pages if page] or [""]


def _rows(line: str) -> Iterator[str]:
    """Breaks a line where the drawn page ends, so the picture holds every word."""
    room = SHEET[0] - 2 * MARGIN
    row, used = "", 0.0
    for piece in re.findall(r" +|[^ ]+", line):
        size = sum(map(_width, piece))
        if used + size > room:
            if row.strip():
                yield row.rstrip()
                row, used = "", 0.0
            if piece[0] == " ":
                continue
        if size <= room:
            row, used = row + piece, used + size
            continue
        for letter in piece:
            if used + _width(letter) > room:
                yield row
                row, used = "", 0.0
            row, used = row + letter, used + _width(letter)
    yield row.rstrip()


@cache
def _width(letter: str) -> float:
    return _font().getlength(letter)


@cache
def _font() -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, 22, layout_engine=ImageFont.Layout.BASIC)


def drawn(text: str) -> bytes:
    from prior_auth.documents.pictures import jpeg

    sheet = Image.new("RGB", SHEET, "white")
    ImageDraw.Draw(sheet).multiline_text((MARGIN, 80), text, fill="black", font=_font(), spacing=6)
    return jpeg(sheet)
