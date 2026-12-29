"""Draws the package as a PDF, and turns its pages into pictures for the screen."""

import io
import threading
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Flowable,
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from prior_auth.packages.contents import Contents

FONTS = Path(__file__).parent / "fonts"
INK, SOFT, LINE = HexColor("#1b252d"), HexColor("#53616b"), HexColor("#d5dadd")
MARGIN = 0.8 * inch
WIDTH = letter[0] - 2 * MARGIN

BODY = ParagraphStyle("body", fontName="Plex", fontSize=10, leading=15, textColor=INK)
BOLD = ParagraphStyle("bold", BODY, fontName="PlexBold")
SMALL = ParagraphStyle("small", BODY, fontSize=8.5, leading=12, textColor=SOFT)
HEAD = ParagraphStyle("head", BOLD, fontSize=8.5, leading=12, textColor=SOFT)
TITLE = ParagraphStyle("title", BOLD, fontSize=16, leading=22, spaceAfter=8)

# PDFium is not safe to use from two threads at once.
_one_at_a_time = threading.Lock()


@cache
def _load_fonts() -> None:
    pdfmetrics.registerFont(TTFont("Plex", FONTS / "IBMPlexSans-Regular.ttf"))
    pdfmetrics.registerFont(TTFont("PlexBold", FONTS / "IBMPlexSans-SemiBold.ttf"))


def day(value: date | None) -> str:
    return f"{value:%b} {value.day}, {value.year}" if value else "Not given"


def text(words: str, style: ParagraphStyle = BODY) -> Paragraph:
    return Paragraph(escape(words).replace("\n", "<br/>"), style)


class Mark(Flowable):  # type: ignore[misc]
    """Notes the page a document lands on, so the index can point to it."""

    def __init__(self, places: dict[Any, int], key: Any) -> None:
        super().__init__()
        self.places, self.key = places, key

    def draw(self) -> None:
        self.places[self.key] = self.canv.getPageNumber()


class Numbered(Canvas):  # type: ignore[misc]
    """Every page names the patient and says how many pages there are."""

    footer = ""

    def __init__(self, *args: Any, **more: Any) -> None:
        super().__init__(*args, **more)
        self._ready: list[dict[str, Any]] = []

    def showPage(self) -> None:
        self._ready.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        for page in self._ready:
            self.__dict__.update(page)
            self.setFont("Plex", 8.5)
            self.setFillColor(SOFT)
            self.drawString(MARGIN, 0.45 * inch, self.footer)
            of = f"Page {self._pageNumber} of {len(self._ready)}"
            self.drawRightString(letter[0] - MARGIN, 0.45 * inch, of)
            super().showPage()
        super().save()


def build(
    found: Contents, pages: list[dict[str, Any]], pictures: dict[Any, bytes], *, made_up: bool
) -> tuple[bytes, int]:
    """Drawn twice: the first time finds out where each page lands, the second writes it in the index."""
    _load_fonts()
    places: dict[Any, int] = {}
    _draw(found, pages, pictures, made_up, places)
    return _draw(found, pages, pictures, made_up, places)


def _draw(
    found: Contents, pages: list[dict[str, Any]], pictures: dict[Any, bytes], made_up: bool,
    places: dict[Any, int],
) -> tuple[bytes, int]:  # fmt: skip
    r = found.request
    about = f"{r['name']}, born {day(r['born'])}, MRN {r['mrn']}"

    class Page(Numbered):
        footer = f"{about}.  Made up, not a real patient record." if made_up else about

    story = [*_request(r), PageBreak(), *_index(found, dict(places))]
    for page in pages:
        key = (str(page["document"]), page["number"])
        story += [PageBreak(), Mark(places, key), *_record(page, pictures.get(key))]
    out = io.BytesIO()
    document = SimpleDocTemplate(
        out, pagesize=letter, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN,
        bottomMargin=MARGIN, title="Prior authorization request", author=r["clinic"],
    )  # fmt: skip
    document.build(story, canvasmaker=Page)
    return out.getvalue(), document.page


def _table(rows: list[list[Any]], widths: list[float], *, headed: bool) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=int(headed))
    table.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, -1), 0.6, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    return table


def _request(r: dict[str, Any]) -> list[Any]:
    facts = [
        ("Patient", r["name"]),
        ("Date of birth", day(r["born"])),
        ("Record number (MRN)", r["mrn"]),
        ("Clinic", r["clinic"]),
        ("Payer", f"{r['payer']}, region {r['region']}"),
        ("Treatment", f"{r['treatment']}, {'repeat' if r['round'] == 'repeat' else 'first'}"),
        ("Planned date", day(r["planned_on"])),
        ("Request type", "Resubmission" if r["is_retry"] else "Initial"),
        ("Policy", f"{r['policy']}, clinic checklist version {r['checklist']}"),
    ]
    if r["earlier_number"]:
        facts.insert(8, ("Earlier tracking number", r["earlier_number"]))
    rows = [[text(name), text(value, BOLD)] for name, value in facts]
    return [
        text("Prior authorization request", TITLE),
        _table(rows, [WIDTH * 0.32, WIDTH * 0.68], headed=False),
        Spacer(1, 14),
        text("Copy these details into the payer's own form or portal. This page does not replace that form.", SMALL),
    ]  # fmt: skip


def _index(found: Contents, places: dict[Any, int]) -> list[Any]:
    rows = [[text(name, HEAD) for name in ("The payer asks for", "The record says", "Page")]]
    for item in found.answers:
        if item["status"] == "not_needed":
            rows.append([text(item["wording"]), text(f"Not needed: {item['reason']}"), text("")])
            continue
        numbers = {places.get((p["document"], p["page"])) for p in item["proofs"]}
        says = "\n".join(dict.fromkeys(p["value"] or "" for p in item["proofs"]))
        where = ", ".join(str(n) for n in sorted(n for n in numbers if n))
        rows.append([text(item["wording"]), text(says, BOLD), text(where)])
    return [
        text("Proof index", TITLE),
        _table(rows, [WIDTH * 0.5, WIDTH * 0.4, WIDTH * 0.1], headed=True),
    ]


def _record(page: dict[str, Any], picture: bytes | None) -> list[Any]:
    if picture:
        # The scanned page itself, so stamps and signatures stay visible.
        image = ImageReader(io.BytesIO(picture))
        wide, high = image.getSize()
        room = letter[1] - 2 * MARGIN - 60
        scale = min(WIDTH / wide, room / high)
        shown: list[Any] = [Image(io.BytesIO(picture), wide * scale, high * scale)]
    else:
        signed = f"Signed by {page['author']}" if page["signed"] == "yes" else "Not signed"
        shown = [text(page["body"]), Spacer(1, 18), text(signed, SMALL)]
    title = f"{page['title']}, {day(page['written_on'])}" if page["written_on"] else page["title"]
    return [text(title, TITLE), *shown]


def picture_of(pdf: bytes, number: int) -> bytes | None:
    import pypdfium2

    with _one_at_a_time:
        document = pypdfium2.PdfDocument(pdf)
        try:
            if not 1 <= number <= len(document):
                return None
            image = document[number - 1].render(scale=1.8).to_pil()
        finally:
            document.close()
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()
