"""Does the EHR clearly show that this payer covers the patient? When in doubt, staff decide."""

import re
from datetime import date

from prior_auth.ehr.fhir import Found, Row, row_of, rows_of
from prior_auth.ehr.words import concept, line

# Plans run by a private insurer, or on top of the main one. They have their own rules.
OTHER_PLANS = re.compile(
    r"\b(advantage|part c|hmo|ppo|managed|replacement|supplement\w*|medigap|secondary|complete)\b"
)
PAYER_TYPES = "https://nahdo.org/sopt"


def _in_force(row: Row, today: date) -> bool:
    period = row_of(row.get("period"))
    start, end = str(period.get("start") or "")[:10], str(period.get("end") or "")[:10]
    now = today.isoformat()
    return row.get("status") == "active" and start <= now and (not end or now <= end)


def _words(row: Row) -> str:
    parts = [concept(row.get("type")), *(line(p.get("display")) for p in rows_of(row.get("payor")))]
    parts += [line(c.get("name")) for c in rows_of(row.get("class"))]
    return " ".join(parts).lower()


def _is_other_plan(row: Row) -> bool:
    types = rows_of(row_of(row.get("type")).get("coding"))
    managed = any(
        t.get("system") == PAYER_TYPES and str(t.get("code")).startswith("11") for t in types
    )
    return managed or bool(OTHER_PLANS.search(_words(row)))


def clearly_covers(payer: str, found: Found, today: date) -> bool:
    """One policy in force, and it is the payer's own."""
    active = [row for row in found.rows if _in_force(row, today)]
    name = re.compile(rf"\b{re.escape(payer.lower())}\b")
    return (
        found.complete
        and bool(active)
        and all(name.search(_words(row)) and not _is_other_plan(row) for row in active)
    )
