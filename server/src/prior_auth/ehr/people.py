"""Matching people in the EHR with patients the clinic already has."""

from datetime import date

from prior_auth.ehr.fhir import Fhir, Row, rows_of
from prior_auth.ehr.words import line, same_name


def is_same_person(patient: Row, name: str, born: date) -> bool:
    return patient.get("birthDate") == born.isoformat() and same_name(name, patient)


def has_number(patient: Row, mrn: str) -> bool:
    return any(line(n.get("value")) == mrn for n in rows_of(patient.get("identifier")))


def find_by_hand(fhir: Fhir, mrn: str, name: str, born: date) -> str | None:
    """The EHR id of a patient staff typed in. Number, name and birth date must all agree on one person."""
    found = fhir.search("Patient", {"identifier": mrn})
    same = [p for p in found.rows if has_number(p, mrn) and is_same_person(p, name, born)]
    return str(same[0]["id"]) if found.complete and len(same) == 1 and same[0].get("id") else None
