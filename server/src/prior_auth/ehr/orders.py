"""Finds orders in the EHR that may need approval, and starts a request for each."""

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import psycopg

from prior_auth.audit.chain import Entry, Result, record
from prior_auth.db import Conn
from prior_auth.ehr.adapters import ORDERS, Adapter, open_ehr
from prior_auth.ehr.changing import begin, check_unchanged
from prior_auth.ehr.coverage import clearly_covers
from prior_auth.ehr.fhir import Fhir, Found, Row, has_id, row_of, rows_of
from prior_auth.ehr.people import is_same_person
from prior_auth.ehr.source import Ehr, in_use
from prior_auth.ehr.words import codes, day, names, record_number
from prior_auth.web import NoAnswer
from prior_auth.worker.desk import Desk
from prior_auth.worker.queue import Job, add_job

LOOK_BACK_DAYS = 90
OPEN = ("active", "on-hold", "draft")
NOT_ORDERS = ("proposal", "option")


@dataclass(frozen=True, slots=True)
class Checklist:
    id: UUID
    treatment: str
    region: str
    payer: str
    codes: set[str]


@dataclass(frozen=True, slots=True)
class Order:
    ref: str
    patient: Row
    checklist: Checklist
    planned_on: date | None
    round: str
    covered: bool


def add_due(desk: Desk, conn: Conn, clinic: UUID) -> None:
    """Once an hour, for a clinic that said which order codes to look for."""
    ehr = in_use(conn, desk.settings)
    if not ehr:
        return
    key = f"orders:{clinic}:{ehr.id}:{datetime.now(UTC):%Y-%m-%dT%H}"
    due = conn.execute(
        """select from checklist where order_codes <> '{}'
             and not exists (select from job where same_work_key = %s) limit 1""",
        [key],
    ).fetchone()
    if due is not None and add_job(
        conn, "find_orders", key, clinic_id=clinic, connection=ehr.id, address=ehr.address
    ):
        entry = Entry(area="request", action="order_check_due", clinic_id=clinic, actor_kind="job")
        record(conn, desk.queue.history_key, entry)


def _checklists(conn: Conn) -> list[Checklist]:
    rows = conn.execute(
        """select id, treatment, region, payer, order_codes from checklist k where order_codes <> '{}'
             and exists (select from checklist_version v where v.checklist_id = k.id and v.state = 'approved')
           order by name"""
    ).fetchall()
    return [
        Checklist(r["id"], r["treatment"], r["region"], r["payer"], set(r["order_codes"]))
        for r in rows
    ]


def _patient_id(row: Row) -> str:
    return str(row_of(row.get("subject")).get("reference") or "").rpartition("Patient/")[2]


def _patients(ehr: Ehr, fhir: Fhir, known: list[str]) -> tuple[list[str], bool]:
    """For an EHR that lists orders only per patient: a list kept in the EHR, and everyone we know."""
    listed, complete = list(known), True
    if group := ehr.group:
        try:
            members = rows_of(fhir.read("Group", group).get("member"))
        except NoAnswer:
            members, complete = [], False
        entities = [str(row_of(m.get("entity")).get("reference") or "") for m in members]
        listed += [ref.rpartition("Patient/")[2] for ref in entities if "Patient/" in ref]
    listed += ehr.patients
    return sorted({p.strip() for p in listed if p.strip()}), complete


def _planned_on(row: Row, zone: ZoneInfo, today: date) -> date | None:
    timing = [row_of(d.get("timing")) for d in rows_of(row.get("dosageInstruction"))]
    events = [t["event"][0] for t in timing if isinstance(t.get("event"), list) and t["event"]]
    wanted = [
        row.get("occurrenceDateTime"),
        row_of(row.get("occurrencePeriod")).get("start"),
        *events,
    ]
    days = [found for value in wanted if (found := day(value, zone))]
    return days[0] if days and days[0] >= today else None


