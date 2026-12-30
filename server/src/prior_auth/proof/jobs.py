"""Finding proof for the open items of a request."""

from uuid import UUID, uuid4

from prior_auth.db import Conn, lock_record
from prior_auth.ehr.adapters import CODED, NOTES
from prior_auth.proof.asking import INSTRUCTIONS
from prior_auth.proof.search import search
from prior_auth.proof.store import Saver, lock_request, looked_in, open_items, pages_of
from prior_auth.requests.status import move_on
from prior_auth.worker.desk import Desk, Task
from prior_auth.worker.queue import Job


def _about(job: Job) -> tuple[UUID, UUID, list[UUID] | None]:
    if not job.request_id or not job.patient_id:
        raise ValueError("this job names no request")
    chosen = job.input.get("items")
    return job.request_id, job.patient_id, [UUID(item) for item in chosen] if chosen else None


def _never_read(conn: Conn, job: Job) -> list[str]:
    """Parts of the EHR's record that nobody could read. A search that a new file started has to know
    them too, or it would call something missing that may be in an unread part."""
    if "not_checked" in job.input:
        return [str(kind) for kind in job.input["not_checked"]]
    last = conn.execute(
        """select kind, input from job
           where request_id = %s and (kind = 'fetch_record' and state = 'failed'
             or kind = 'find_proof' and input ? 'not_checked')
           order by created_at desc limit 1""",
        [job.request_id],
    ).fetchone()
    if not last:
        return []
    if last["kind"] == "fetch_record":
        return sorted([*CODED, NOTES])
    return [str(kind) for kind in last["input"]["not_checked"]]


def find_proof(desk: Desk, job: Job) -> None:
    request, patient, chosen = _about(job)
    if not desk.ai:
        with desk.queue.saving(job) as conn:
            if lock_request(conn, request):
                move_on(conn, request)
            desk.queue.finish(conn, job, "proof_left_to_staff")
        return

    with desk.queue.reading(job) as conn:
        items, pages = open_items(conn, request, chosen), pages_of(conn, patient)
    found = search(desk.ai, items, pages, desk.settings.ai_context) if items and pages else None

    with desk.queue.saving(job) as conn:
        lock_record(conn, patient)
        if not lock_request(conn, request):
            desk.queue.finish(conn, job, "proof_no_longer_needed")
            return
        # The EHR may have withdrawn a note while the AI was reading it.
        usable = {page.document for page in pages_of(conn, patient)}
        pages = [page for page in pages if page.document in usable]
        run = uuid4()
        if found:
            conn.execute(
                """insert into ai_run (id, job_id, attempt, model, instructions_version, seconds, refused_quotes)
                   values (%s, %s, %s, %s, %s, %s, %s)""",
                [run, job.id, job.attempt, desk.ai.model, INSTRUCTIONS, found.seconds, found.refused],
            )  # fmt: skip
        not_checked = _never_read(conn, job)
        unread = found.unread if found else []
        looked, gaps = looked_in(pages, unread, not_checked), bool(not_checked or unread)
        saver = Saver(conn, request, patient, job.clinic_id, run)
        still_open = {item.id for item in open_items(conn, request, chosen)}
        for item in items:
            if item.id in still_open:
                facts = found.facts.get(item.name, []) if found else []
                facts = [fact for fact in facts if fact.page.document in usable]
                saver.save(item, facts, pages, looked, gaps=gaps)
        move_on(conn, request)
        desk.queue.finish(conn, job, "proof_searched")


def leave_to_staff(conn: Conn, job: Job) -> None:
    """What an earlier search found stays. Only items with nothing are marked as not checked."""
    request, _, chosen = _about(job)
    if not lock_request(conn, request):
        return
    conn.execute(
        """update item_result r set status = 'could_not_check'
           where request_id = %s and settled_by is null and status = 'missing'
             and (%s::uuid[] is null or item_id = any (%s))""",
        [request, chosen, chosen],
    )
    move_on(conn, request)


TASKS: dict[str, Task] = {"find_proof": Task(find_proof, leave_to_staff)}
