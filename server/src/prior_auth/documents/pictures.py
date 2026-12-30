"""PDFs and pictures. A page without its own text is read from its picture."""

import io
import warnings
from collections.abc import Iterator

import pypdfium2
import pypdfium2.raw as pdfium
from PIL import Image, ImageOps, ImageSequence

from prior_auth.documents.pages import LONGEST_PAGE, MOST_PAGES, CannotRead, Page
from prior_auth.documents.scans import LONGEST_SIDE, read_picture
from prior_auth.documents.unseen import Look, agree, look_at, without

WIDEST = 1700
# Fax machines and scanners often stamp a line of real text on top of a page that is one big picture.
ONLY_A_STAMP = 200


def read_pdf(content: bytes) -> Iterator[Page]:
    document = pypdfium2.PdfDocument(content)
    if not 0 < len(document) <= MOST_PAGES:
        raise CannotRead
    for page in document:
        longest = max(page.get_width(), page.get_height(), 1)
        text = page.get_textpage().get_text_bounded().replace("\r\n", "\n").replace("\x00", "")
        if len(text) > LONGEST_PAGE:
            raise CannotRead
        look, own = Look(), None
        if text.strip() and not (len(text) < ONLY_A_STAMP and _is_a_scan(page)):
            picture = page.render(scale=min(1.8, WIDEST / longest)).to_pil()
            look = look_at(page, picture)
            if not look.hides_text:
                own = Page(text.strip(), jpeg(picture), "pypdfium2")
        if own and not look.doubtful:
            yield own
            continue
        picture = page.render(scale=LONGEST_SIDE / longest).to_pil()
        read = _from_picture(picture, without(page, picture, look.faint))
        yield own if own and agree(look.doubtful, read.text) else read


def _is_a_scan(page: pypdfium2.PdfPage) -> bool:
    whole = page.get_width() * page.get_height()
    for found in page.get_objects(filter=[pdfium.FPDF_PAGEOBJ_IMAGE], max_depth=3):
        left, bottom, right, top = found.get_bounds()
        if (right - left) * (top - bottom) > whole / 2:
            return True
    return False


def read_images(content: bytes) -> Iterator[Page]:
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    with Image.open(io.BytesIO(content), formats=["JPEG", "PNG", "TIFF"]) as image:
        if getattr(image, "n_frames", 1) > MOST_PAGES:
            raise CannotRead
        for frame in ImageSequence.Iterator(image):
            yield _from_picture(ImageOps.exif_transpose(frame.copy()))


def _from_picture(image: Image.Image, words_from: Image.Image | None = None) -> Page:
    return Page(read_picture(words_from or image)[:LONGEST_PAGE], jpeg(image), "rapidocr")


def jpeg(image: Image.Image) -> bytes:
    """A fresh picture, so nothing hidden in the original comes along."""
    image = image.convert("RGB")
    image.thumbnail((WIDEST, WIDEST * 2))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=80)
    return out.getvalue()
