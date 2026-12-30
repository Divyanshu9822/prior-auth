"""Reading one patient's record, and reading it again."""

from typing import Any
from uuid import UUID

import pytest

from prior_auth.audit.chain import Entry
from prior_auth.audit.chain import record as write
from prior_auth.ehr import record
from prior_auth.packages.contents import contents
from prior_auth.worker.desk import Desk
from prior_auth.worker.queue import add_job, enter
from prior_auth.worker.run import run_once
from tests.ehr.fake_ehr import FakeEhr
from tests.ehr.test_orders import look

NOTES = """select d.title, d.signed, d.usable, d.author, d.ehr_ref, d.id, f.media_type, f.object_key,
  f.key_name, f.sha256, f.state from document d join stored_file f on f.id = d.file_id
  join patient p on p.id = d.patient_id where p.mrn = %s order by d.added_at, d.title"""

type Row = dict[str, Any]


@pytest.fixture
def requests(desk: Desk, owner: Any) -> dict[str, Row]:
    found = {row["name"].split()[0].lower(): row for row in look(desk, owner)}
    desk.queue.kinds[:] = ["fetch_record"]
    return found


def read_again(desk: Desk, request: Row, key: str, **details: Any) -> None:
    with desk.queue.pool.connection() as conn:
        enter(conn, UUID(details.pop("clinic")))
        row = conn.execute("select clinic_id, patient_id from request where id = %s", [request["id"]]).fetchone()  # fmt: skip
        assert row
        add_job(conn, "fetch_record", key, request_id=request["id"], **row, **details)
        write(conn, desk.queue.history_key, Entry(area="request", action="t", clinic_id=row["clinic_id"], actor_kind="job"))  # fmt: skip


def clinic(owner: Any) -> str:
    return str(owner.execute("select clinic_id from checklist limit 1").fetchone()["clinic_id"])


def notes(owner: Any, mrn: str = "TEST-01") -> dict[str, Row]:
    return {row["ehr_ref"].split("/_history")[0]: row for row in owner.execute(NOTES, [mrn])}


def proof_jobs(owner: Any, request: Row) -> list[Row]:
    rows: list[Row] = owner.execute(
        "select input, same_work_key from job where kind = 'find_proof' and request_id = %s order by created_at",
        [request["id"]],
    ).fetchall()
    return rows


def test_new_notes_are_saved_for_the_reader(desk: Desk, requests: Any, owner: Any) -> None:
    while run_once(desk):
        pass
    found = notes(owner)
    assert len(found) == 5
    assert "DocumentReference/nora-wrong" not in found
    assert found["DocumentReference/nora-visit"]["author"] == "Dana Pretend, MD"
    assert found["DocumentReference/nora-draft"]["signed"] == "no"
    kinds = {row["media_type"] for row in found.values()}
    assert kinds == {"text/plain", "text/html", "application/pdf"}
    assert {(row["usable"], row["state"]) for row in found.values()} == {("checking", "ready")}
    waiting = owner.execute("select count(*) as n from job where kind = 'read_document'").fetchone()
    assert waiting["n"] == len(found) + len(notes(owner, "TEST-02"))
    (job,) = proof_jobs(owner, requests["nora"])
    assert job["input"] == {"not_checked": []}

    coded = next(row for ref, row in found.items() if ref.startswith("coded/"))
    text = desk.files.read(coded["object_key"], coded["key_name"], coded["sha256"]).decode()
    assert "Patient: Nora Q Example  Born: 03/14/1968" in text
    assert "Chronic migraine (ICD-10-CM G43.709), active, confirmed, since 2022-05-01" in text
    assert "Epilepsy" not in text
    assert "HIT-6 total score: 66 points" in text
    assert "topiramate 100 MG, stopped, ordered 2024-02-01" in text
    assert "Allergies\nNone recorded." in text


def test_reading_again_adds_only_what_is_new(
    desk: Desk, requests: Any, owner: Any, ehr: FakeEhr
) -> None:
    while run_once(desk):
        pass
    before = notes(owner, "TEST-02")
    read_again(desk, requests["omar"], "again", clinic=clinic(owner))
    assert run_once(desk)
    assert notes(owner, "TEST-02") == before
    ehr.doctor_answers()
    read_again(desk, requests["omar"], "once more", clinic=clinic(owner), items=["i1"])
    assert run_once(desk)
    after = notes(owner, "TEST-02")
    assert set(after) - set(before) == {"DocumentReference/omar-answer"}
    assert proof_jobs(owner, requests["omar"])[-1]["input"] == {"items": ["i1"], "not_checked": []}


