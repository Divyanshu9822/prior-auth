"""Reads one patient's record from the EHR and saves what is new, so the proof search can use it."""

import contextlib
import hashlib
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from prior_auth.db import Conn, lock_record
from prior_auth.ehr.adapters import CODED, NOTES, Adapter, open_ehr
from prior_auth.ehr.changing import begin, check_unchanged
from prior_auth.ehr.coded import TITLE, coded_page, is_mistake
from prior_auth.ehr.fhir import Fhir, Found
from prior_auth.ehr.notes import Note, is_current, open_note, ref_of, version_of
from prior_auth.ehr.people import find_by_hand
from prior_auth.ehr.source import Ehr
from prior_auth.web import NoAnswer
from prior_auth.worker.desk import Desk
from prior_auth.worker.queue import Job, add_job

MOST_AT_ONCE = 200_000_000
CODED_REF = "coded"
NOT_SENT = ["new", "searching", "needs_review", "waiting_for_doctor", "ready"]


@dataclass(slots=True)
class Patient:
    id: UUID
    ehr_id: str
    name: str
    born: Any
    mrn: str
    zone: ZoneInfo
    # The version of every note we hold that has not been set aside.
    held: dict[str, UUID]
    ever_held: set[str]


@dataclass(slots=True)
class Reading:
    new: list[Note] = field(default_factory=list)
    mistakes: set[str] = field(default_factory=set)
    not_checked: list[str] = field(default_factory=list)
    linked_to: str | None = None


def load_patient(conn: Conn, job: Job) -> Patient:
    row = conn.execute(
        """select p.id, p.ehr_id, p.name, p.born, p.mrn, c.time_zone from patient p
           join clinic c on c.id = p.clinic_id where p.id = %s""",
        [job.patient_id],
    ).fetchone()
    if not row:
        raise LookupError
    documents = conn.execute(
        "select id, ehr_ref, usable from document where patient_id = %s and ehr_ref is not null",
        [job.patient_id],
    ).fetchall()
    return Patient(
        row["id"], row["ehr_id"], row["name"], row["born"], row["mrn"], ZoneInfo(row["time_zone"]),
        {d["ehr_ref"]: d["id"] for d in documents if d["usable"] != "entered_in_error"},
        {d["ehr_ref"] for d in documents},
    )  # fmt: skip


def read_record(fhir: Fhir, adapter: Adapter, patient: Patient) -> Reading:
    reading = Reading()
    ehr_id = patient.ehr_id
    if ehr_id.startswith("by-hand-"):
        linked = find_by_hand(fhir, patient.mrn, patient.name, patient.born)
        if not linked:
            reading.not_checked = [NOTES, *CODED]
            return reading
        reading.linked_to = ehr_id = linked
    # A long record can use up the time. The notes hold most of the proof, so half of it is theirs.
    coded = {}
    with fhir.at_most(0.5):
        for done, kind in enumerate(CODED):
            with fhir.at_most(1 / (len(CODED) - done)):
                coded[kind] = adapter.records(fhir, kind, ehr_id)
    _read_notes(fhir, adapter.records(fhir, NOTES, ehr_id), patient, reading)
    reading.not_checked += [kind for kind, found in coded.items() if not found.complete]
    _write_coded(coded, patient, reading)
    return reading


def _read_notes(fhir: Fhir, listed: Found, patient: Patient, reading: Reading) -> None:
    complete, size = listed.complete, 0
    reading.mistakes = {ref_of(row) for row in listed.rows if is_mistake(row)}
    fresh = [r for r in listed.rows if is_current(r) and version_of(r) not in patient.ever_held]
    fresh.sort(key=lambda row: str(row.get("date") or ""), reverse=True)
    for row in fresh:
        try:
            if size > MOST_AT_ONCE:
                raise NoAnswer("too much for one time", 0)
            note = open_note(fhir, row, patient.zone)
        except NoAnswer:
            complete = False
            continue
        size += len(note.content)
        reading.new.append(note)
    if not complete:
        reading.not_checked.append(NOTES)


