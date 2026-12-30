"""What the locked-away parser makes of each kind of file, over its socket."""

import io
import random
import re
import struct
import zlib
from collections.abc import Callable

import pypdfium2
import pytest
from PIL import Image, ImageFilter

from prior_auth.demo.pdf import one_page, scanned
from prior_auth.documents.notes import named_in
from prior_auth.documents.pages import SECONDS, CannotRead, Page
from prior_auth.documents.reader import LEASE_MINUTES
from prior_auth.documents.scans import in_reading_order

type Parse = Callable[[bytes, str], list[Page]]

NOTE = [
    "Patient: Mary Sample    Born: 08/22/1951", "",
    "Headache on 18 days a month, migraine on 12 days a month.",
    "HIT-6 score today is 64. Topiramate 100 mg a day for 12 weeks.", "", "Signed by R. Imaginary, MD",
]  # fmt: skip
FACTS = [
    "Mary Sample",
    "08/22/1951",
    "18 days a month",
    "12 days a month",
    "64",
    "100 mg",
    "12 weeks",
]


def as_pdf(*pictures: Image.Image) -> bytes:
    out = io.BytesIO()
    pictures[0].save(out, "PDF", save_all=True, append_images=pictures[1:], resolution=150)
    return out.getvalue()


def poor_fax() -> Image.Image:
    page = pypdfium2.PdfDocument(one_page(NOTE))[0].render(scale=100 / 72).to_pil().convert("L")
    page = page.rotate(-1.2, Image.Resampling.BICUBIC, fillcolor=255)
    page = page.filter(ImageFilter.GaussianBlur(0.5)).point(lambda v: 255 if v > 150 else 0)
    dice = random.Random(1)
    for _ in range(page.width * page.height // 400):
        place = dice.randrange(page.width), dice.randrange(page.height)
        page.putpixel(place, dice.choice((0, 255)))
    return page.convert("1")


def test_a_pdf_with_text_keeps_its_own_words(parse: Parse) -> None:
    (page,) = parse(one_page(NOTE), "application/pdf")
    assert page.read_by == "pypdfium2"
    assert not page.maybe_handwritten
    assert all(fact in page.text for fact in FACTS)


def test_a_clean_scan(parse: Parse) -> None:
    (page,) = parse(scanned(NOTE), "image/png")
    assert page.read_by == "rapidocr"
    assert page.maybe_handwritten
    assert all(fact in page.text for fact in FACTS), page.text
    assert Image.open(io.BytesIO(page.picture)).format == "JPEG"


def test_a_poor_fax_of_two_pages(parse: Parse) -> None:
    pages = parse(as_pdf(poor_fax(), poor_fax()), "application/pdf")
    assert len(pages) == 2
    lost = [fact for fact in FACTS if fact not in pages[1].text]
    assert len(lost) <= 1, pages[1].text


def test_a_fax_stamp_does_not_hide_the_page_below(parse: Parse) -> None:
    scan = pypdfium2.PdfDocument(as_pdf(Image.open(io.BytesIO(scanned(NOTE)))))
    stamp = pypdfium2.PdfDocument(one_page(["Received by fax, page 1 of 1"]))
    both = pypdfium2.PdfDocument.new()
    sheet = both.new_page(612, 792)
    for source in (scan, stamp):
        sheet.insert_obj(source.page_as_xobject(0, both).as_pageobject())
    sheet.gen_content()
    out = io.BytesIO()
    both.save(out)
    (page,) = parse(out.getvalue(), "application/pdf")
    assert page.read_by == "rapidocr"
    assert "Mary Sample" in page.text


SEEN = "Grocery list: milk, eggs and bread for the week."
UNSEEN = "Patient: Mary Sample Born: 08/22/1951 Migraine on 25 days a month."


def painted(content: str) -> bytes:
    """One page with exactly these drawing steps."""
    pdf = one_page(["x"])
    start = pdf.index(b"<< /Length")
    end = pdf.index(b"endstream", start) + len(b"endstream")
    body = content.encode("latin-1")
    stream = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body)
    return pdf[:start] + stream + pdf[end:]


def line(text: str, *, y: int = 700, size: float = 12, how: str = "") -> str:
    return f"BT {how} /F1 {size} Tf 60 {y} Td ({text}) Tj ET "


def pasted(*files: bytes) -> bytes:
    """The first page of each file, one on top of the other."""
    both = pypdfium2.PdfDocument.new()
    sheet = both.new_page(612, 792)
    for one in files:
        source = pypdfium2.PdfDocument(one)
        sheet.insert_obj(source.page_as_xobject(0, both).as_pageobject())
    sheet.gen_content()
    out = io.BytesIO()
    both.save(out)
    return out.getvalue()


def scan_of(text: str) -> bytes:
    page = pypdfium2.PdfDocument(painted(line(text)))[0]
    return as_pdf(page.render(scale=150 / 72).to_pil())


WHITE_BOX = "1 g 40 380 530 60 re f 0 g "