class Search:
    """One look through the EHR. Nothing is saved here."""

    def __init__(self, fhir: Fhir, adapter: Adapter, checklists: list[Checklist], zone: ZoneInfo):
        self.fhir, self.adapter, self.checklists, self.zone = fhir, adapter, checklists, zone
        self.today = datetime.now(zone).date()
        self.since = self.today - timedelta(days=LOOK_BACK_DAYS)
        self.complete = True

    def by_code(self) -> dict[str, list[Row]]:
        wanted = sorted({code for checklist in self.checklists for code in checklist.codes})
        found: dict[str, list[Row]] = {}
        for kind in ORDERS:
            for row in self._rows(
                self.adapter.orders(self.fhir, kind, wanted, self.since.isoformat())
            ):
                found.setdefault(_patient_id(row), []).append(row)
        return found

    def by_patient(self, patients: list[str]) -> dict[str, list[Row]]:
        """Starts at a different patient each hour, so a long list is covered over the day."""
        begin = datetime.now(UTC).hour * len(patients) // 24
        found: dict[str, list[Row]] = {}
        for patient in patients[begin:] + patients[:begin]:
            if self.fhir.out_of_time:
                self.complete = False
                break
            found[patient] = [
                row
                for kind in ORDERS
                for row in self._rows(self.adapter.records(self.fhir, kind, patient))
            ]
        return found

    def _rows(self, found: Found) -> list[Row]:
        self.complete = self.complete and found.complete
        return found.rows

    def _codes(self, row: Row) -> set[str]:
        return codes(row.get("code") or row.get("medicationCodeableConcept"))

    def _wanted(self, row: Row) -> bool:
        ordered = day(row.get("authoredOn"), self.zone)
        return (
            row.get("status") in OPEN
            and row.get("intent") not in NOT_ORDERS
            and not row.get("doNotPerform")
            and has_id(row)
            and (ordered is None or ordered >= self.since)
        )

    def orders(self, by_patient: dict[str, list[Row]], known: set[str]) -> list[Order]:
        found = []
        for patient_id, rows in by_patient.items():
            fresh = [
                r for r in rows if self._wanted(r) and f"{r['resourceType']}/{r['id']}" not in known
            ]
            matching = [r for r in fresh if self._match(r)]
            if not matching or not patient_id:
                continue
            try:
                patient = self.fhir.read("Patient", patient_id)
            except NoAnswer:
                self.complete = False
                continue
            coverage = self.adapter.records(self.fhir, "Coverage", patient_id)
            found += [self._order(row, rows, patient, coverage) for row in matching]
        return found

    def _match(self, row: Row) -> list[Checklist]:
        return [c for c in self.checklists if c.codes & self._codes(row)]

    def _order(self, row: Row, all_rows: list[Row], patient: Row, coverage: Found) -> Order:
        options = self._match(row)
        covered = [c for c in options if clearly_covers(c.payer, coverage, self.today)]
        checklist = (covered or options)[0]
        done = any(
            r.get("status") == "completed" and checklist.codes & self._codes(r) for r in all_rows
        )
        return Order(
            f"{row['resourceType']}/{row['id']}", patient, checklist,
            _planned_on(row, self.zone, self.today), "repeat" if done else "first", bool(covered),
        )  # fmt: skip


