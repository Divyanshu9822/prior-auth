"""The demo's own EHR and search. New notes and answers are made up, but everything after them is the
real thing: the queue, the check of every quote, the judging and the history."""

import re
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from prior_auth.ai.client import Answer
from prior_auth.db import Conn
from prior_auth.demo.answers import ANSWERS, NOTHING_NEW, REPLIES
from prior_auth.demo.pdf import one_page
from prior_auth.demo.records import visit
from prior_auth.ehr.notes import Note
from prior_auth.ehr.record import Patient, Reading, gave_up, load_patient, save_reading
from prior_auth.worker.desk import Desk, Task
from prior_auth.worker.queue import Job

DOCTOR = "A. Pretend, MD"
PAGE = re.compile(r"=== PAGE (\d+) ===\n(.*?)(?==== PAGE |\Z)", re.DOTALL)


class MadeUpAi:
    model = "demo"

    def ask(
        self, prompt: str, schema: dict[str, Any], longest: int = 0, seconds: float = 0
    ) -> Answer:
        found: dict[str, Any] = {name: [] for name in schema["properties"]}
        for number, text in PAGE.findall(prompt):
            words = " ".join(text.split())
            for item, quote, details in ANSWERS:
                if item in found and quote in words:
                    found[item].append({"page": int(number), "quote": quote, **details})
        return Answer(found, 0.0)


def _note(patient: Patient, title: str, text: str, ref: str, days_ago: int = 0) -> Note:
    day = datetime.now(patient.zone).date() - timedelta(days=days_ago)
    lines = [
        "Samplewood Neurology Clinic", "", f"Patient: {patient.name}    Born: {patient.born:%m/%d/%Y}",
        f"Visit: {day:%m/%d/%Y}", "", *text.split("\n"), "", f"Signed by {DOCTOR}", "",
        "Demo document. Made up, not a real patient record.",
    ]  # fmt: skip
    return Note(
        ref, f"{ref}/_history/1", title, day, DOCTOR, "yes", "application/pdf", one_page(lines)
    )


def _asked(conn: Conn, job: Job) -> tuple[list[str], str]:
    rows = conn.execute(
        """select c.item_key, q.round from item_result r join checklist_item c on c.id = r.item_id
           join request q on q.id = r.request_id
           where r.request_id = %s and r.settled_by is null and (%s::uuid[] is null or r.item_id = any (%s))""",
        [job.request_id, job.input.get("items"), job.input.get("items")],
    ).fetchall()
    return [row["item_key"] for row in rows], rows[0]["round"] if rows else "first"


def fetch_record(desk: Desk, job: Job) -> None:
    """A question gets its answer. A patient added by hand gets one visit note with one fact missing."""
    with desk.queue.reading(job) as conn:
        patient = load_patient(conn, job)
        items, round = _asked(conn, job)
    reading = Reading()
    ref = f"DocumentReference/demo-{job.id}"
    if job.input.get("items"):
        told = list(dict.fromkeys(REPLIES[key] for key in items if key in REPLIES))
        reading.new.append(_note(patient, "Addendum", " ".join(told) or NOTHING_NEW, ref))
    elif not patient.ever_held and round == "first":
        text = visit(0, migraine=None).pages["visit"].text
        reading.new.append(_note(patient, "Neurology visit", text, ref, days_ago=9))
    save_reading(desk, job, reading)


def try_simulated_ehr(desk: Desk, job: Job) -> None:
    with desk.queue.saving(job) as conn:
        desk.queue.finish(conn, job, "ehr_tested:simulated", outcome="simulated")


def made_up(desk: Desk) -> Desk:
    return replace(
        desk,
        ai=MadeUpAi(),
        instead={"fetch_record": Task(fetch_record, gave_up), "test_ehr": Task(try_simulated_ehr)},
    )
