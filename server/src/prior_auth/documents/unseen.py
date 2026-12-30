"""Text in a PDF that a person looking at the page would not see. A page can carry one thing for the
eye and another for the computer, so what is drawn decides."""

import ctypes
from dataclasses import dataclass, field
from typing import Any

import pypdfium2
import pypdfium2.raw as pdfium
from PIL import Image

FAINT = 48  # Of 255. Lighter than any print meant to be read.
TINY = 3.0  # Points. The small print of a form is about 5.
SAME_PLACE = 0.25
NOT_DRAWN = (pdfium.FPDF_TEXTRENDERMODE_INVISIBLE, pdfium.FPDF_TEXTRENDERMODE_CLIP)
PAINTS = (pdfium.FPDF_PAGEOBJ_IMAGE, pdfium.FPDF_PAGEOBJ_SHADING)
NOT_PAINTED = (pdfium.FPDF_ANNOT_LINK, pdfium.FPDF_ANNOT_POPUP)

type Box = tuple[float, float, float, float]


@dataclass(slots=True)
class Look:
    """`hidden` letters are not on the drawn page. The `doubtful` words have something painted over
    them that is not blank, so only reading the drawn page can tell."""

    hidden: list[str] = field(default_factory=list)
    doubtful: list[str] = field(default_factory=list)
    faint: list[Box] = field(default_factory=list)

    @property
    def hides_text(self) -> bool:
        """A stray letter or two happens in honest files. One hidden digit can change a number."""
        return len(self.hidden) > 2 or any(letter.isdigit() for letter in self.hidden)


def look_at(page: pypdfium2.PdfPage, picture: Image.Image) -> Look:
    found, words = Look(), page.get_textpage()
    grey = picture.convert("L")
    order, covers = _painted(page)
    edge = page.get_bbox()
    taken: dict[tuple[int, int], tuple[float, float, str]] = {}
    word, doubtful = "", False
    for n in range(words.count_chars()):
        letter = chr(pdfium.FPDFText_GetUnicode(words, n))
        if letter.isspace() and word:
            found.doubtful += [word] if doubtful else []
            word, doubtful = "", False
        if not letter.isalnum():
            continue
        box = words.get_charbox(n)
        # Text beside the page is not in the words we take from it.
        if box[2] <= edge[0] or box[0] >= edge[2] or box[3] <= edge[1] or box[1] >= edge[3]:
            continue
        word += letter
        _, low, _, high = words.get_charbox(n, loose=True)
        drawn = pdfium.FPDFText_GetTextObject(words, n)
        unseen = drawn and pdfium.FPDFTextObj_GetTextRenderMode(drawn) in NOT_DRAWN
        shows = _shows(page, grey, box)
        if not shows:
            found.faint.append(box)
        if unseen or high - low < TINY or not shows:
            found.hidden.append(letter)
        place = order.get(_address(drawn), 0)
        if _covered(box, place, covers) or _shares_its_place(box, letter, taken):
            doubtful = True
    found.doubtful += [word] if doubtful else []
    return found


def _shows(page: pypdfium2.PdfPage, grey: Image.Image, box: Box) -> bool:
    """Whether anything stands out from its background where the letter should be."""
    area = _area(page, grey, box)
    if area is None:
        return False
    levels = grey.crop(area).histogram()
    used = [level for level, count in enumerate(levels) if count]
    return used[-1] - used[0] >= FAINT


def without(page: pypdfium2.PdfPage, picture: Image.Image, faint: list[Box]) -> Image.Image:
    """The picture with faint letters filled in, because the reading sees better than a person."""
    clean = picture.convert("RGB")
    for box in faint:
        if area := _area(page, clean, box):
            clean.paste(clean.getpixel(area[:2]), area)  # type: ignore[arg-type]
    return clean


def _area(
    page: pypdfium2.PdfPage, picture: Image.Image, box: Box
) -> tuple[int, int, int, int] | None:
    corners = [_on_picture(page, picture, *box[:2]), _on_picture(page, picture, *box[2:])]
    (left, right), (top, bottom) = (sorted(ends) for ends in zip(*corners, strict=True))
    left, top = max(left, 0), max(top, 0)
    right, bottom = min(right + 1, picture.width), min(bottom + 1, picture.height)
    return (left, top, right, bottom) if left < right and top < bottom else None


def _on_picture(
    page: pypdfium2.PdfPage, picture: Image.Image, x: float, y: float
) -> tuple[int, int]:
    across, down = ctypes.c_int(), ctypes.c_int()
    pdfium.FPDF_PageToDevice(page, 0, 0, picture.width, picture.height, 0, x, y, across, down)
    return across.value, down.value


def _address(drawn: Any) -> int | None:
    return ctypes.cast(drawn, ctypes.c_void_p).value


def _painted(page: pypdfium2.PdfPage) -> tuple[dict[int | None, int], list[tuple[int, Box]]]:
    """The order in which everything is painted, and the places where something could cover text."""
    order: dict[int | None, int] = {}
    covers: list[tuple[int, Box]] = []
    outer: Box = (0, 0, 0, 0)
    for n, one in enumerate(page.get_objects()):
        order[_address(one.raw)] = n
        # What is inside a group has its own coordinates, so the whole group counts.
        if one.level == 0:
            outer = one.get_bounds()
        if one.type in PAINTS or (one.type == pdfium.FPDF_PAGEOBJ_PATH and _is_filled(one)):
            covers.append((n, outer))
    for n in range(pdfium.FPDFPage_GetAnnotCount(page)):
        note = pdfium.FPDFPage_GetAnnot(page, n)
        area = pdfium.FS_RECTF()
        if pdfium.FPDFAnnot_GetSubtype(note) not in NOT_PAINTED and pdfium.FPDFAnnot_GetRect(
            note, area
        ):
            covers.append((len(order), (area.left, area.bottom, area.right, area.top)))
        pdfium.FPDFPage_CloseAnnot(note)
    return order, covers


def _is_filled(path: pypdfium2.PdfObject) -> bool:
    fill, line = ctypes.c_int(), ctypes.c_int()
    pdfium.FPDFPath_GetDrawMode(path, fill, line)
    return fill.value != 0


def _covered(box: Box, place: int, covers: list[tuple[int, Box]]) -> bool:
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return any(n > place and a[0] <= x <= a[2] and a[1] <= y <= a[3] for n, a in covers)


def _shares_its_place(
    box: Box, letter: str, taken: dict[tuple[int, int], tuple[float, float, str]]
) -> bool:
    """Two different letters on one spot, as when a sentence is painted over and written again."""
    x, y, near = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, SAME_PLACE * (box[3] - box[1])
    shared = False
    for column in (int(x) - 1, int(x), int(x) + 1):
        for row in (int(y) - 1, int(y), int(y) + 1):
            other = taken.get((column, row))
            if other and other[2] != letter and max(abs(other[0] - x), abs(other[1] - y)) < near:
                shared = True
    taken[int(x), int(y)] = x, y, letter
    return shared


def agree(doubtful: list[str], read: str) -> bool:
    """Whether the doubtful words are really on the drawn page. Reading a picture misses a word here
    and there, but rarely two in a row, and a number has to be the same."""
    seen, missed = _plain(read), False
    for word in doubtful:
        here = _plain(word) in seen
        if not here and (missed or any(letter.isdigit() for letter in word)):
            return False
        missed = not here
    return True


def _plain(text: str) -> str:
    return "".join(letter for letter in text.lower() if letter.isalnum())
