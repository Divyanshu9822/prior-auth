from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
import pytest

from prior_auth.audit.chain import check_chains
from prior_auth.audit.routes import safe_cell
from prior_auth.cli import check_history
from prior_auth.config import Settings
from tests.api.conftest import SignIn


def test_manager_sees_who_looked(signed_in: SignIn) -> None:
    signed_in("priya").post("/api/requests/search", json={"text": "Mary"})
    entries = signed_in("marcus").get("/api/activity").json()["entries"]
    searched = next(e for e in entries if e["action"] == "patients_searched")
    assert searched["actor"] == "Priya Demo"
    assert "Mary" not in str(searched)


def test_administrator_sees_no_patients(signed_in: SignIn) -> None:
    entries = signed_in("alex").get("/api/activity").json()["entries"]
    assert {e["area"] for e in entries} == {"account"}
    assert all(e["patient"] is None for e in entries)


def test_specialist_cannot_read_it_and_the_try_is_recorded(signed_in: SignIn) -> None:
    assert signed_in("priya").get("/api/activity").status_code == 403
    entries = signed_in("marcus").get("/api/activity").json()["entries"]
    assert any(e["result"] == "refused" and e["actor"] == "Priya Demo" for e in entries)


def test_pages_do_not_repeat(signed_in: SignIn) -> None:
    client = signed_in("marcus")
    for _ in range(40):
        client.post("/api/requests/search", json={})
    first = client.get("/api/activity").json()
    second = client.get(f"/api/activity?before={first['next']}").json()
    assert len(first["entries"]) == 50
    assert not {e["id"] for e in first["entries"]} & {e["id"] for e in second["entries"]}


def test_export_has_record_numbers_and_no_patient_names(signed_in: SignIn) -> None:
    text = signed_in("marcus").get("/api/activity/export").text
    assert "DEMO-94" in text
    assert "Susan" not in text


def test_spreadsheet_formulas_are_plain_text() -> None:
    assert safe_cell("=1+1") == "'=1+1"


def test_history_chain_holds_when_many_people_work_at_once(
    signed_in: SignIn, settings: Settings, owner: psycopg.Connection[Any]
) -> None:
    client = signed_in("priya")
    with ThreadPoolExecutor(8) as threads:
        answers = threads.map(lambda _: client.post("/api/requests/search", json={}), range(40))
        assert {answer.status_code for answer in answers} == {200}
    assert _broken(owner, settings) == []


def test_changed_history_is_found(settings: Settings, owner: psycopg.Connection[Any]) -> None:
    owner.execute("set session_replication_role = replica")
    row = owner.execute("select id from audit_event order by id offset 5 limit 1").fetchone()
    assert row
    owner.execute("update audit_event set action = 'x' where id = %s", [row["id"]])
    owner.execute("update audit_event set action = 'x' where id = %s", [row["id"] + 5])
    assert _broken(owner, settings) == [row["id"], row["id"] + 5]


def test_removed_history_is_found(settings: Settings, owner: psycopg.Connection[Any]) -> None:
    owner.execute("set session_replication_role = replica")
    owner.execute("delete from audit_event where id = (select min(id) + 5 from audit_event)")
    assert len(_broken(owner, settings)) == 1


def test_a_cut_off_end_is_found_with_the_last_code(
    settings: Settings, owner: psycopg.Connection[Any]
) -> None:
    with owner.transaction():
        seen = check_chains(owner, settings.history_key).newest
    check_history(settings, seen)
    owner.execute("set session_replication_role = replica")
    owner.execute("delete from audit_event where id = (select max(id) from audit_event)")
    check_history(settings, None)
    with pytest.raises(SystemExit):
        check_history(settings, seen)


def _broken(owner: psycopg.Connection[Any], settings: Settings) -> list[int]:
    with owner.transaction():
        return check_chains(owner, settings.history_key).broken
