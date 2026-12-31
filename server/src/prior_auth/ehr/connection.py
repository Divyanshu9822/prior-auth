"""Tests a connection to the EHR with one small read. Nothing it reads is kept. New settings are used
only when their test works."""

from datetime import UTC, datetime

from prior_auth.db import Conn
from prior_auth.ehr.adapters import Adapter, open_ehr
from prior_auth.ehr.fhir import Fhir
from prior_auth.ehr.source import Ehr, in_testing, in_use
from prior_auth.web import NoAnswer, NotAllowed
from prior_auth.worker.desk import Desk
from prior_auth.worker.queue import Job

REFUSED = (401, 403)
BUSY = (408, 429)
WORKED = ("connected", "answered")


def try_connection(desk: Desk, job: Job) -> None:
    new = job.input.get("new")
    with desk.queue.reading(job) as conn:
        ehr = in_testing(conn, desk.settings, new) if new else in_use(conn, desk.settings)
        codes, patient = _something_to_read(conn, ehr)
    outcome = _try(ehr, codes, patient) if ehr else "settings_wrong"
    worked = outcome in WORKED
    with desk.queue.saving(job) as conn:
        action = f"ehr_tested:{outcome}"
        if new:
            _decide(desk, conn, new, worked)
            action = "ehr_connected" if worked else f"ehr_refused:{outcome}"
        desk.queue.finish(conn, job, action, "ok" if worked else "failed", outcome=outcome)


def _decide(desk: Desk, conn: Conn, new: str, worked: bool) -> None:
    if worked:
        # Noted before the change, so ids that came from the earlier EHR are never used with the new one.
        if earlier := in_use(conn, desk.settings):
            conn.execute("select use_ehr(%s)", [earlier.address])
        conn.execute("update ehr_connection set state = 'ended' where state = 'in_use'")
        conn.execute(
            "update ehr_connection set state = 'in_use' where id = %s and state = 'testing'", [new]
        )
    else:
        _refuse(conn, new)


def gave_up(conn: Conn, job: Job) -> None:
    if new := job.input.get("new"):
        _refuse(conn, new)


def _refuse(conn: Conn, new: str) -> None:
    conn.execute(
        "update ehr_connection set state = 'refused' where id = %s and state = 'testing'", [new]
    )


def _something_to_read(conn: Conn, ehr: Ehr | None) -> tuple[list[str], str]:
    """A patient's id is only for the EHR it came from. Another one must never be asked about it."""
    codes = conn.execute(
        "select distinct unnest(order_codes) as code from checklist order by code"
    ).fetchall()
    patient = conn.execute(
        """select p.ehr_id from patient p join clinic c on c.id = p.clinic_id
           where not starts_with(p.ehr_id, 'by-hand-') and c.ehr_address = %s order by p.id limit 1""",
        [ehr.address if ehr else ""],
    ).fetchone()
    return [row["code"] for row in codes], patient["ehr_id"] if patient else ""


def _try(ehr: Ehr, codes: list[str], known: str) -> str:
    try:
        fhir, adapter = open_ehr(ehr)
    except NotAllowed:
        return "not_allowed"
    except OSError, ValueError, TypeError:
        # A key that is missing or not a key, or an address that is not encrypted.
        return "settings_wrong"
    # A person is waiting, so each step is asked only once.
    fhir.waits = ()
    if fhir.token:
        try:
            fhir.token()
        except NoAnswer as error:
            return _why(error, "sign_in_failed", "sign_in_failed")
    try:
        about = fhir.about()
    except NoAnswer as error:
        return _why(error, "no_access", "not_fhir")
    if about.get("resourceType") != "CapabilityStatement" or not str(
        about.get("fhirVersion")
    ).startswith("4."):
        return "not_fhir"
    try:
        return "connected" if _read_a_little(ehr, fhir, adapter, codes, known) else "answered"
    except NoAnswer as error:
        return _why(error, "no_access", "read_failed")


def _read_a_little(ehr: Ehr, fhir: Fhir, adapter: Adapter, codes: list[str], known: str) -> bool:
    """The same kind of read the app needs to find orders. False when there is nothing to read yet."""
    patient = next(iter(ehr.patients), known)
    if adapter.orders_need_patient and ehr.group:
        fhir.read("Group", ehr.group)
    elif codes and not adapter.orders_need_patient:
        today = datetime.now(UTC).date().isoformat()
        fhir.first_page("ServiceRequest", adapter.order_search("ServiceRequest", codes, today))
    elif patient:
        fhir.read("Patient", patient)
    else:
        return False
    return True


def _why(error: NoAnswer, when_refused: str, otherwise: str) -> str:
    if isinstance(error, NotAllowed):
        return "not_allowed"
    if error.status is None or error.status >= 500 or error.status in BUSY:
        return "no_answer"
    return when_refused if error.status in REFUSED else otherwise
