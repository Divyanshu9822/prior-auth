"""Reading the patient's record from the EHR."""

from prior_auth.ehr import connection
from prior_auth.ehr.orders import add_due, find_orders
from prior_auth.ehr.record import fetch_record, gave_up
from prior_auth.worker.desk import Task

__all__ = ["TASKS", "add_due"]

TASKS: dict[str, Task] = {
    "find_orders": Task(find_orders),
    "fetch_record": Task(fetch_record, gave_up),
    "test_ehr": Task(connection.try_connection, connection.gave_up),
}
