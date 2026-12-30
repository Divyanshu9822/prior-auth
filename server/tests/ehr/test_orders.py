"""New orders in the EHR become requests, once each."""

from datetime import date, timedelta
from typing import Any

import pytest

from prior_auth.ehr.fhir import Fhir
from prior_auth.web import NoAnswer
from prior_auth.worker.desk import Desk
from prior_auth.worker.run import add_due_jobs, run_once
from tests.ehr.fake_ehr import GROUP, FakeEhr

FOUND = """select p.name, r.status, r.approval_needed, r.planned_on, r.round, r.ehr_order_id, r.id,
  (select count(*) from item_result i where i.request_id = r.id) as items,
  (select count(*) from job j where j.request_id = r.id and j.kind = 'fetch_record') as jobs
  from request r join patient p on p.id = r.patient_id where p.mrn like 'TEST-0%' and r.ehr_order_id is not null order by p.name"""


def look(desk: Desk, owner: Any) -> list[dict[str, Any]]:
    owner.execute("delete from job where kind = 'find_orders'")
    add_due_jobs(desk)
    desk.queue.kinds[:] = ["find_orders"]
    assert run_once(desk)
    rows: list[dict[str, Any]] = owner.execute(FOUND).fetchall()
    return rows


def last_action(owner: Any) -> str:
    row = owner.execute("select action from audit_event where action like 'orders_checked%' order by id desc limit 1").fetchone()  # fmt: skip
    return str(row["action"])


def test_orders_become_requests_once(desk: Desk, owner: Any) -> None:
    nora, omar, ruth = look(desk, owner)
    assert (nora["name"], nora["status"], nora["approval_needed"]) == ("Nora Q Example", "searching", "yes")  # fmt: skip
    assert nora["planned_on"] == date.today() + timedelta(days=30)
    assert nora["round"] == "first"
    assert nora["items"] == 15
    assert [r["jobs"] for r in (nora, omar, ruth)] == [1, 1, 0]
    assert (ruth["status"], ruth["approval_needed"], ruth["items"]) == ("new", "unknown", 0)
    assert last_action(owner) == "orders_checked:all:3"
    assert look(desk, owner) == [nora, omar, ruth]
    assert last_action(owner) == "orders_checked:all:0"


@pytest.mark.parametrize("group", [GROUP, ""])
def test_an_ehr_that_lists_orders_only_per_patient(
    desk: Desk, ehr: FakeEhr, owner: Any, group: str
) -> None:
    ehr.orders_need_patient = True
    desk.settings.ehr_kind, desk.settings.ehr_group = "oracle", group
    desk.settings.ehr_patients = "" if group else "nora, omar"
    assert len(look(desk, owner)) == (3 if group else 2)


def test_a_patient_added_by_hand_is_linked_only_when_all_agree(desk: Desk, owner: Any) -> None:
    add = """insert into patient (clinic_id, ehr_id, mrn, name, born)
      select id, 'by-hand-' || %s, %s, %s, %s from clinic where name <> 'Other Clinic'"""
    owner.execute(add, ["1", "TEST-01", "Nora Example", "1968-03-14"])
    owner.execute(add, ["2", "TEST-02", "Omar Invented", "1975-11-03"])
    found = look(desk, owner)
    assert [r["name"] for r in found] == ["Nora Example", "Ruth Q Madeup"]
    ids = owner.execute(
        "select ehr_id from patient where mrn in ('TEST-01', 'TEST-02') order by mrn"
    )
    assert [r["ehr_id"] for r in ids] == ["nora", "by-hand-2"]
    assert last_action(owner) == "orders_checked:part:2"


def test_a_failed_search_is_told(desk: Desk, ehr: FakeEhr, owner: Any) -> None:
    ehr.broken.add("Coverage")
    assert {r["status"] for r in look(desk, owner)} == {"new"}
    ehr.broken = {"MedicationRequest"}
    look(desk, owner)
    assert last_action(owner) == "orders_checked:part:0"


def test_the_drug_and_the_visit_make_one_request(desk: Desk, ehr: FakeEhr, owner: Any) -> None:
    order = next(r for r in ehr.rows["MedicationRequest"] if r["id"] == "nora-botox")
    ehr.put(
        "ServiceRequest", order | {"id": "nora-visit", "code": order["medicationCodeableConcept"]}
    )
    assert len(look(desk, owner)) == 3


def test_nothing_is_due_without_codes_and_only_once_an_hour(desk: Desk, owner: Any) -> None:
    count = "select count(*) as n from audit_event where action = 'order_check_due'"
    add_due_jobs(desk)
    add_due_jobs(desk)
    assert owner.execute(count).fetchone()["n"] == 1
    owner.execute("delete from job where kind = 'find_orders'")
    owner.execute("update checklist set order_codes = '{}'")
    add_due_jobs(desk)
    assert owner.execute(count).fetchone()["n"] == 1


@pytest.mark.parametrize(
    "broken",
    [
        {"occurrenceDateTime": "0001-01-01T00:00:00+14:00"},
        {"authoredOn": "0001-01-01T00:00:00+14:00"},
        {"id": "a\x00b"},
    ],
)
def test_one_broken_order_hides_no_other(desk: Desk, owner: Any, ehr: FakeEhr, broken: Any) -> None:
    next(r for r in ehr.rows["MedicationRequest"] if r["id"] == "ruth-botox").update(broken)
    assert {"Nora Q Example", "Omar Q Invented"} <= {row["name"] for row in look(desk, owner)}


def test_an_answer_about_another_patient_is_refused(ehr: FakeEhr) -> None:
    omar = next(r for r in ehr.rows["Patient"] if r["id"] == "omar")
    fhir = Fhir(ehr.url, waits=())
    fhir._get = lambda _: omar  # type: ignore[method-assign]
    with pytest.raises(NoAnswer):
        fhir.read("Patient", "nora")
