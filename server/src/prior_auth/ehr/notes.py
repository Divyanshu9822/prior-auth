"""Notes: which ones count, and the file behind each."""

import base64
import binascii
import json
import re
from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from prior_auth.ehr.coded import is_mistake
from prior_auth.ehr.fhir import LARGEST_FILE, Fhir, Row, has_id, row_of, rows_of
from prior_auth.ehr.words import concept, day, line
from prior_auth.web import NoAnswer

# In the order we like them best, when the EHR offers the same note in several forms. XML comes after
# PDF, because some EHRs send their own kind of XML that only they can read.
XML = "application/xml"
KINDS = ("text/plain", "text/html", "application/pdf", XML, "image/tiff", "image/png", "image/jpeg")


@dataclass(frozen=True, slots=True)
class Note:
    """`ref` names the note, `version` one state of it. A note signed later is a new version."""

    ref: str
    version: str
    title: str
    written_on: date | None
    author: str | None
    signed: str
    kind: str
    content: bytes


def ref_of(row: Row) -> str:
    return f"DocumentReference/{row.get('id')}"


def version_of(row: Row) -> str:
    meta = row_of(row.get("meta"))
    state = meta.get("versionId") or meta.get("lastUpdated") or row.get("docStatus") or "1"
    return f"{ref_of(row)}/_history/{line(state, 60)}"


def is_current(row: Row) -> bool:
    return has_id(row) and row.get("status") == "current" and not is_mistake(row)


def signed(row: Row) -> str:
    if row.get("docStatus") == "preliminary":
        return "no"
    if row.get("docStatus") in ("final", "amended") or row.get("authenticator"):
        return "yes"
    return "unknown"


def _written_on(row: Row, zone: ZoneInfo) -> date | None:
    visit = row_of(row_of(row.get("context")).get("period")).get("start")
    return day(visit, zone) or day(row.get("date"), zone)


def _author(row: Row) -> str | None:
    people = [*rows_of(row.get("author")), row_of(row.get("authenticator"))]
    return next((name for person in people if (name := line(person.get("display")))), None)


def _plain_kind(value: object) -> str:
    kind = str(value or "").partition(";")[0].strip().lower()
    return XML if kind in ("text/xml", "application/cda+xml", "application/hl7-sdwg+xml") else kind


def _decoded(data: object) -> bytes:
    try:
        return base64.b64decode(str(data), validate=True)
    except binascii.Error, ValueError:
        raise NoAnswer("the file is broken", 0) from None


def _looks_like_a_web_page(content: bytes) -> bool:
    """Some EHRs label web pages as XML."""
    return (
        re.match(rb"(\xef\xbb\xbf)?\s*(<\?xml[^>]*>\s*)?(<!doctype )?<?html\b", content[:500], re.I)
        is not None
    )


def _content(fhir: Fhir, attachment: Row) -> tuple[bytes, str]:
    kind = _plain_kind(attachment.get("contentType"))
    if attachment.get("data"):
        return _decoded(attachment["data"]), kind
    content, sent = fhir.file(str(attachment["url"]), kind)
    if sent in ("application/fhir+json", "application/json"):
        try:
            wrapped = row_of(json.loads(content))
        except ValueError:
            raise NoAnswer("the file is broken", 0) from None
        return _decoded(wrapped.get("data")), _plain_kind(wrapped.get("contentType"))
    return content, found if (found := _plain_kind(sent)) in KINDS else kind


def open_note(fhir: Fhir, row: Row, zone: ZoneInfo) -> Note:
    """Raises NoAnswer when the file cannot be read, or comes only in a form we cannot open."""
    offered = [row_of(part.get("attachment")) for part in rows_of(row.get("content"))]
    usable = [
        a
        for a in offered
        if _plain_kind(a.get("contentType")) in KINDS and (a.get("data") or a.get("url"))
    ]
    if not usable:
        raise NoAnswer("no file we can open", 0)
    best = min(usable, key=lambda a: KINDS.index(_plain_kind(a.get("contentType"))))
    content, kind = _content(fhir, best)
    if kind == XML and _looks_like_a_web_page(content):
        kind = "text/html"
    if not content or len(content) > LARGEST_FILE or kind not in KINDS:
        raise NoAnswer("no file we can open", 0)
    title = concept(row.get("type")) or line(row.get("description")) or "Note from the EHR"
    return Note(
        ref_of(row), version_of(row), title, _written_on(row, zone), _author(row),
        signed(row), kind, content,
    )  # fmt: skip
