"""The status of a request always follows from its items."""

from uuid import UUID

from prior_auth.db import Conn

# A question stops counting as waiting once a newer page suggests an answer, so staff see it.
# Needs r, the item's result, and n, the question.
ANSWERED = """exists (
    select from proof p join document d on d.id = p.document_id
    where p.request_id = r.request_id and p.item_id = r.item_id and p.state = 'suggested'
      and d.added_at > n.copied_at)"""

MOVE_ON = """
update request set status = case
    when open.n = 0 then 'ready' when open.n = open.asked then 'waiting_for_doctor'
    else 'needs_review' end
from (
  select count(*) as n, count(*) filter (where q.item_id is not null and not __ANSWERED__) as asked
  from item_result r
  left join doctor_question_item q
    on q.request_id = r.request_id and q.item_id = r.item_id and q.outcome = 'waiting'
  left join doctor_question n on n.id = q.question_id
  where r.request_id = %(id)s and r.settled_by is null
) open where id = %(id)s
""".replace("__ANSWERED__", ANSWERED)


def move_on(conn: Conn, request_id: UUID) -> None:
    conn.execute(MOVE_ON, {"id": request_id})
