import pytest

from tests.database.caller import Caller

GIVE = "insert into user_role values ('{%s}', '%s')"
ADD = "insert into app_user (id, clinic_id, name, email) values ('{version}', '{%s}', 'New', 'new@demo.example')"
LINK = "select * from make_password_link('%s', '%s')"
USE = "select from use_password_link('%s', 'new hash') u where u is not null"
PRIYA = "priya.demo@demo.example"

NEVER = {
    "priya": [
        "select password_hash from app_user",
        "select from session",
        "select from password_link",
        "select forget_old_sign_ins()",
        GIVE % ("priya", "administrator"),
        LINK % ("marcus.demo@demo.example", "t"),
        "update app_user set active = false where id = '{dana}'",
    ],
    "marcus": [GIVE % ("marcus", "administrator"), GIVE % ("priya", "manager")],
}

NEVER_EVEN_WITH_PASSWORD = [
    "update app_user set password_hash = 'mine' where id = '{priya}'",
    "update app_user set email = 'me@x.example' where id = '{priya}'",
    GIVE % ("alex", "specialist"),
    GIVE % ("priya", "administrator"),
    GIVE % ("olive", "manager"),
    "delete from user_role where user_id = '{alex}'",
    "update app_user set active = false where id = '{olive}'",
    LINK % ("olive@other.example", "t"),
    ADD % "other_clinic",
]

NEEDS_PASSWORD = [
    GIVE % ("priya", "manager"),
    "delete from user_role where user_id = '{priya}'",
    ADD % "clinic",
    "update app_user set active = false where id = '{priya}'",
    LINK % (PRIYA, "t"),
]


@pytest.mark.parametrize(("who", "command"), [(w, c) for w, cs in NEVER.items() for c in cs])
def test_refused(caller: Caller, who: str, command: str) -> None:
    caller.become(who)
    assert caller.is_refused(command)


@pytest.mark.parametrize("command", NEVER_EVEN_WITH_PASSWORD)
def test_administrator_can_never(caller: Caller, command: str) -> None:
    caller.become("alex")
    caller.confirm_password()
    assert caller.is_refused(command)


@pytest.mark.parametrize("command", NEEDS_PASSWORD)
def test_access_changes_need_the_password(caller: Caller, command: str) -> None:
    caller.become("alex")
    assert caller.is_refused(command)
    caller.confirm_password()
    assert caller.run(command) > 0


def test_a_session_cannot_confirm_someone_else(caller: Caller) -> None:
    caller.become("alex")
    caller.leave_history()
    caller.conn.execute("select start_session('alex session')")
    caller.become("priya")
    assert caller.is_refused("select password_confirmed('alex session')")


def test_newest_link_works_once(caller: Caller) -> None:
    caller.become("nobody")
    assert caller.run(LINK % (PRIYA, "old"))
    # A real "forgot password" comes later than the last one, never in the same instant.
    assert caller.run(LINK % (PRIYA, "new"))
    assert caller.is_refused(USE % "old")
    assert caller.run(USE % "new")
    assert caller.is_refused(USE % "new")


def test_three_links_an_hour(caller: Caller) -> None:
    caller.become("nobody")
    for number in range(3):
        assert caller.run(LINK % (PRIYA, number))
    assert caller.is_refused(LINK % (PRIYA, "fourth"))


def test_link_for_an_unknown_email(caller: Caller) -> None:
    caller.become("nobody")
    assert caller.is_refused(LINK % ("nobody@demo.example", "t"))


@pytest.mark.parametrize(
    ("change", "works"),
    [
        ("last_seen_at = now() - interval '14 minutes'", True),
        ("last_seen_at = now() - interval '16 minutes'", False),
        ("expires_at = now() - interval '1 second'", False),
    ],
)
def test_session_time_limits(caller: Caller, change: str, works: bool) -> None:
    caller.become("priya")
    assert caller.run("select start_session('s')")
    caller.conn.execute("reset role")
    caller.conn.execute(f"update session set {change}")
    caller.become("priya")
    assert caller.is_refused("select from find_session('s') s where s is not null") is not works


def test_new_password_ends_every_session(caller: Caller) -> None:
    caller.become("priya")
    caller.run("select start_session('s')")
    caller.become("nobody")
    caller.run(LINK % (PRIYA, "t"))
    caller.run(USE % "t")
    assert caller.is_refused("select from find_session('s') s where s is not null")


def test_wrong_passwords_pause_the_account(caller: Caller) -> None:
    caller.become("nobody")
    hash_shown = f"select from find_login('{PRIYA}') l where l.password_hash is not null"
    for _ in range(4):
        caller.run("select sign_in_failed('{priya}')")
    assert caller.run(hash_shown)
    caller.run("select sign_in_failed('{priya}')")
    assert caller.is_refused(hash_shown)
    caller.become("priya")
    assert caller.is_refused("select start_session('s')")


def test_old_sessions_and_links_stay_dead_after_off_and_on(caller: Caller) -> None:
    caller.become("nobody")
    caller.run(LINK % (PRIYA, "t"))
    caller.become("priya")
    caller.run("select start_session('s')")
    caller.become("alex")
    caller.confirm_password()
    for active in ("false", "true"):
        assert caller.run(f"update app_user set active = {active} where id = '{{priya}}'")
    caller.become("nobody")
    assert caller.is_refused("select from find_session('s') s where s is not null")
    assert caller.is_refused(USE % "t")


def test_administrator_role_cannot_be_combined(caller: Caller) -> None:
    caller.become("alex")
    caller.confirm_password()
    caller.run("delete from user_role where user_id = '{priya}'")
    assert caller.run(GIVE % ("priya", "administrator"))
    assert caller.is_refused(GIVE % ("priya", "manager"))


def test_only_your_own_clinic_is_listed(caller: Caller) -> None:
    caller.become("priya")
    assert caller.run("select from clinic") == 1
    assert caller.is_refused("select from clinic where id = '{other_clinic}'")