class Starting:
    """Saves new requests, all in one transaction. The history is written after everything else."""

    def __init__(self, conn: Conn, job: Job, today: date) -> None:
        self.conn, self.job, self.today = conn, job, today
        self.started: list[Job] = []
        self.skipped = 0

    def patient(self, row: Row) -> UUID | None:
        """The clinic's own patient, linked or added. None when the record does not fit safely."""
        ehr_id, mrn = str(row.get("id")), record_number(row)
        known = self.conn.execute("select id from patient where ehr_id = %s", [ehr_id]).fetchone()
        if known:
            return UUID(str(known["id"]))
        born, name = day(row.get("birthDate"), ZoneInfo("UTC")), next(iter(names(row)), None)
        if not mrn or not born or not name:
            return None
        same = self.conn.execute(
            "select id, name, born, ehr_id from patient where mrn = %s", [mrn]
        ).fetchone()
        if not same:
            patient = uuid4()
            self.conn.execute(
                "insert into patient (id, clinic_id, ehr_id, mrn, name, born) values (%s, %s, %s, %s, %s, %s)",
                [patient, self.job.clinic_id, ehr_id, mrn, name, born],
            )
            return patient
        by_hand = same["ehr_id"].startswith("by-hand-")
        if not by_hand or not is_same_person(row, same["name"], same["born"]):
            return None
        self.conn.execute("update patient set ehr_id = %s where id = %s", [ehr_id, same["id"]])
        return UUID(str(same["id"]))

    def _already_covered(self, patient: UUID, order: Order) -> bool:
        """The drug and the visit are often ordered apart, and staff may have started by hand. When it
        is not certain that an approval covers this order, staff see one request too many, never one
        too few."""
        row = self.conn.execute(
            """select from request where ehr_order_id = %(ref)s
                 or (patient_id = %(patient)s and treatment = %(treatment)s and status <> 'closed'
                   and (status not in ('approved', 'partly_approved') or planned_on >= %(planned)s))
               limit 1""",
            {
                "ref": order.ref, "patient": patient, "treatment": order.checklist.treatment,
                "planned": order.planned_on or self.today,
            },
        ).fetchone()  # fmt: skip
        return row is not None

    def add(self, order: Order) -> None:
        version = self.conn.execute(
            """select id from checklist_version where checklist_id = %s and state = 'approved'
                 and effective_from <= %s order by effective_from desc limit 1""",
            [order.checklist.id, order.planned_on or self.today],
        ).fetchone()
        patient = self.patient(order.patient) if version else None
        if not version or not patient:
            self.skipped += 1
            return
        if self._already_covered(patient, order):
            return
        request, payer = uuid4(), order.checklist.payer
        values: dict[str, Any] = {
            "id": request, "clinic": self.job.clinic_id, "patient": patient, "order": order.ref,
            "treatment": order.checklist.treatment, "region": order.checklist.region,
            "round": order.round, "planned": order.planned_on, "version": version["id"],
            "needed": "yes" if order.covered else "unknown",
            "status": "searching" if order.covered else "new",
            "reason": f"The EHR shows {payer} as the insurance"
            if order.covered
            else f"The EHR does not clearly show {payer}. Check the insurance.",
        }  # fmt: skip
        self.conn.execute(
            """insert into request (id, clinic_id, patient_id, ehr_order_id, treatment, region, round,
                 planned_on, approval_needed, approval_reason, status, checklist_version_id)
               values (%(id)s, %(clinic)s, %(patient)s, %(order)s, %(treatment)s, %(region)s, %(round)s,
                 %(planned)s, %(needed)s, %(reason)s, %(status)s, %(version)s)""",
            values,
        )
        if order.covered:
            self._start_search(values)
        self.started.append(replace(self.job, patient_id=patient, request_id=request))

    def _start_search(self, values: dict[str, Any]) -> None:
        """The record is read only once approval is known to be needed."""
        self.conn.execute(
            """insert into item_result (request_id, patient_id, clinic_id, checklist_version_id, item_id, status)
               select %(id)s, %(patient)s, %(clinic)s, version_id, id, 'could_not_check' from checklist_item
               where version_id = %(version)s and not retired and applies_to in ('both', %(round)s)""",
            values,
        )
        add_job(
            self.conn, "fetch_record", f"fetch:{values['id']}:first", clinic_id=values["clinic"],
            patient_id=values["patient"], request_id=values["id"],
        )  # fmt: skip


def find_orders(desk: Desk, job: Job) -> None:
    ehr = begin(desk, job)
    fhir, adapter = open_ehr(ehr)
    with desk.queue.reading(job) as conn:
        checklists = _checklists(conn)
        clinic = conn.execute("select time_zone from clinic").fetchone()
        seen = conn.execute(
            "select ehr_order_id as ref from request where ehr_order_id is not null"
        )
        known = {row["ref"] for row in seen}
        people = conn.execute(
            "select ehr_id from patient where not starts_with(ehr_id, 'by-hand-')"
        ).fetchall()
    zone = ZoneInfo(clinic["time_zone"] if clinic else "UTC")
    search = Search(fhir, adapter, checklists, zone)
    if adapter.orders_need_patient:
        patients, search.complete = _patients(ehr, fhir, [row["ehr_id"] for row in people])
        rows = search.by_patient(patients)
    else:
        rows = search.by_code()
    orders = search.orders(rows, known)
    with desk.queue.saving(job) as conn:
        check_unchanged(conn, ehr)
        work = Starting(conn, job, search.today)
        for order in orders:
            # One order the database refuses must not hide the others.
            try:
                with conn.transaction():
                    work.add(order)
            except psycopg.Error:
                work.skipped += 1
        for started in work.started:
            desk.queue.note(conn, started, "request_found")
        complete = search.complete and not work.skipped
        outcome = "all" if complete else "part" if fhir.answers else "none"
        action = f"orders_checked:{outcome}:{len(work.started)}"
        result: Result = "ok" if complete else "failed"
        desk.queue.finish(conn, job, action, result, outcome=outcome)
