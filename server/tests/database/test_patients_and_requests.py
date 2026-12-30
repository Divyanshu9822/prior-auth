"""The database must refuse these even when the application forgets to check."""

import pytest

from tests.database.caller import Caller

ACCEPT = "update proof set state = 'accepted', decided_at = now(), decided_by = '{%s}' where id = '{proof}'"
ADD_PROOF = """insert into proof (request_id, item_id, patient_id, clinic_id, document_id, page_number, quote, found_by, state, decided_by, decided_at)
  values ('{mary_request}', '{pain}', '{mary}', '{clinic}', '{%s}', 1, 'text', 'person', 'accepted', '{priya}', now())"""
DECIDE = """insert into decision (request_id, clinic_id, outcome, tracking_number, decided_on, recorded_by)
  values ('{william_request}', '{clinic}', 'approved', 'T', current_date, '{%s}')"""

REFUSED = {
    "nobody": [
        "select from request",
        "select from patient",
        "select from document_page",
        "select from audit_event",
    ],
    "priya": [
        "select from request where clinic_id = '{other_clinic}'",
        "select from patient where id = '{otto}'",
        "delete from patient",
        "delete from request",
        ACCEPT % "marcus",
        "update proof set quote = 'better' where id = '{proof}'",
        ADD_PROOF % "john_note",
        ADD_PROOF % "unchecked",
        DECIDE % "dana",
        "update request set status = 'ready' where id = '{mary_request}'",
        "update request set status = 'sent' where id = '{mary_request}'",
        "update request set status = 'needs_review' where id = '{william_request}'",
        "update request set status = 'approved' where id = '{william_request}'",
        """insert into proof (request_id, item_id, patient_id, clinic_id, fhir_ref, found_by, state, decided_by, decided_at)
           values ('{mary_request}', '{pain}', '{mary}', '{clinic}', 'made/up', 'person', 'accepted', '{priya}', now())""",
        "create temporary table request (id uuid)",
        "update request set patient_id = '{john}' where id = '{mary_request}'",
        "update request set assigned_to = '{olive}' where id = '{mary_request}'",
        "update item_result set settled_by = '{dana}', settled_at = now() where request_id = '{mary_request}'",
    ],
    "marcus": [
        "select from request where clinic_id = '{other_clinic}'",
        "update request set status = 'ready' where id = '{mary_request}'",
        "update request set planned_on = current_date where id = '{mary_request}'",
        ACCEPT % "marcus",
        DECIDE % "marcus",
        "insert into patient (clinic_id, ehr_id, mrn, name, born) values ('{clinic}', 'n', 'n', 'n', '1950-01-01')",
    ],
    "alex": [
        "select from patient",
        "select from request",
        "select from document",
        "select from document_page",
        "select from stored_file",
        "select from item_result",
        "select from proof",
        "select from doctor_question",
        "select from decision",
    ],
    "worker": [
        "select from patient where clinic_id = '{other_clinic}'",
        "update proof set state = 'accepted' where id = '{proof}'",
        DECIDE % "priya",
        "update request set status = 'approved' where id = '{mary_request}'",
        "delete from patient",
        "select from app_user",
        "update item_result set status = 'not_needed' where request_id = '{mary_request}'",
        "update request set status = 'ready' where id = '{mary_request}'",
        """insert into package (request_id, patient_id, clinic_id, number, file_id, pages, fingerprint, built_by)
           values ('{mary_request}', '{mary}', '{clinic}', 9, '{mary_package}', 1, 'x', '{priya}')""",
    ],
    "reader": ["select from patient", "select from request", "select from proof"],
}

ALLOWED = {
    "priya": [
        "select from request",
        "select from patient",
        ACCEPT % "priya",
        ADD_PROOF % "mary_note",
        DECIDE % "priya",
        "update item_result set status = 'not_needed', settle_note = 'x', settled_by = '{priya}', settled_at = now() where request_id = '{mary_request}'",
    ],
    "marcus": [
        "select from request",
        "update request set assigned_to = '{dana}', version = version + 1 where id = '{mary_request}'",
    ],
    "worker": [
        "select from patient",
        "update request set status = 'needs_review' where id = '{mary_request}'",
    ],
    "reader": ["select from document", "select from document_page"],
}


def cases(table: dict[str, list[str]]) -> list[tuple[str, str]]:
    return [(who, command) for who, commands in table.items() for command in commands]


@pytest.mark.parametrize(("who", "command"), cases(REFUSED))
def test_refused(caller: Caller, who: str, command: str) -> None:
    caller.become(who)
    assert caller.is_refused(command)


@pytest.mark.parametrize(("who", "command"), cases(ALLOWED))
def test_allowed(caller: Caller, who: str, command: str) -> None:
    caller.become(who)
    assert caller.run(command) > 0