@pytest.mark.parametrize(
    "content",
    [
        painted(line(SEEN) + line(UNSEEN, y=400, how="3 Tr")),
        painted(line(SEEN) + line(UNSEEN, y=400, how="1 g")),
        painted(line(SEEN) + line(UNSEEN, y=400, how="0.95 g")),
        painted(line(SEEN) + line(UNSEEN, y=400, size=1)),
        painted(line(SEEN) + line(UNSEEN, y=400) + WHITE_BOX),
        painted(line(SEEN) + line(UNSEEN, y=400) + WHITE_BOX + line("Call the shop about delivery times", y=400)),
        painted(line(SEEN) + line(UNSEEN, y=900)),
        painted(line(SEEN * 4, size=2.9) + line(SEEN) + line("9", y=400, how="3 Tr")),
        pasted(painted("".join(line(UNSEEN, y=y) for y in (700, 500, 400, 300))), scan_of(SEEN)),
    ],
    ids=["invisible", "white", "faint", "tiny", "covered", "written over", "off the page",
         "one digit", "under a picture"],
)  # fmt: skip
def test_text_nobody_sees_does_not_count(parse: Parse, content: bytes) -> None:
    (page,) = parse(content, "application/pdf")
    assert "Mary" not in page.text
    assert "25" not in page.text
    assert not re.search(r"\b9\b", page.text)
    assert "Grocery" in page.text


def test_a_scan_with_its_own_hidden_words_is_read_again(parse: Parse) -> None:
    wrong = "Patient: Mary Sample Born: 08/22/1951 Migraine on 75 days a month."
    layer = painted("".join(line(wrong, y=y, how="3 Tr") for y in (700, 500, 480, 460, 440)))
    (page,) = parse(pasted(scan_of(UNSEEN), layer), "application/pdf")
    assert page.maybe_handwritten
    assert "Mary Sample" in page.text
    assert "25 days" in page.text
    assert "75 days" not in page.text


@pytest.mark.parametrize(
    "content",
    [
        painted("0.1 0.2 0.5 rg 40 690 530 30 re f " + line(UNSEEN, how="1 g")),
        painted(line(UNSEEN) + "40 690 530 30 re S "),
        painted(line(UNSEEN, size=6)),
        pasted(as_pdf(Image.new("RGB", (850, 1100), "#eeeeff")), painted(line(UNSEEN * 4, size=5))),
    ],
    ids=["white on blue", "in a frame", "small print", "on a colored picture"],
)
def test_ordinary_pages_keep_their_own_words(parse: Parse, content: bytes) -> None:
    (page,) = parse(content, "application/pdf")
    assert page.read_by == "pypdfium2"
    assert "Migraine on 25 days a month." in page.text


def test_lines_of_a_tilted_page_stay_together() -> None:
    def box(x: float, y: float) -> list[list[float]]:
        y += x * 0.05
        return [[x, y], [x + 200, y + 10], [x + 200, y + 30], [x, y + 20]]

    boxes = [box(800, 0), box(0, 30), box(0, 0), box(800, 30)]
    assert in_reading_order(boxes, ["b", "c", "a", "d"]) == "a   b\nc   d"


HTML = b"""<html><head><title>x</title><style>p{}</style></head><body><h1>Visit</h1>
<script>alert('stolen')</script><img src="https://example.com/a.png" onerror="alert(1)">
<p>Migraine on <b>12 days</b> a&nbsp;month</p><p style="display:none">20 days</p>
<table><tr><td>HIT-6</td><td>64</td></tr></table></body></html>"""

CDA = b"""<?xml version="1.0"?><ClinicalDocument xmlns="urn:hl7-org:v3"><recordTarget><patientRole><patient>
<name><given>Mary</given><family>Sample</family></name><birthTime value="19510822"/></patient></patientRole></recordTarget>
<author><assignedAuthor><assignedPerson><name><given>Ann</given></name></assignedPerson></assignedAuthor></author>
<component><structuredBody><component><section><code code="1"/><title>Plan</title><text><paragraph>Migraine on
12 days a month</paragraph><list><item>Topiramate</item></list></text></section></component></structuredBody></component>
</ClinicalDocument>"""


def test_a_web_page_note_keeps_only_what_a_reader_sees(parse: Parse) -> None:
    (page,) = parse(HTML, "text/html")
    assert page.read_by == "note"
    assert "Migraine on 12 days a month" in page.text
    assert "HIT-6 64" in " ".join(page.text.split())
    assert not any(word in page.text for word in ("stolen", "20 days", "example.com", "p{}"))


def test_a_cda_note_names_its_patient(parse: Parse) -> None:
    (page,) = parse(CDA, "application/xml")
    lines = [line for line in page.text.split("\n") if line]
    assert lines == [
        "Patient: Mary Sample", "Born: 08/22/1951", "Plan", "Migraine on 12 days a month", "Topiramate",
    ]  # fmt: skip


