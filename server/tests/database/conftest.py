from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row

from prior_auth.config import Settings
from tests.database.caller import Caller


@pytest.fixture
def conn(template: Settings) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(template.owner_database, row_factory=dict_row) as conn:
        yield conn
        conn.rollback()


@pytest.fixture
def ids(conn: psycopg.Connection[Any]) -> dict[str, str]:
    """Names for the rows the tests talk about, such as {priya} or {mary_request}."""
    found: dict[str, str] = {}
    for row in conn.execute("select split_part(lower(name), ' ', 1) as name, id from app_user"):
        found[row["name"]] = str(row["id"])
    rows = conn.execute(
        """select split_part(lower(p.name), ' ', 1) as name, p.id, r.id as request, r.clinic_id
           from patient p join request r on r.patient_id = p.id"""
    ).fetchall()
    for row in rows:
        found[row["name"]] = str(row["id"])
        found[f"{row['name']}_request"] = str(row["request"])
        found["other_clinic" if row["name"] == "otto" else "clinic"] = str(row["clinic_id"])
    version = conn.execute("""select v.id, v.checklist_id from checklist_version v join checklist c on c.id = v.checklist_id
           where c.treatment = 'botox_chronic_migraine'""").fetchone()
    policy = conn.execute("select id from policy_version where label = '7'").fetchone()
    assert version
    assert policy
    found |= {
        "version": str(version["id"]),
        "checklist": str(version["checklist_id"]),
        "policy_version": str(policy["id"]),
    }
    for key in ("migraine_days", "pain", "headache_days"):
        item = conn.execute("select id from checklist_item where item_key = %s", [key]).fetchone()
        assert item
        found[key] = str(item["id"])
    _add_files(conn, found)
    return found


def _add_files(conn: psycopg.Connection[Any], ids: dict[str, str]) -> None:
    """One checked page for Mary, one for John, and one new file nobody has checked."""

    def file(name: str, patient: str, kind: str, state: str = "ready") -> None:
        row = conn.execute(
            """insert into stored_file (clinic_id, patient_id, kind, media_type, bytes, sha256, key_name, state)
               values (%s, %s, %s, 'application/pdf', 1, %s, 'k1', %s) returning id""",
            [ids["clinic"], ids[patient], kind, name.encode(), state],
        ).fetchone()
        assert row
        ids[name] = str(row["id"])

    def document(name: str, patient: str, file_id: str, usable: str) -> None:
        row = conn.execute(
            """insert into document (clinic_id, patient_id, source, title, file_id, usable, added_by)
               values (%s, %s, 'upload', 'note', %s, %s, %s) returning id""",
            [ids["clinic"], ids[patient], ids[file_id], usable, ids["priya"]],
        ).fetchone()
        assert row
        ids[name] = str(row["id"])
        conn.execute(
            "insert into document_page (document_id, patient_id, clinic_id, number, body, cleared, reader) values (%s, %s, %s, 1, 'text', %s, 'test')",
            [ids[name], ids[patient], ids["clinic"], usable == "yes"],
        )

    for name, patient in (("mary_file", "mary"), ("john_file", "john"), ("new_file", "mary")):
        file(name, patient, "document")
    file("spare_file", "mary", "document")
    file("mary_package", "mary", "package")
    file("john_package", "john", "package")
    document("mary_note", "mary", "mary_file", "yes")
    document("john_note", "john", "john_file", "yes")
    document("unchecked", "mary", "new_file", "checking")
    proof = conn.execute(
        """insert into proof (request_id, item_id, patient_id, clinic_id, document_id, page_number, quote, found_by)
           values (%s, %s, %s, %s, %s, 1, 'text', 'code') returning id""",
        [ids["mary_request"], ids["pain"], ids["mary"], ids["clinic"], ids["mary_note"]],
    ).fetchone()
    assert proof
    ids["proof"] = str(proof["id"])


@pytest.fixture
def caller(conn: psycopg.Connection[Any], ids: dict[str, str]) -> Caller:
    return Caller(conn, ids)