def test_worker_without_a_clinic_sees_nothing(caller: Caller) -> None:
    caller.become("worker")
    caller.conn.execute("select set_config('app.clinic_id', '', true)")
    assert caller.is_refused("select from patient", history=False)


def test_package_cannot_hold_another_patients_file(caller: Caller) -> None:
    command = """insert into package (request_id, patient_id, clinic_id, number, file_id, pages, fingerprint, built_by)
      values ('{mary_request}', '{mary}', '{clinic}', 1, '{%s}', 1, 'seal', '{priya}')"""
    caller.conn.execute("reset role")
    assert caller.is_refused(command % "john_package", history=False)
    assert not caller.is_refused(command % "mary_package", history=False)


def test_approval_lasts_120_days_counting_the_first(caller: Caller) -> None:
    rows = caller.conn.execute(
        "select last_valid_day - decided_on + 1 as days from decision where outcome = 'approved'"
    ).fetchall()
    assert {row["days"] for row in rows} == {120}


def test_working_days_skip_weekends_and_holidays(caller: Caller) -> None:
    caller.conn.execute(
        "insert into closed_day values (%(c)s, '2026-12-25', 'Christmas Day') on conflict do nothing",
        {"c": caller.ids["clinic"]},
    )
    row = caller.conn.execute(
        "select working_days('2026-12-23', '2026-12-29', %s) as n", [caller.ids["clinic"]]
    ).fetchone()
    assert row
    assert row["n"] == 3


def long_closed(caller: Caller) -> None:
    caller.conn.execute("reset role")
    caller.conn.execute("update clinic set keep_days = 365")
    caller.conn.execute(
        "update request set status = 'closed' where patient_id = %s", [caller.ids["mary"]]
    )
    caller.conn.execute(
        "update request set closed_at = now() - interval '2 years' where patient_id = %s",
        [caller.ids["mary"]],
    )


def test_retention_removes_only_through_the_rule(caller: Caller) -> None:
    left = "select from {table} where patient_id = %s"
    start = "select start_removal('{mary}') as files"
    caller.become("retention")
    row = caller.conn.execute(start.format(**caller.ids)).fetchone()
    assert row
    assert row["files"] is None
    long_closed(caller)
    caller.become("retention")
    assert caller.is_refused(start, history=False)
    caller.leave_history()
    row = caller.conn.execute(start.format(**caller.ids)).fetchone()
    assert row
    assert len(row["files"]) >= 3
    done = "select finish_removal(%s, %s::uuid[]) as gone"
    some = caller.conn.execute(done, [caller.ids["mary"], row["files"][1:]]).fetchone()
    assert some == {"gone": False}
    rest = caller.conn.execute(done, [caller.ids["mary"], row["files"]]).fetchone()
    assert rest == {"gone": True}
    caller.conn.execute("set constraints all immediate")
    caller.conn.execute("reset role")
    for table in ("request", "proof", "item_result", "document", "stored_file", "job", "package"):
        query = left.format(table=table)
        assert caller.conn.execute(query, [caller.ids["mary"]]).fetchone() is None


@pytest.mark.parametrize(
    "command",
    [
        "delete from proof",
        "delete from request where id = '{mary_request}'",
        "delete from patient where id = '{mary}'",
        "select from patient",
        "select from document_page",
        "update stored_file set state = 'removing'",
        "update clinic set keep_days = 365",
    ],
)
def test_retention_touches_no_table_itself(caller: Caller, command: str) -> None:
    long_closed(caller)
    caller.become("retention")
    assert caller.is_refused(command)


def test_retention_stays_in_its_clinic(caller: Caller) -> None:
    long_closed(caller)
    caller.become("retention")
    caller._set("app.clinic_id", caller.ids["other_clinic"])
    row = caller.conn.execute("select start_removal(%s) as files", [caller.ids["mary"]]).fetchone()
    assert row == {"files": None}


def test_nothing_is_settled_without_signed_proof(caller: Caller) -> None:
    settle = "update item_result set settled_by = '{priya}', settled_at = now() where request_id = '{mary_request}' and item_id = '{%s}'"
    caller.become("priya")
    assert caller.is_refused(settle % "migraine_days")
    assert caller.is_refused(settle % "pain")


def test_what_was_sent_is_locked(caller: Caller) -> None:
    caller.become("dana")
    assert caller.is_refused(
        "update item_result set status = 'missing', settled_by = null, settled_at = null where request_id = '{william_request}'"
    )


def test_a_new_try_needs_a_history_entry(caller: Caller) -> None:
    command = "select start_next_try('{patricia_request}', '{{}}'::uuid[])"
    caller.become("priya")
    assert caller.is_refused(command, history=False)
    assert caller.run(command)