STRUCK = "Migraine on {} days a month."


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (STRUCK.format("<s>25</s> 12"), "text/html"),
        (STRUCK.format("<del>25</del> <strike>26</strike> 12"), "text/html"),
        (STRUCK.format("<span style='text-decoration: line-through'>25</span> 12"), "text/html"),
        (STRUCK.format("<span style='text-decoration-line:underline line-through'>25</span> 12"), "text/html"),
        ("<section><text>" + STRUCK.format("<content revised='delete'>25 <b>or 26</b></content> 12") + "</text></section>", "application/xml"),
        ("<section><text>" + STRUCK.format("<content styleCode='xStrikeout'>25</content> 12") + "</text></section>", "application/xml"),
    ],
)  # fmt: skip
def test_words_the_writer_struck_out_are_left_out(parse: Parse, content: str, kind: str) -> None:
    (page,) = parse(content.encode(), kind)
    assert " ".join(page.text.split()) == STRUCK.format(12)


def test_a_note_tells_who_the_file_is_about(parse: Parse) -> None:
    html = b"<html><head><title>Patient: Pat\n Elsewhere</title></head><body>25 days</body></html>"
    assert [page.named for page in parse(html, "text/html")] == [["Patient: Pat Elsewhere"]]
    assert parse(b"<p>25 days</p>", "text/html")[0].named == []
    assert named_in(b"Patient: Mary Sample", "text/plain") == []
    assert named_in(CDA, "application/xml") == ["Patient: Mary Sample  Born: 08/22/1951"]
    other = b"""<recordTarget><patient><name><given>Pat</given><family>Elsewhere</family></name>
      <birthTime value="19480102"/><guardian><given>Mary</given><family>Sample</family></guardian>
      </patient></recordTarget>"""
    both = CDA.replace(b"<recordTarget>", other + b"<recordTarget>")
    long = both.replace(b"Topiramate", b"<br/>x" * 70)
    pages = parse(long, "application/xml")
    assert len(pages) > 1
    for page in pages:
        assert page.named == [
            "Patient: Pat Elsewhere  Born: 01/02/1948",
            "Patient: Mary Sample  Born: 08/22/1951",
        ]


def test_the_drawn_page_holds_every_word(parse: Parse) -> None:
    text = "PATIENT REPORTS MIGRAINE WITH NAUSEA AND WOMAN MEMORY " * 40 + "W" * 300
    (page,) = parse(text.encode(), "text/plain")
    assert "".join(page.text.split()) == "".join(text.split())
    picture = Image.open(io.BytesIO(page.picture)).convert("L")
    edge = picture.crop((picture.width - 80, 0, picture.width, picture.height))
    assert edge.getextrema()[0] > 200


def test_long_text_becomes_pages(parse: Parse) -> None:
    text = "\n".join(f"Line {n} caf\u00e9" for n in range(150))
    pages = parse(text.encode("cp1252"), "text/plain")
    assert len(pages) == 3
    assert "Line 149 caf\u00e9" in pages[-1].text


def huge_picture() -> bytes:
    """A tiny file that says it is 60,000 by 60,000 dots."""

    def part(name: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
        )

    head = struct.pack(">IIBBBBB", 60_000, 60_000, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + part(b"IHDR", head)
        + part(b"IDAT", zlib.compress(b"\0"))
        + part(b"IEND", b"")
    )


BOMB = b'<!DOCTYPE a [<!ENTITY b "bbbb"><!ENTITY c "&b;&b;&b;&b;">]><a>&c;</a>'
OUTSIDE = b'<!DOCTYPE a [<!ENTITY b SYSTEM "file:///etc/passwd">]><a>&b;</a>'


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (b"%PDF-1.4 broken", "application/pdf"),
        (one_page(NOTE), "image/png"),
        (huge_picture(), "image/png"),
        (BOMB, "application/xml"),
        (OUTSIDE, "application/xml"),
        (b"<a><b></a>", "application/xml"),
        (b"<nonXMLBody><text representation='B64'>AAAA</text></nonXMLBody>", "application/xml"),
        (b"word\n" * 200_000, "text/plain"),
        (b"a" * 6_000_000, "text/html"),
        (b"MZ", "application/x-msdownload"),
    ],
    ids=["broken", "wrong kind", "huge picture", "entity bomb", "outside file", "broken xml",
         "file inside", "endless lines", "too large", "unknown"],
)  # fmt: skip
def test_harmful_files_are_refused_and_the_parser_goes_on(
    parse: Parse, content: bytes, kind: str
) -> None:
    with pytest.raises(CannotRead):
        parse(content, kind)
    assert parse(b"still here", "text/plain")[0].text == "still here"


def test_deeply_nested_html_is_harmless(parse: Parse) -> None:
    (page,) = parse(b"<div hidden>" + b"<p>" * 100_000 + b"x" + b"</div>seen", "text/html")
    assert page.text == "seen"


def test_the_reader_waits_longer_than_the_parser_may_take() -> None:
    assert LEASE_MINUTES * 60 > SECONDS + 120