def _write_coded(found: dict[str, Found], patient: Patient, reading: Reading) -> None:
    """An older complete page is better than a new one with holes in it."""
    page = coded_page(patient.name, patient.born, found)
    seal = hashlib.sha256(page.encode()).hexdigest()[:32]
    held = [ref for ref in patient.held if ref.startswith(f"{CODED_REF}/")]
    complete = all(records.complete for records in found.values())
    if any(ref.startswith(f"{CODED_REF}/{seal}/") for ref in held) or (held and not complete):
        return
    now = datetime.now(patient.zone)
    text = f"{page}\nRead from the EHR on {now:%m/%d/%Y at %I:%M:%S %p}\n"
    version = f"{CODED_REF}/{seal}/{now:%Y%m%d%H%M%S}"
    reading.new.append(
        Note(CODED_REF, version, TITLE, now.date(), None, "unknown", "text/plain", text.encode())
    )


class Saving:
    """Everything that changes in the database for one reading, in one transaction."""

    def __init__(self, desk: Desk, conn: Conn, job: Job, patient: Patient) -> None:
        self.desk, self.conn, self.job, self.patient = desk, conn, job, patient
        self.written: list[UUID] = []
        self.search_again: set[str] = set()
        self.set_aside_count = 0

    def link(self, ehr_id: str) -> None:
        self.conn.execute(
            """update patient set ehr_id = %(ehr)s where id = %(id)s and starts_with(ehr_id, 'by-hand-')
               and not exists (select from patient where ehr_id = %(ehr)s)""",
            {"ehr": ehr_id, "id": self.patient.id},
        )

    def add(self, note: Note) -> UUID | None:
        """The new document, or None when the patient already has this very file."""
        sha256 = hashlib.sha256(note.content).digest()
        same = self.conn.execute(
            """select from stored_file where patient_id = %s and sha256 = %s and kind = 'document'
               and state = 'ready'""",
            [self.patient.id, sha256],
        ).fetchone()
        if same is not None:
            known = self.conn.execute(
                "select update_ehr_note(%s, %s, %s, %s) as id",
                [sha256, self.patient.id, note.version, note.signed],
            ).fetchone()
            if known and known["id"]:
                self.set_aside(note.ref, unless_accepted=True, keep=known["id"])
            return None
        file_id, name, document = uuid4(), uuid4(), uuid4()
        owner = [self.job.clinic_id, self.patient.id]
        self.conn.execute(
            """insert into stored_file (id, clinic_id, patient_id, kind, object_key, media_type, bytes,
                 sha256, key_name) values (%s, %s, %s, 'document', %s, %s, %s, %s, %s)""",
            [file_id, *owner, name, note.kind, len(note.content), sha256, self.desk.files.key_name],
        )
        self.written.append(name)
        self.desk.files.save(name, note.content)
        self.conn.execute("update stored_file set state = 'ready' where id = %s", [file_id])
        self.conn.execute(
            """insert into document (id, clinic_id, patient_id, source, ehr_ref, title, written_on,
                 author, signed, file_id) values (%s, %s, %s, 'ehr', %s, %s, %s, %s, %s, %s)""",
            [
                document, *owner, note.version, note.title, note.written_on, note.author,
                note.signed, file_id,
            ],
        )  # fmt: skip
        # The worker may add jobs for the file reader but not see them, so nothing is asked back.
        self.conn.execute(
            """insert into job (kind, same_work_key, clinic_id, patient_id, request_id, input)
               values ('read_document', %s, %s, %s, %s, %s)""",
            [
                f"read:{document}", *owner, self.job.request_id, Jsonb({"document_id": str(document)}),
            ],
        )  # fmt: skip
        return document

    def set_aside(self, ref: str, *, unless_accepted: bool, keep: UUID | None = None) -> None:
        """Takes a note out of use, with every suggestion that came from it. A proof that a person
        already accepted is theirs to change, so an older version stays while one rests on it."""
        for version, document in self.patient.held.items():
            if not version.startswith(f"{ref}/") or document == keep:
                continue
            accepted = self.conn.execute(
                "select from proof where document_id = %s and state = 'accepted' limit 1",
                [document],
            ).fetchone()
            if unless_accepted and accepted is not None:
                continue
            lost = self.conn.execute(
                """delete from proof p using request r
                   where p.document_id = %s and p.state = 'suggested' and p.found_by in ('ai', 'code')
                     and r.id = p.request_id and r.status = any (%s)
                   returning p.request_id, p.item_id""",
                [document, NOT_SENT],
            ).fetchall()
            for row in lost:
                self.conn.execute(
                    """update item_result r set status = 'could_not_check'
                       where r.request_id = %(request_id)s and r.item_id = %(item_id)s
                         and r.settled_by is null and r.status in ('found', 'not_met', 'unclear')
                         and not exists (select from proof p where p.request_id = r.request_id
                           and p.item_id = r.item_id and p.state <> 'rejected')""",
                    row,
                )
                if row["request_id"] == self.job.request_id:
                    self.search_again.add(str(row["item_id"]))
            self.conn.execute(
                "update document set usable = 'entered_in_error' where id = %s", [document]
            )
            self.set_aside_count += 1

    def reopen(self) -> list[UUID]:
        """An answer cannot stand on a note that was withdrawn or is no longer signed. Returns the
        requests that changed."""
        rows = self.conn.execute(
            "select request_id, item_id from reopen_withdrawn(%s)", [self.patient.id]
        ).fetchall()
        for row in rows:
            if row["request_id"] == self.job.request_id:
                self.search_again.add(str(row["item_id"]))
        return sorted({row["request_id"] for row in rows})


