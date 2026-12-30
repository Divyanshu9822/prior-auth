import base64
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from prior_auth.ehr.adapters import NOTES, Adapter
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


def test_one_slow_part_leaves_time_for_the_rest(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1000.0
    started: dict[str, float] = {}
    monkeypatch.setattr("prior_auth.ehr.fhir.time.monotonic", lambda: now)

    def records(self: Adapter, fhir: Fhir, kind: str, patient: str) -> Found:
        """Every list goes on until its time is up."""
        nonlocal now
        started[kind], now = now - 1000, fhir.until
        return Found(complete=False)

    monkeypatch.setattr(Adapter, "records", records)
    monkeypatch.setattr("prior_auth.ehr.record._write_coded", lambda *_: None)
    patient: Any = Patient(None, "p1", "Test Person", None, "1", ZONE, {}, set())  # type: ignore[arg-type]
    read_record(Fhir("https://ehr.example"), Adapter(), patient)
    assert started == {
        "Condition": 0, "MedicationRequest": 60, "AllergyIntolerance": 120, "Observation": 180,
        NOTES: 240,
    }  # fmt: skip
