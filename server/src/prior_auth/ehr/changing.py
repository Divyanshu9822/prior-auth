"""When a clinic changes its EHR, no patient may be read under the id they had in the earlier one."""

from prior_auth.db import Conn
from prior_auth.ehr.source import Ehr, in_use
from prior_auth.worker.desk import Desk
from prior_auth.worker.queue import Job


class EhrChanged(Exception):
    """The clinic has another EHR now. The job starts again with that one."""


class NoEhr(Exception):
    """The clinic stopped using its EHR while this job was waiting."""


def begin(desk: Desk, job: Job) -> Ehr:
    """The EHR to read from. After a change, every patient is matched again before anything is read."""
    with desk.queue.saving(job) as conn:
        ehr = in_use(conn, desk.settings)
        if not ehr:
            raise NoEhr
        row = conn.execute("select use_ehr(%s) as unlinked", [ehr.address]).fetchone()
        if row and row["unlinked"]:
            desk.queue.note(conn, job, f"patients_unlinked:{row['unlinked']}")
        return ehr


def check_unchanged(conn: Conn, ehr: Ehr) -> None:
    """Call first when saving what was read."""
    row = conn.execute("select still_uses_ehr(%s) as same", [ehr.address]).fetchone()
    if not row or not row["same"]:
        raise EhrChanged
