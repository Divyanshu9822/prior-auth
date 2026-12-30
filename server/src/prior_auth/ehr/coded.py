"""Turns coded records into one readable page, so staff and the proof search see them like any note."""

from collections.abc import Callable
from datetime import date

from prior_auth.ehr.fhir import Found, Row, row_of, rows_of
from prior_auth.ehr.words import code_of, concept, known_code, line

TITLE = "Coded records in the EHR"


def _joined(*parts: str) -> str:
    return ", ".join(part for part in parts if part)


def _named(value: object) -> str:
    code = known_code(value)
    name = concept(value) or "No name given"
    return f"{name} ({code})" if code else name


def _on(word: str, value: object) -> str:
    return f"{word} {line(value, 10)}" if value else ""


def _condition(row: Row) -> str:
    since = row.get("onsetDateTime") or row.get("recordedDate")
    return _joined(
        _named(row.get("code")),
        code_of(row.get("clinicalStatus")),
        code_of(row.get("verificationStatus")),
        _on("since" if row.get("onsetDateTime") else "recorded", since),
    )


def _medicine(row: Row) -> str:
    drug = row.get("medicationCodeableConcept")
    name = _named(drug) if drug else line(row_of(row.get("medicationReference")).get("display"))
    doses = [line(dose.get("text")) for dose in rows_of(row.get("dosageInstruction"))]
    return _joined(
        name or "No name given",
        line(row.get("status")),
        _on("ordered", row.get("authoredOn")),
        *doses[:2],
        _reason(row),
    )


def _reason(row: Row) -> str:
    reason = concept(row.get("statusReason"))
    return f"reason: {reason}" if reason else ""


def _allergy(row: Row) -> str:
    reactions = [
        concept(sign)
        for reaction in rows_of(row.get("reaction"))
        for sign in rows_of(reaction.get("manifestation"))
    ]
    return _joined(
        _named(row.get("code")),
        code_of(row.get("clinicalStatus")),
        f"reaction: {', '.join(reactions[:5])}" if any(reactions) else "",
    )


def _survey(row: Row) -> str:
    amount = row_of(row.get("valueQuantity"))
    value = (
        f"{amount['value']} {line(amount.get('unit'), 30)}".strip()
        if "value" in amount
        else str(row.get("valueInteger", ""))
        or concept(row.get("valueCodeableConcept"))
        or line(row.get("valueString"))
    )
    parts = [
        f"{concept(part.get('code'))} {row_of(part.get('valueQuantity')).get('value', '')}".strip()
        for part in rows_of(row.get("component"))
    ]
    return _joined(
        f"{_named(row.get('code'))}: {value or 'no value'}",
        *parts[:20],
        _on("on", row.get("effectiveDateTime")),
    )


SECTIONS: dict[str, tuple[str, Callable[[Row], str]]] = {
    "Condition": ("Conditions", _condition),
    "MedicationRequest": ("Medicine orders", _medicine),
    "AllergyIntolerance": ("Allergies", _allergy),
    "Observation": ("Scores and questionnaires", _survey),
}


def is_mistake(row: Row) -> bool:
    marks = (row.get("status"), row.get("docStatus"), code_of(row.get("verificationStatus")))
    return "entered-in-error" in marks


def coded_page(name: str, born: date, found: dict[str, Found]) -> str:
    lines = [TITLE, f"Patient: {name}  Born: {born:%m/%d/%Y}"]
    for kind, (heading, describe) in SECTIONS.items():
        records = found[kind]
        rows = sorted({describe(row) for row in records.rows if not is_mistake(row)})
        lines += ["", heading, *(f"- {row}" for row in rows)]
        if not records.complete:
            lines.append("Some of these could not be read.")
        elif not rows:
            lines.append("None recorded.")
    return "\n".join(lines) + "\n"