def test_a_note_that_was_a_mistake_is_set_aside(
    desk: Desk, requests: Any, owner: Any, ehr: FakeEhr
) -> None:
    while run_once(desk):
        pass
    visit = next(r for r in ehr.rows["DocumentReference"] if r["id"] == "nora-visit")
    owner.execute("update document set usable = 'yes'")
    document = notes(owner)["DocumentReference/nora-visit"]["id"]
    owner.execute("insert into document_page (document_id, patient_id, clinic_id, number, body, cleared, reader) select id, patient_id, clinic_id, 1, 't', true, 't' from document where id = %s", [document])  # fmt: skip
    owner.execute(
        """insert into proof (request_id, item_id, patient_id, clinic_id, document_id, page_number, quote, found_by)
           select request_id, item_id, patient_id, clinic_id, %s, 1, 't', 'code' from item_result where request_id = %s limit 1""",
        [document, requests["nora"]["id"]],
    )
    ehr.put("DocumentReference", visit | {"status": "entered-in-error"})
    read_again(desk, requests["nora"], "again", clinic=clinic(owner))
    assert run_once(desk)
    assert notes(owner)["DocumentReference/nora-visit"]["usable"] == "entered_in_error"
    assert owner.execute("select from proof where document_id = %s", [document]).fetchone() is None


def test_a_corrected_note_replaces_the_older_version(
    desk: Desk, requests: Any, owner: Any, ehr: FakeEhr
) -> None:
    while run_once(desk):
        pass
    ehr.note("nora", "nora-draft", "Phone call", "Patient: Nora Example  Born: 03/14/1968\nReports 12 migraine days.")  # fmt: skip
    read_again(desk, requests["nora"], "again", clinic=clinic(owner))
    assert run_once(desk)
    rows = [r for r in owner.execute(NOTES, ["TEST-01"]) if "nora-draft" in r["ehr_ref"]]
    assert sorted((r["signed"], r["usable"]) for r in rows) == [("no", "entered_in_error"), ("yes", "checking")]  # fmt: skip


def test_what_could_not_be_read_is_told(
    desk: Desk, requests: Any, owner: Any, ehr: FakeEhr
) -> None:
    ehr.broken = {"Condition", "Binary"}
    while run_once(desk):
        pass
    (job,) = proof_jobs(owner, requests["nora"])
    assert job["input"]["not_checked"] == ["Condition", "DocumentReference"]
    assert len(notes(owner)) == 1


def test_a_patient_who_is_not_in_the_ehr(desk: Desk, requests: Any, owner: Any) -> None:
    owner.execute("update patient set ehr_id = 'by-hand-x', name = 'Someone Else' where ehr_id = 'nora'")  # fmt: skip
    while run_once(desk):
        pass
    assert not notes(owner)
    assert len(proof_jobs(owner, requests["nora"])[0]["input"]["not_checked"]) == 5


def test_staff_can_go_on_when_reading_fails(
    desk: Desk, requests: Any, owner: Any, monkeypatch: Any
) -> None:
    def broken(*_: Any) -> None:
        raise OSError

    monkeypatch.setattr(record, "read_record", broken)
    for _ in range(6):
        assert run_once(desk)
        owner.execute("update job set run_after = now() where state = 'waiting'")
    row = owner.execute(
        """select r.status, array_agg(distinct i.status) as items from request r
           join item_result i on i.request_id = r.id where r.id = %s group by r.status""",
        [requests["nora"]["id"]],
    ).fetchone()
    assert row == {"status": "needs_review", "items": ["could_not_check"]}


def test_nothing_is_left_on_disk_when_saving_fails(
    desk: Desk, requests: Any, owner: Any, monkeypatch: Any
) -> None:
    def broken(*_: Any, **__: Any) -> None:
        raise OSError

    def files() -> int:
        return sum(p.is_file() for p in desk.settings.files_dir.rglob("*"))

    before = files()
    monkeypatch.setattr(record, "add_job", broken)
    assert run_once(desk)
    assert files() == before
    assert not notes(owner)


def test_a_note_signed_later_counts_as_signed(
    desk: Desk, requests: Any, owner: Any, ehr: FakeEhr
) -> None:
    while run_once(desk):
        pass
    draft = next(r for r in ehr.rows["DocumentReference"] if r["id"] == "nora-draft")
    ehr.put("DocumentReference", draft | {"docStatus": "final"})
    read_again(desk, requests["nora"], "again", clinic=clinic(owner))
    assert run_once(desk)
    row = notes(owner)["DocumentReference/nora-draft"]
    assert (row["signed"], row["usable"]) == ("yes", "checking")
    assert row["ehr_ref"].endswith("/2")


def drain(desk: Desk) -> None:
    while run_once(desk):
        pass


def add_page(owner: Any, document: UUID) -> None:
    owner.execute("update document set usable = 'yes' where id = %s", [document])
    owner.execute(
        """insert into document_page (document_id, patient_id, clinic_id, number, body, cleared, reader)
           select id, patient_id, clinic_id, 1, 't', true, 'note' from document where id = %s""",
        [document],
    )


