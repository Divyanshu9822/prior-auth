"""Plain words and dates out of FHIR records."""

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from prior_auth.ehr.fhir import Row, list_of, row_of, rows_of

SYSTEMS = {
    "http://hl7.org/fhir/sid/icd-10-cm": "ICD-10-CM",
    "http://www.nlm.nih.gov/research/umls/rxnorm": "RxNorm",
    "http://snomed.info/sct": "SNOMED CT",
    "http://loinc.org": "LOINC",
}


def line(value: Any, longest: int = 120) -> str:
    """One line of plain text, whatever the EHR put in it."""
    text = "".join(c if c.isprintable() else " " for c in value) if isinstance(value, str) else ""
    return " ".join(text.split())[:longest].strip()


def concept(value: Any) -> str:
    row = row_of(value)
    shown = [line(coding.get("display")) for coding in rows_of(row.get("coding"))]
    return line(row.get("text")) or next((text for text in shown if text), "")


def codes(value: Any) -> set[str]:
    """Every code of a concept, as "system|code"."""
    return {
        f"{coding.get('system') or ''}|{coding.get('code')}"
        for coding in rows_of(row_of(value).get("coding"))
        if coding.get("code")
    }


def known_code(value: Any) -> str:
    for coding in rows_of(row_of(value).get("coding")):
        name = SYSTEMS.get(str(coding.get("system")))
        if name and coding.get("code"):
            return f"{name} {line(coding['code'], 40)}"
    return ""


def code_of(value: Any) -> str:
    return next((str(c.get("code") or "") for c in rows_of(row_of(value).get("coding"))), "")


def day(value: Any, zone: ZoneInfo) -> date | None:
    """The day in the clinic's own time zone. A year or month alone is not a day."""
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if len(str(value)) > 10 and moment.tzinfo:
        try:
            moment = moment.astimezone(zone)
        except OverflowError:
            return None
    return moment.date()


def names(patient: Row) -> list[str]:
    """Every current name, the official one first."""
    rows = [n for n in rows_of(patient.get("name")) if n.get("use") not in ("old", "maiden")]
    rows.sort(key=lambda n: n.get("use") != "official")
    found = []
    for name in rows:
        given = [str(part) for part in list_of(name.get("given"))]
        whole = " ".join([*given, str(name.get("family") or "")])
        found.append(line(whole if name.get("family") else name.get("text")))
    return [name for name in found if name]


def same_name(ours: str, patient: Row) -> bool:
    """Every part of our name appears in one of theirs, so a middle name does not get in the way."""
    wanted = set(ours.casefold().replace(",", " ").split())
    return bool(wanted) and any(wanted <= set(name.casefold().split()) for name in names(patient))


def record_number(patient: Row) -> str | None:
    for number in rows_of(patient.get("identifier")):
        kinds = {c.get("code") for c in rows_of(row_of(number.get("type")).get("coding"))}
        if "MR" in kinds and number.get("use") != "old" and number.get("value"):
            return line(number["value"], 60)
    return None
