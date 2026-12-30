import base64
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from prior_auth.ehr.adapters import CODED, NOTES, Adapter
from prior_auth.ehr.fhir import Fhir, Found
from prior_auth.ehr.notes import open_note
from prior_auth.ehr.record import Patient, read_record

ZONE = ZoneInfo("America/New_York")
PAGE = b"<html><body><p>Visit note.</p></body></html>"


def note(*forms: tuple[str, bytes]) -> dict[str, Any]:
    return {
        "resourceType": "DocumentReference",
        "id": "n1",
        "status": "current",
        "content": [
            {"attachment": {"contentType": kind, "data": base64.b64encode(data).decode()}}
            for kind, data in forms
        ],
    }


def test_a_pdf_is_read_before_an_ehrs_own_xml() -> None:
    row = note(("application/xml", b"<report/>"), ("application/pdf", b"%PDF-1.7"))
    assert open_note(Fhir("https://ehr.example"), row, ZONE).kind == "application/pdf"


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (PAGE, "text/html"),
        (b'<?xml version="1.0"?>\n<!DOCTYPE html>\n' + PAGE, "text/html"),
        (b"<ClinicalDocument><title>html</title></ClinicalDocument>", "application/xml"),
    ],
)
def test_a_web_page_labeled_as_xml(content: bytes, kind: str) -> None:
    assert open_note(Fhir("https://ehr.example"), note(("text/xml", content)), ZONE).kind == kind


def test_the_long_part_of_the_record_is_read_last(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def records(self: Adapter, fhir: Fhir, kind: str, patient: str) -> Found:
        asked.append(kind)
        return Found()

    monkeypatch.setattr(Adapter, "records", records)
    patient: Any = Patient(None, "p1", "Test Person", None, "1", ZONE, {}, set())  # type: ignore[arg-type]
    monkeypatch.setattr("prior_auth.ehr.record._write_coded", lambda *_: None)
    read_record(Fhir("https://ehr.example"), Adapter(), patient)
    assert asked == [*CODED, NOTES]