def settle_with(owner: Any, request: UUID, document: UUID) -> None:
    """Every item confirmed by a person, all with this note."""
    owner.execute(
        """insert into proof (request_id, item_id, patient_id, clinic_id, document_id, page_number,
             quote, found_by, state, decided_by, decided_at)
           select request_id, item_id, patient_id, clinic_id, %s, 1, 't', 'code', 'accepted',
             (select id from app_user where name = 'Priya Demo'), now()
           from item_result where request_id = %s""",
        [document, request],
    )
    owner.execute(
        """update item_result set status = 'found', settled_at = now(),
             settled_by = (select id from app_user where name = 'Priya Demo') where request_id = %s""",
        [request],
    )
    owner.execute("update request set status = 'ready' where id = %s", [request])


@pytest.mark.parametrize(
    ("change", "item"),
    [
        ({"status": "entered-in-error"}, "could_not_check"),
        ({"docStatus": "preliminary"}, "unclear"),
    ],
)
def test_an_answer_does_not_outlive_its_note(
    desk: Desk, requests: Any, owner: Any, ehr: FakeEhr, change: Row, item: str
) -> None:
    drain(desk)
    request = requests["nora"]["id"]
    note = notes(owner)["DocumentReference/nora-visit"]["id"]
    add_page(owner, note)
    settle_with(owner, request, note)
    before = contents(owner, request)
    visit = next(r for r in ehr.rows["DocumentReference"] if r["id"] == "nora-visit")
    ehr.put("DocumentReference", visit | change)
    read_again(desk, requests["nora"], "again", clinic=clinic(owner))
    assert run_once(desk)
    rows = owner.execute(
        "select status, settled_by from item_result where request_id = %s", [request]
    ).fetchall()
    assert {(row["status"], row["settled_by"]) for row in rows} == {(item, None)}
    now = owner.execute("select status from request where id = %s", [request]).fetchone()
    assert now["status"] == "needs_review"
    after = contents(owner, request)
    assert before
    assert after
    assert before.fingerprint != after.fingerprint
    noted = owner.execute("select from audit_event where action = 'proof_withdrawn'").fetchall()
    assert len(noted) == 1


def test_a_closed_request_does_not_stop_the_reading(
    desk: Desk, requests: Any, owner: Any, ehr: FakeEhr
) -> None:
    drain(desk)
    request = requests["nora"]["id"]
    note = notes(owner)["DocumentReference/nora-visit"]["id"]
    add_page(owner, note)
    owner.execute("update item_result set status = 'found' where request_id = %s", [request])
    owner.execute(
        """insert into proof (request_id, item_id, patient_id, clinic_id, document_id, page_number,
             quote, found_by)
           select request_id, item_id, patient_id, clinic_id, %s, 1, 't', 'code'
           from item_result where request_id = %s""",
        [note, request],
    )
    owner.execute("update request set status = 'closed' where id = %s", [request])
    visit = next(r for r in ehr.rows["DocumentReference"] if r["id"] == "nora-visit")
    ehr.put("DocumentReference", visit | {"status": "entered-in-error"})
    ehr.note("nora", "brand-new", "Visit", "new facts")
    read_again(desk, requests["nora"], "again", clinic=clinic(owner))
    assert run_once(desk)
    assert notes(owner)["DocumentReference/nora-visit"]["usable"] == "entered_in_error"
    assert "DocumentReference/brand-new" in notes(owner)


def test_text_the_ehr_puts_back_is_used_again(
    desk: Desk, requests: Any, owner: Any, ehr: FakeEhr
) -> None:
    drain(desk)
    add_page(owner, notes(owner)["DocumentReference/nora-draft"]["id"])
    first = "Patient: Nora Example  Born: 03/14/1968\nReports 14 migraine days a month."
    for n, text in enumerate((first.replace("14 m", "3 m"), first)):
        ehr.note("nora", "nora-draft", "Phone call", text, days=5)
        read_again(desk, requests["nora"], f"again{n}", clinic=clinic(owner))
        assert run_once(desk)
    rows = owner.execute(
        "select ehr_ref, usable from document where ehr_ref like '%nora-draft%' order by added_at"
    ).fetchall()
    assert [row["usable"] for row in rows] == ["yes", "entered_in_error"]


def test_a_broken_date_does_not_stop_the_reading(
    desk: Desk, requests: Any, owner: Any, ehr: FakeEhr
) -> None:
    row = next(r for r in ehr.rows["DocumentReference"] if r["id"] == "nora-fax")
    row["date"] = "0001-01-01T00:00:00+14:00"
    drain(desk)
    assert len(notes(owner)) == 5