def fetch_record(desk: Desk, job: Job) -> None:
    ehr = begin(desk, job)
    fhir, adapter = open_ehr(ehr)
    with desk.queue.reading(job) as conn:
        patient = load_patient(conn, job)
    save_reading(desk, job, read_record(fhir, adapter, patient), ehr)


def save_reading(desk: Desk, job: Job, reading: Reading, ehr: Ehr | None = None) -> None:
    written: list[UUID] = []
    try:
        with desk.queue.saving(job) as conn:
            if ehr:
                check_unchanged(conn, ehr)
            # Another job may have read the same patient in the meantime.
            lock_record(conn, job.patient_id)
            patient = load_patient(conn, job)
            work = Saving(desk, conn, job, patient)
            written = work.written
            _save(work, reading)
    except BaseException:
        for name in written:
            with contextlib.suppress(OSError):
                desk.files.remove(name)
        raise


def _save(work: Saving, reading: Reading) -> None:
    job, conn = work.job, work.conn
    if reading.linked_to:
        work.link(reading.linked_to)
    for ref in reading.mistakes:
        work.set_aside(ref, unless_accepted=False)
    added = 0
    for note in reading.new:
        if note.version in work.patient.ever_held:
            continue
        if document := work.add(note):
            added += 1
            work.set_aside(note.ref, unless_accepted=True, keep=document)
    reopened = work.reopen()
    details: dict[str, Any] = {"not_checked": sorted(reading.not_checked)}
    if job.input.get("items"):
        details["items"] = sorted({*map(str, job.input["items"]), *work.search_again})
    add_job(
        conn, "find_proof", f"find:{job.request_id}:{job.id}", clinic_id=job.clinic_id,
        patient_id=job.patient_id, request_id=job.request_id, **details,
    )  # fmt: skip
    for request in reopened:
        work.desk.queue.note(conn, replace(job, request_id=request), "proof_withdrawn")
    if work.set_aside_count:
        work.desk.queue.note(conn, job, f"notes_set_aside:{work.set_aside_count}")
    part = "part" if reading.not_checked else "all"
    work.desk.queue.finish(
        conn, job, f"record_read:{part}:{added}", "failed" if reading.not_checked else "ok"
    )


def gave_up(conn: Conn, job: Job) -> None:
    """Staff can go on by hand. Items the search never reached must not look like "not found"."""
    conn.execute(
        """update item_result set status = 'could_not_check'
           where request_id = %s and settled_by is null and status = 'missing'
             and (%s::uuid[] is null or item_id = any (%s::uuid[]))""",
        [job.request_id, job.input.get("items"), job.input.get("items")],
    )
    conn.execute(
        """update request set status = 'needs_review', version = version + 1
           where id = %s and status = 'searching'""",
        [job.request_id],
    )
