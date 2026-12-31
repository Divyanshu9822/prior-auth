"""Who may ask for a test of the EHR, checked by the database itself."""

import pytest

from tests.database.caller import Caller

ADD = "insert into job (same_work_key, kind, clinic_id) values ('t', '%s', '{%s}')"
SEE = "select from job where kind = '%s'"


def test_an_administrator_asks_and_sees_the_result(caller: Caller) -> None:
    caller.become("alex")
    assert caller.run(ADD % ("test_ehr", "clinic")) == 1
    assert caller.run(SEE % "test_ehr") == 1
    caller.become("worker")
    done = "update job set state = 'done', outcome = '%s' where kind = 'test_ehr'"
    assert caller.is_refused(done % "Mary Example")
    assert caller.run(done % "connected") == 1


@pytest.mark.parametrize(
    ("who", "command"),
    [
        ("priya", ADD % ("test_ehr", "clinic")),
        ("marcus", ADD % ("test_ehr", "clinic")),
        ("nobody", ADD % ("test_ehr", "clinic")),
        ("alex", ADD % ("test_ehr", "other_clinic")),
        ("alex", ADD % ("find_orders", "clinic")),
        ("alex", "update job set outcome = 'connected'"),
    ],
)
def test_nobody_else_asks_for_it(caller: Caller, who: str, command: str) -> None:
    caller.become(who)
    assert caller.is_refused(command)


def test_an_administrator_sees_no_work_about_patients(caller: Caller) -> None:
    caller.conn.execute(
        """insert into job (same_work_key, kind, clinic_id, patient_id, request_id)
           values ('p', 'fetch_record', %(clinic)s, %(mary)s, %(mary_request)s)""",
        caller.ids,
    )
    caller.become("priya")
    assert caller.run(SEE % "fetch_record") >= 1
    caller.become("alex")
    assert caller.run("select from job where kind not in ('find_orders', 'test_ehr')") == 0


KEY = """insert into ehr_key (id, clinic_id, public_key, sealed, key_name, created_by)
  values ('{version}', '{clinic}', '{{}}', '\\x01', 'k1', '{%s}')"""
CONNECT = """insert into ehr_connection (clinic_id, kind, url, created_by)
  values ('{clinic}', 'oracle', 'https://ehr.example/r4', '{%s}')"""
STATE = "update ehr_connection set state = '%s'"


def test_a_connection_needs_the_password_and_a_test(caller: Caller) -> None:
    caller.become("alex")
    assert caller.is_refused(CONNECT % "alex")
    caller.confirm_password()
    assert caller.run(CONNECT % "alex") == 1
    assert caller.is_refused(STATE % "in_use")
    assert caller.is_refused("update ehr_connection set url = 'https://elsewhere.example'")
    caller.become("worker")
    assert caller.is_refused(STATE % "ended")
    assert caller.is_refused("update ehr_connection set url = 'https://elsewhere.example'")
    assert caller.run(STATE % "in_use") == 1
    assert caller.is_refused(STATE % "testing")
    caller.become("priya")
    assert caller.run("select from ehr_connection") == 0
    row = caller.conn.execute("select has_ehr() as found").fetchone()
    assert row == {"found": True}


@pytest.mark.parametrize("who", ["priya", "marcus", "nobody", "worker"])
def test_only_an_administrator_adds_a_connection_or_a_key(caller: Caller, who: str) -> None:
    caller.become(who)
    assert caller.is_refused(CONNECT % "alex")
    assert caller.is_refused(KEY % "alex")


def test_the_private_key_cannot_be_read_back(caller: Caller) -> None:
    caller.become("alex")
    assert caller.run(KEY % "alex") == 1
    assert caller.run("select public_key from ehr_key") == 1
    assert caller.is_refused("select sealed from ehr_key")
    assert caller.is_refused("delete from ehr_key")
    assert caller.is_refused("select use_ehr('https://ehr.example/r4')")
