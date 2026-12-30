"""One-page files, for the demo's samples."""

import io
from textwrap import wrap

import pypdfium2
from PIL import Image


def one_page(lines: list[str]) -> bytes:
    lines = [part for line in lines for part in (wrap(line, 85) or [""])]

    def plain(text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    words = " T* ".join(f"({plain(line)}) Tj" for line in lines)
    stream = f"BT /F1 12 Tf 72 720 Td 18 TL {words} ET".encode("latin-1", "replace")
    parts = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, places = b"%PDF-1.4\n", []
    for number, part in enumerate(parts, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, part)
    table = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(parts) + 1)
    out += b"".join(b"%010d 00000 n \n" % place for place in places)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(parts) + 1,
        table,
    )


def scanned(lines: list[str]) -> bytes:
    """The same page as a slightly crooked scan. It is only a picture, with no text inside."""
    page = pypdfium2.PdfDocument(one_page(lines))[0]
    picture = page.render(scale=2).to_pil().convert("L")
    out = io.BytesIO()
    picture.rotate(0.7, Image.Resampling.BICUBIC, fillcolor=255).save(out, "PNG", optimize=True)
    return out.getvalue()
