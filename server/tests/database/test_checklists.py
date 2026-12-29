import pytest

from tests.database.caller import Caller

DRAFT = "insert into checklist_version (id, checklist_id, number, created_by) values ('{clinic}', '{checklist}', 2, '{%s}')"
ADD_ITEM = """insert into checklist_item (version_id, item_key, position, wording, rule, policy_version_id, policy_quote)
  values ('{%s}', 'new', 1, 'new', '{{}}', '{policy_version}', 'q')"""
SEND = "update checklist_version set state = 'in_review' where number = 2"
APPROVE = "update checklist_version set state = 'approved', approved_at = now(), effective_from = '2030-01-01', approved_by = '{%s}' where number = 2"
REWORD = "update checklist_item set wording = 'better' where version_id = '{clinic}'"


@pytest.fixture
def sent(caller: Caller) -> Caller:
    """A draft written by Priya, reworded and sent by Marcus."""
    caller.become("priya")
    assert caller.run(DRAFT % "priya")
    assert caller.run(ADD_ITEM % "clinic")
    caller.become("marcus")
    assert caller.run(REWORD)
    assert caller.run(SEND)
    return caller


@pytest.mark.parametrize(
    "command",
    [
        "update checklist_version set number = 9 where id = '{version}'",
        "update checklist_item set wording = '10 or more' where version_id = '{version}'",
        "delete from checklist_item where version_id = '{version}'",
        ADD_ITEM % "version",
    ],
)
def test_approved_checklist_never_changes(caller: Caller, command: str) -> None:
    caller.conn.execute("reset role")
    assert caller.is_refused(command, history=False)


def test_draft_must_be_sent_first(caller: Caller) -> None:
    caller.become("priya")
    caller.run(DRAFT % "priya")
    caller.become("elena")
    assert caller.is_refused(APPROVE % "elena")


def test_a_later_edit_does_not_hide_the_first(caller: Caller) -> None:
    caller.become("priya")
    caller.run(DRAFT % "priya")
    caller.run(ADD_ITEM % "clinic")
    caller.become("marcus")
    caller.run(REWORD)
    caller.become("dana")
    caller.run("update checklist_item set position = 2 where version_id = '{clinic}'")
    caller.run(SEND)
    caller.become("marcus")
    assert caller.is_refused(APPROVE % "marcus")


@pytest.mark.parametrize("who", ["priya", "alex", "marcus"])
def test_cannot_approve(sent: Caller, who: str) -> None:
    """Not a manager, or the manager who changed the wording."""
    sent.become(who)
    assert sent.is_refused(APPROVE % who)


def test_another_manager_approves(sent: Caller) -> None:
    sent.become("elena")
    assert sent.is_refused(APPROVE % "marcus")
    assert sent.run(APPROVE % "elena")


def test_wording_is_fixed_after_sending(sent: Caller) -> None:
    assert sent.is_refused(REWORD)
