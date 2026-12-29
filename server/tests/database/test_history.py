import pytest

from tests.database.caller import Caller

WRITE = """insert into audit_event (area, actor_kind, actor_id, clinic_id, action, result, previous_hash, hash)
  values ('request', 'user', '{%s}', '{%s}', 'x', 'ok', '1', '2')"""


@pytest.mark.parametrize(
    "command",
    [
        "update request set version = version + 1 where id = '{mary_request}'",
        "update item_result set status = 'not_needed', settle_note = 'x', settled_by = '{priya}', settled_at = now() where request_id = '{mary_request}'",
        "select start_session('s')",
        "insert into job (same_work_key, kind, clinic_id, patient_id, request_id) values ('k', 'find_proof', '{clinic}', '{mary}', '{mary_request}')",
        "select sign_in_failed('{priya}')",
    ],
)
def test_nothing_changes_without_a_history_entry(caller: Caller, command: str) -> None:
    caller.become("priya")
    assert caller.is_refused(command, history=False)
    assert not caller.is_refused(command, history=True)


@pytest.mark.parametrize("who", ["priya", "marcus", "alex", "worker"])
@pytest.mark.parametrize(
    "command",
    ["update audit_event set action = 'x'", "delete from audit_event", "truncate audit_event"],
)
def test_nobody_rewrites_history(caller: Caller, who: str, command: str) -> None:
    caller.become(who)
    assert caller.is_refused(command)


def test_even_the_owner_cannot_rewrite_history(caller: Caller) -> None:
    caller.conn.execute("reset role")
    assert caller.is_refused("update audit_event set action = 'x'", history=False)


def test_history_is_written_in_your_own_name(caller: Caller) -> None:
    caller.become("priya")
    assert caller.is_refused(WRITE % ("marcus", "clinic"), history=False)
    assert caller.is_refused(WRITE % ("priya", "other_clinic"), history=False)
    assert caller.run(WRITE % ("priya", "clinic"), history=False)


def test_specialist_sees_only_work_on_the_open_request(caller: Caller) -> None:
    caller.become("priya")
    assert caller.is_refused("select from audit_event", history=False)
    caller.open_request("susan_request")
    assert caller.run("select from audit_event", history=False)
    assert caller.is_refused("select from audit_event where area <> 'request'", history=False)


def test_manager_sees_the_clinic(caller: Caller) -> None:
    caller.become("marcus")
    assert caller.run("select from audit_event where area = 'access'")
    assert caller.is_refused("select from audit_event where clinic_id = '{other_clinic}'")


def test_administrator_sees_only_accounts(caller: Caller) -> None:
    caller.become("alex")
    assert caller.run("select from audit_event where area = 'account'")
    assert caller.is_refused("select from audit_event where area <> 'account'")


def test_account_entries_never_name_a_patient(caller: Caller) -> None:
    caller.conn.execute("reset role")
    command = """insert into audit_event (area, actor_kind, action, patient_id, result, previous_hash, hash)
      values ('account', 'system', 'x', '{mary}', 'ok', '1', '2')"""
    assert caller.is_refused(command, history=False)


def test_mode_never_changes(caller: Caller) -> None:
    caller.conn.execute("reset role")
    assert caller.is_refused("update instance set mode = 'real'", history=False)


@pytest.mark.parametrize("who", ["worker", "reader", "retention"])
def test_a_job_cannot_use_a_persons_name(caller: Caller, who: str) -> None:
    caller.become(who)
    named = """insert into audit_event (area, actor_kind, actor_id, clinic_id, action, result, previous_hash, hash)
      values ('account', 'job', %s, '{clinic}', 'x', 'ok', '1', '2')"""
    assert caller.is_refused(named % "'{elena}'", history=False)
    assert caller.run(named % "null", history=False)


SYSTEM = """insert into audit_event (area, actor_kind, clinic_id, target_kind, target_id, action, result, previous_hash, hash)
  values ('account', 'system', '{%s}', 'user', '{priya}', 'password_link_asked', 'ok', '1', '2')"""


def test_entries_with_nobody_signed_in_go_to_the_right_clinic(caller: Caller) -> None:
    caller.become("nobody")
    assert caller.is_refused(SYSTEM % "other_clinic", history=False)
    assert caller.run(SYSTEM % "clinic", history=False)
    caller.become("priya")
    assert caller.is_refused(SYSTEM % "clinic", history=False)
