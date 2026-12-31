"""The administrator tests the connection to the EHR and sees how it went."""

from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from prior_auth.api.app import create_app
from prior_auth.ehr import sign_in
from prior_auth.web import NoAnswer
from prior_auth.worker.desk import Desk
from prior_auth.worker.queue import add_job
from prior_auth.worker.run import add_due_jobs, run_once
from tests.api.conftest import HEADERS, login
from tests.ehr.fake_ehr import GROUP, FakeEhr


def try_it(desk: Desk, owner: Any) -> tuple[str, str]:
    """Runs one test, and returns its outcome and the result in the history."""
    clinic = owner.execute("select clinic_id from checklist limit 1").fetchone()["clinic_id"]
    count = owner.execute("select count(*) as n from job").fetchone()["n"]
    add_job(owner, "test_ehr", f"t{count}", clinic_id=clinic, connection="server")
    desk.queue.kinds[:] = ["test_ehr"]
    assert run_once(desk)
    job = owner.execute(
        "select outcome, state from job where same_work_key = %s", [f"t{count}"]
    ).fetchone()
    assert job["state"] == "done"
    said = owner.execute(
        "select area, action, result, patient_id from audit_event order by id desc limit 1"
    ).fetchone()
    assert (said["area"], said["action"]) == ("account", f"ehr_tested:{job['outcome']}")
    assert said["patient_id"] is None
    return job["outcome"], said["result"]


def test_it_works(desk: Desk, ehr: FakeEhr, owner: Any) -> None:
    assert try_it(desk, owner) == ("connected", "ok")
    assert [path.split("?")[0].rpartition("/")[2] for _, path in ehr.asked] == [
        "metadata", "ServiceRequest",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("group", "patients", "outcome", "last"),
    [
        (GROUP, "", "connected", f"Group/{GROUP}"),
        ("", "nora", "connected", "Patient/nora"),
        ("", "nobody", "read_failed", "Patient/nobody"),
    ],
)
def test_an_ehr_that_lists_orders_only_per_patient(
    desk: Desk, ehr: FakeEhr, owner: Any, group: str, patients: str, outcome: str, last: str
) -> None:
    settings = desk.settings
    settings.ehr_kind, settings.ehr_group, settings.ehr_patients = "oracle", group, patients
    assert try_it(desk, owner)[0] == outcome
    assert ehr.asked[-1][1].endswith(last)


def test_nothing_to_read_yet_is_told_apart(desk: Desk, owner: Any) -> None:
    desk.settings.ehr_kind = "oracle"
    owner.execute("update patient set ehr_id = 'by-hand-' || id")
    assert try_it(desk, owner) == ("answered", "ok")


def test_what_can_go_wrong(desk: Desk, ehr: FakeEhr, owner: Any) -> None:
    ehr.broken = {"metadata"}
    assert try_it(desk, owner) == ("no_answer", "failed")
    assert len(ehr.asked) == 1
    ehr.broken, ehr.version = set(), "3.0.2"
    assert try_it(desk, owner)[0] == "not_fhir"
    ehr.version, ehr.orders_need_patient = "4.0.1", True
    assert try_it(desk, owner)[0] == "read_failed"
    ehr.token = "secret"
    assert try_it(desk, owner)[0] == "no_access"
    desk.settings.ehr_url = "http://elsewhere.example/fhir"
    assert try_it(desk, owner)[0] == "settings_wrong"


@pytest.mark.parametrize(
    ("status", "outcome"), [(400, "sign_in_failed"), (None, "no_answer"), (503, "no_answer")]
)
def test_a_failed_sign_in(
    desk: Desk, ehr: FakeEhr, owner: Any, tmp_path: Path, monkeypatch: Any, status: Any, outcome: str
) -> None:  # fmt: skip
    desk.settings.ehr_token_url = "https://ehr.example/token"
    desk.settings.ehr_key_file = tmp_path / "key.pem"
    assert try_it(desk, owner)[0] == "settings_wrong"
    key = generate_private_key(65537, 2048)
    pem = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    desk.settings.ehr_key_file.write_bytes(pem)

    def refuse(*_: Any, **__: Any) -> None:
        raise NoAnswer("no", status)

    monkeypatch.setattr(sign_in, "fetch_json", refuse)
    assert try_it(desk, owner)[0] == outcome
    assert not ehr.asked


def test_from_the_button_to_the_result(desk: Desk, ehr: FakeEhr, owner: Any) -> None:
    api = desk.settings.model_copy(update={"mode": "real"})
    demo = TestClient(create_app(desk.settings), headers=HEADERS)
    with demo:
        person = login(demo, "alex")
    owner.execute("alter table instance disable trigger user")
    owner.execute("update instance set mode = 'real'")
    with TestClient(create_app(api), headers=HEADERS) as client:
        assert client.post("/api/session", json=person).status_code == 204

        def shown() -> dict[str, Any]:
            found: dict[str, Any] = client.get("/api/clinic/ehr").json()
            return found

        first = shown()
        assert (first["kind"], first["address"]) == ("standard", ehr.url)
        assert (first["status"], first["testing"]) == ("not_tested", None)
        for _ in range(2):
            assert client.post("/api/clinic/ehr/test").status_code == 202
        count = "select count(*) as n from job where kind = 'test_ehr'"
        assert owner.execute(count).fetchone()["n"] == 1
        assert shown()["testing"] == "waiting"
        desk.queue.kinds[:] = ["test_ehr"]
        assert run_once(desk)
        done = shown()
        assert (done["status"], done["testing"]) == ("connected", None)
        assert done["test"]["outcome"] == "connected"

        ehr.broken = {"MedicationRequest", "ServiceRequest"}
        add_due_jobs(desk)
        desk.queue.kinds[:] = ["find_orders"]
        assert run_once(desk)
        assert (shown()["status"], shown()["orders"]["outcome"]) == ("not_connected", "none")

        api.ehr_url = "https://me:secret@new.example/r4?key=secret"
        moved = shown()
        assert (moved["address"], moved["status"]) == ("https://new.example/r4", "not_tested")
        api.ehr_url = ""
        assert shown()["status"] == "not_set_up"
        assert client.post("/api/clinic/ehr/test").status_code == 409


def test_a_test_that_could_not_finish(desk: Desk, owner: Any) -> None:
    try_it(desk, owner)
    owner.execute(
        "update job set state = 'failed', outcome = null, input = %s",
        [Jsonb({"connection": "demo", "address": ""})],
    )
    demo = desk.settings.model_copy(update={"ehr_url": ""})
    with TestClient(create_app(demo), headers=HEADERS) as client:
        assert client.post("/api/session", json=login(client, "alex")).status_code == 204
        found = client.get("/api/clinic/ehr").json()
    assert (found["kind"], found["status"]) == ("simulated", "not_connected")
    assert found["test"]["outcome"] == "unfinished"


@pytest.mark.parametrize("name", ["priya", "marcus"])
def test_others_cannot_see_or_test_it(desk: Desk, name: str) -> None:
    with TestClient(create_app(desk.settings.model_copy(update={"ehr_url": ""})), headers=HEADERS) as client:  # fmt: skip
        assert client.post("/api/session", json=login(client, name)).status_code == 204
        assert client.get("/api/clinic/ehr").status_code == 403
        assert client.post("/api/clinic/ehr/test").status_code == 403
